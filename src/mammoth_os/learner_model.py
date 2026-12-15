import hashlib
import json
import logging
import math
import os
import re
from functools import wraps
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from mammoth_os.learning_workspace import _workspace_lock, _write_workspace
from mammoth_os.learning_controls import check_cancelled


class LearnerStorageError(RuntimeError):
    """Saved adaptation cannot be safely read or confirmed written."""


def learner_storage_scope(owner: str, user_id: str) -> dict[str, Any]:
    """Derive the existing storage namespace; this does not establish ownership."""
    key = hashlib.sha256(json.dumps([owner, user_id], ensure_ascii=True).encode("utf-8")).hexdigest()
    return {"contract": "mammoth.learner-storage.v1", "scope_key": key,
            "legacy_imported": False, "legacy_ownership": "unverified_not_imported"}


def _model_transaction(handler):
    @wraps(handler)
    def locked(*args, **kwargs):
        with _workspace_lock(Path(_model_path(kwargs.get("storage_path")))):
            return handler(*args, **kwargs)
    return locked


def _validate_model_record(raw: Any, user_id: str) -> None:
    if not isinstance(raw, dict) or raw.get("user_id") != user_id:
        raise ValueError("Learner model ownership does not match.")
    for field, expected in (
        ("mastery", dict), ("confidence", dict), ("error_patterns", dict),
        ("recent_outcomes", list), ("onboarding", dict), ("memory_graph", dict),
    ):
        if field in raw and raw[field] is not None and not isinstance(raw[field], expected):
            raise ValueError(f"Learner model {field} has an invalid shape.")


DEFAULT_LEARNER_MODEL = {
    "version": 1,
    "user_id": "default_user",
    "mastery": {},
    "confidence": {},
    "streak": 0,
    "attempts": 0,
    "error_patterns": {},
    "recent_outcomes": [],
    "onboarding": {
        "experience_level": "unknown",
        "preferred_pacing": "gentle",
        "learning_style": "guided",
        "goals": [],
        "focus_areas": [],
        "completed_at": None,
    },
    "memory_graph": {
        "nodes": [],
        "edges": [],
        "last_updated": None,
    },
    "last_updated": None,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _default_onboarding_profile() -> Dict[str, Any]:
    return {
        "experience_level": "unknown",
        "preferred_pacing": "gentle",
        "learning_style": "guided",
        "goals": [],
        "focus_areas": [],
        "completed_at": None,
    }


def _default_memory_graph() -> Dict[str, Any]:
    return {"nodes": [], "edges": [], "last_updated": None}


def _reset_model_progress(state: dict[str, Any]) -> dict[str, Any]:
    state.update({
        "mastery": {}, "confidence": {}, "streak": 0, "attempts": 0,
        "error_patterns": {}, "recent_outcomes": [], "memory_graph": _default_memory_graph(),
    })
    return state


def _normalize_text_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = value.split(",")
    elif isinstance(value, (list, tuple, set)):
        items = list(value)
    else:
        items = [value]
    return [str(item).strip() for item in items if str(item).strip()]


def _slugify(value: Optional[str]) -> str:
    if not value:
        return "general"
    text = re.sub(r"[^a-z0-9]+", "-", str(value).strip().lower()).strip("-")
    return text or "general"


def _resolve_concept(lesson: Optional[Dict[str, Any]] = None, exercise: Optional[Dict[str, Any]] = None, topic: Optional[str] = None) -> str:
    lesson_title = (lesson or {}).get("title") or (lesson or {}).get("lesson_title") or ""
    exercise_title = (exercise or {}).get("title") or ""
    candidate = lesson_title or exercise_title or topic or "general"
    return _slugify(candidate)


def _ensure_model_shape(model: Optional[Dict[str, Any]], user_id: str) -> Dict[str, Any]:
    if not isinstance(model, dict):
        model = {}
    state = {**DEFAULT_LEARNER_MODEL, **model}
    state["version"] = 1
    state["user_id"] = user_id or state.get("user_id") or "default_user"
    state["mastery"] = {str(k): float(v) for k, v in (state.get("mastery") or {}).items() if str(k)}
    state["confidence"] = {str(k): float(v) for k, v in (state.get("confidence") or {}).items() if str(k)}
    state["error_patterns"] = {str(k): int(v) for k, v in (state.get("error_patterns") or {}).items() if str(k)}
    state["recent_outcomes"] = list(state.get("recent_outcomes") or [])[-12:]
    state["streak"] = int(state.get("streak") or 0)
    state["attempts"] = int(state.get("attempts") or 0)
    state["last_updated"] = state.get("last_updated") or None
    onboarding = state.get("onboarding")
    if not isinstance(onboarding, dict):
        onboarding = {}
    merged_onboarding = {**_default_onboarding_profile(), **onboarding}
    merged_onboarding["goals"] = _normalize_text_list(merged_onboarding.get("goals"))
    merged_onboarding["focus_areas"] = _normalize_text_list(merged_onboarding.get("focus_areas"))
    state["onboarding"] = merged_onboarding
    graph = state.get("memory_graph")
    if not isinstance(graph, dict):
        graph = {}
    merged_graph = {**_default_memory_graph(), **graph}
    merged_graph["nodes"] = [node for node in (merged_graph.get("nodes") or []) if isinstance(node, dict) and node.get("id")]
    merged_graph["edges"] = [edge for edge in (merged_graph.get("edges") or []) if isinstance(edge, dict) and edge.get("source") and edge.get("target")]
    state["memory_graph"] = merged_graph
    return state


def _graph_sort_key(item: Dict[str, Any]) -> str:
    return str(item.get("updated_at") or item.get("created_at") or "")


def _upsert_graph_node(graph: Dict[str, Any], node: Dict[str, Any]) -> None:
    nodes = {}
    for existing in graph.get("nodes") or []:
        if isinstance(existing, dict) and existing.get("id"):
            nodes[str(existing["id"])] = existing
    node_id = str(node.get("id") or "").strip()
    if not node_id:
        return
    nodes[node_id] = {**nodes.get(node_id, {}), **node}
    graph["nodes"] = sorted(nodes.values(), key=_graph_sort_key)[-200:]


def _upsert_graph_edge(graph: Dict[str, Any], edge: Dict[str, Any]) -> None:
    edges = {}
    for existing in graph.get("edges") or []:
        if isinstance(existing, dict) and existing.get("source") and existing.get("target"):
            key = (str(existing["source"]), str(existing["target"]), str(existing.get("relation") or "related"))
            edges[key] = existing
    source = str(edge.get("source") or "").strip()
    target = str(edge.get("target") or "").strip()
    if not source or not target:
        return
    key = (source, target, str(edge.get("relation") or "related"))
    edges[key] = {**edges.get(key, {}), **edge}
    graph["edges"] = list(edges.values())[-300:]


def _memory_graph_summary(graph: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    graph_state = _default_memory_graph()
    if isinstance(graph, dict):
        graph_state.update(graph)
    nodes = [node for node in (graph_state.get("nodes") or []) if isinstance(node, dict)]
    edges = [edge for edge in (graph_state.get("edges") or []) if isinstance(edge, dict)]
    recent_nodes = sorted(nodes, key=_graph_sort_key)[-6:]
    return {
        "node_count": len(nodes),
        "edge_count": len(edges),
        "recent_nodes": [
            {
                "id": node.get("id"),
                "type": node.get("type"),
                "label": node.get("label") or node.get("title") or node.get("id"),
            }
            for node in recent_nodes
        ],
    }


def _record_memory_graph(
    state: Dict[str, Any],
    *,
    lesson: Optional[Dict[str, Any]] = None,
    exercise: Optional[Dict[str, Any]] = None,
    result: Optional[Dict[str, Any]] = None,
    topic: Optional[str] = None,
) -> Dict[str, Any]:
    graph = state.get("memory_graph")
    if not isinstance(graph, dict):
        graph = _default_memory_graph()
    lesson = lesson or {}
    exercise = exercise or {}
    onboarding = state.get("onboarding")
    if not isinstance(onboarding, dict):
        onboarding = _default_onboarding_profile()
    concept = _resolve_concept(lesson=lesson, exercise=exercise, topic=topic)
    lesson_id = str(lesson.get("lesson_id") or concept or "lesson").strip()
    lesson_title = str(lesson.get("title") or lesson.get("lesson_title") or topic or lesson_id).strip()
    exercise_title = str(exercise.get("title") or exercise.get("description") or "Practice exercise").strip()
    outcome_label = "passed" if bool((result or {}).get("passed")) else "needs-practice"
    now = _now_iso()

    _upsert_graph_node(graph, {
        "id": f"lesson:{lesson_id}",
        "type": "lesson",
        "label": lesson_title,
        "title": lesson_title,
        "created_at": now,
        "updated_at": now,
        "metadata": {
            "lesson_id": lesson_id,
            "difficulty": lesson.get("difficulty"),
            "module": lesson.get("module_title") or lesson.get("module"),
        },
    })
    _upsert_graph_node(graph, {
        "id": f"exercise:{lesson_id}",
        "type": "exercise",
        "label": exercise_title,
        "title": exercise_title,
        "created_at": now,
        "updated_at": now,
        "metadata": {
            "prompt": str(exercise.get("prompt") or "")[:220],
        },
    })
    _upsert_graph_node(graph, {
        "id": f"concept:{concept}",
        "type": "concept",
        "label": concept.replace("-", " "),
        "title": concept.replace("-", " "),
        "created_at": now,
        "updated_at": now,
        "metadata": {
            "topic": topic,
            "goals": onboarding.get("goals") or [],
            "focus_areas": onboarding.get("focus_areas") or [],
        },
    })
    _upsert_graph_node(graph, {
        "id": f"outcome:{lesson_id}",
        "type": "outcome",
        "label": outcome_label,
        "title": outcome_label,
        "created_at": now,
        "updated_at": now,
        "metadata": {
            "passed": bool((result or {}).get("passed")),
            "hint": str((result or {}).get("hint") or "")[:180],
        },
    })

    _upsert_graph_edge(graph, {
        "source": f"lesson:{lesson_id}",
        "target": f"exercise:{lesson_id}",
        "relation": "includes",
        "created_at": now,
    })
    _upsert_graph_edge(graph, {
        "source": f"exercise:{lesson_id}",
        "target": f"outcome:{lesson_id}",
        "relation": "produces",
        "created_at": now,
    })
    _upsert_graph_edge(graph, {
        "source": f"lesson:{lesson_id}",
        "target": f"concept:{concept}",
        "relation": "teaches",
        "created_at": now,
    })
    goals = onboarding.get("goals") or []
    if goals:
        _upsert_graph_node(graph, {
            "id": "onboarding:profile",
            "type": "onboarding",
            "label": onboarding.get("learning_style") or "Learner profile",
            "title": "Learner profile",
            "created_at": now,
            "updated_at": now,
            "metadata": onboarding,
        })
        for goal in goals[:4]:
            goal_id = _slugify(goal)
            _upsert_graph_node(graph, {
                "id": f"goal:{goal_id}",
                "type": "goal",
                "label": goal,
                "title": goal,
                "created_at": now,
                "updated_at": now,
            })
            _upsert_graph_edge(graph, {
                "source": "onboarding:profile",
                "target": f"goal:{goal_id}",
                "relation": "goal",
                "created_at": now,
            })
            _upsert_graph_edge(graph, {
                "source": f"goal:{goal_id}",
                "target": f"concept:{concept}",
                "relation": "focuses",
                "created_at": now,
            })

    graph["last_updated"] = now
    state["memory_graph"] = graph
    return graph


@_model_transaction
def set_onboarding_profile(
    state: Optional[Dict[str, Any]] = None,
    *,
    user_id: str = "default_user",
    onboarding: Optional[Dict[str, Any]] = None,
    storage_path: Optional[str] = None,
) -> Dict[str, Any]:
    learner_state = load_learner_model(user_id, storage_path=storage_path)
    _apply_onboarding_profile(learner_state, onboarding)
    learner_state = save_learner_model(learner_state, storage_path=storage_path)
    if state is not None:
        state["learner_model"] = learner_state
        state["learner_context"] = build_learner_context(learner_state, topic=state.get("topic"))
        state["learner_profile"] = {
            "streak": state["learner_context"].get("streak", 0),
            "attempts": state["learner_context"].get("attempts", 0),
            "recommended_difficulty": state["learner_context"].get("recommended_difficulty", "beginner"),
            "preferred_pacing": state["learner_context"].get("preferred_pacing", "gentle"),
        }
    return learner_state


def _apply_onboarding_profile(learner_state: dict[str, Any], onboarding: dict[str, Any] | None) -> dict[str, Any]:
    onboarding = onboarding if isinstance(onboarding, dict) else {}
    merged = {**_default_onboarding_profile(), **learner_state.get("onboarding", {}), **onboarding}
    merged["experience_level"] = str(merged.get("experience_level") or "unknown").strip().lower() or "unknown"
    merged["preferred_pacing"] = str(merged.get("preferred_pacing") or "gentle").strip().lower() or "gentle"
    merged["learning_style"] = str(merged.get("learning_style") or "guided").strip().lower() or "guided"
    if merged["experience_level"] not in {"unknown", "beginner", "intermediate", "advanced", "expert"}:
        raise ValueError("Choose beginner, intermediate, advanced, or expert experience.")
    if merged["preferred_pacing"] not in {"gentle", "steady", "challenge"}:
        raise ValueError("Choose gentle, steady, or challenge pacing.")
    if merged["learning_style"] not in {"guided", "examples", "practice", "visual", "independent", "hands-on", "exploratory"}:
        raise ValueError("Choose a supported learning preference.")
    merged["goals"] = _normalize_text_list(merged.get("goals"))
    merged["focus_areas"] = _normalize_text_list(merged.get("focus_areas"))
    if any(merged.get(key) for key in ("experience_level", "preferred_pacing", "learning_style")):
        merged["completed_at"] = _now_iso()
    learner_state["onboarding"] = merged
    return learner_state


def _model_path(storage_path: Optional[str] = None) -> str:
    if storage_path:
        return os.path.join(storage_path, "atlas_learner_model.json")
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '.mammoth'))
    os.makedirs(root, exist_ok=True)
    return os.path.join(root, "atlas_learner_model.json")


def read_saved_learner_model(user_id: str, storage_path: str) -> Optional[Dict[str, Any]]:
    """Read validated saved fields without creating, normalizing or trimming records."""
    raw = _read_model_record(user_id, storage_path)
    return None if raw is None else {key: raw[key] for key in DEFAULT_LEARNER_MODEL if key in raw}


def _read_model_record(user_id: str, storage_path: Optional[str]) -> Optional[Dict[str, Any]]:
    path = _model_path(storage_path)
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            raw = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        logging.getLogger(__name__).exception("Learner model could not be read")
        raise LearnerStorageError("Saved learner adaptation could not be read; it has not been reset.") from exc
    return validate_saved_learner_model(raw, user_id)


def validate_saved_learner_model(raw: Any, user_id: str) -> dict[str, Any]:
    """Validate without normalizing away stored extension fields."""
    try:
        _validate_model_record(raw, user_id)
        state = _ensure_model_shape(raw, user_id)
        if any(not math.isfinite(value) for field in ("mastery", "confidence") for value in state[field].values()):
            raise ValueError("Learner scores must be finite.")
        json.dumps(raw, allow_nan=False)
        return raw
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        logging.getLogger(__name__).exception("Learner model shape or ownership is invalid")
        raise LearnerStorageError("Saved learner adaptation is invalid or belongs to another learner; it has not been reset.") from exc


def load_learner_model(user_id: str = "default_user", storage_path: Optional[str] = None) -> Dict[str, Any]:
    raw = _read_model_record(user_id, storage_path)
    return _ensure_model_shape(raw if raw is not None else DEFAULT_LEARNER_MODEL, user_id)


def save_learner_model(state: Dict[str, Any], storage_path: Optional[str] = None) -> Dict[str, Any]:
    path = _model_path(storage_path)
    try:
        normalized = _ensure_model_shape(state, state.get("user_id") or "default_user")
        _validate_model_record({**state, "user_id": normalized["user_id"]}, normalized["user_id"])
        normalized["last_updated"] = _now_iso()
        if os.path.exists(path):
            load_learner_model(normalized["user_id"], storage_path=storage_path)
        if any(not math.isfinite(value) for field in ("mastery", "confidence") for value in normalized[field].values()):
            raise ValueError("Learner scores must be finite.")
        check_cancelled()
        _write_workspace(Path(path), normalized)
    except (OSError, ValueError, TypeError, AttributeError, OverflowError) as exc:
        logging.getLogger(__name__).exception("Learner model save was not confirmed")
        raise LearnerStorageError("Learner adaptation could not be saved. No save was confirmed.") from exc
    return normalized


@_model_transaction
def update_learner_model(
    user_id: str = "default_user",
    *,
    lesson: Optional[Dict[str, Any]] = None,
    exercise: Optional[Dict[str, Any]] = None,
    result: Optional[Dict[str, Any]] = None,
    topic: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    storage_path: Optional[str] = None,
) -> Dict[str, Any]:
    state = load_learner_model(user_id, storage_path=storage_path)
    _apply_learning_result(state, lesson=lesson, exercise=exercise, result=result, topic=topic, metadata=metadata)
    return save_learner_model(state, storage_path=storage_path)


def _apply_learning_result(
    state: dict[str, Any],
    *,
    lesson: dict[str, Any] | None = None,
    exercise: dict[str, Any] | None = None,
    result: dict[str, Any] | None = None,
    topic: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    concept = _resolve_concept(lesson=lesson, exercise=exercise, topic=topic)
    passed = bool((result or {}).get("passed"))
    raw_result = (result or {}).get("result") if isinstance(result, dict) else None
    if not isinstance(raw_result, dict):
        raw_result = result or {}

    state["attempts"] = int(state.get("attempts") or 0) + 1
    prior_mastery = float(state.get("mastery", {}).get(concept, 0.5))
    prior_confidence = float(state.get("confidence", {}).get(concept, 0.5))

    if passed:
        mastery_delta = 0.12 if state["attempts"] <= 2 else 0.06
        confidence_delta = 0.05
        state["streak"] = int(state.get("streak") or 0) + 1
    else:
        mastery_delta = -0.05 - min(0.06, 0.02 * max(0, state["attempts"] - 1))
        confidence_delta = -0.04
        state["streak"] = max(0, int(state.get("streak") or 0) - 1)

    # Repeated error patterns make the learner model more conservative.
    fingerprint = metadata.get("error_fingerprint") if isinstance(metadata, dict) else None
    if not fingerprint:
        fingerprint = _infer_error_fingerprint(raw_result)
    if fingerprint:
        counts = state.setdefault("error_patterns", {})
        counts[fingerprint] = int(counts.get(fingerprint, 0)) + 1
        state["error_patterns"] = counts

    next_mastery = _clamp(prior_mastery + mastery_delta)
    next_confidence = _clamp(prior_confidence + confidence_delta)
    mastery_evidence = (result or {}).get("mastery_evidence", True) is True
    if not mastery_evidence:
        next_mastery = prior_mastery
        next_confidence = prior_confidence
    state.setdefault("mastery", {})[concept] = next_mastery
    state.setdefault("confidence", {})[concept] = next_confidence
    _record_memory_graph(state, lesson=lesson, exercise=exercise, result=raw_result, topic=topic)

    state.setdefault("recent_outcomes", []).append({
        "concept": concept,
        "topic": _slugify(topic),
        "mastery_evidence": mastery_evidence,
        "passed": passed,
        "mastery_before": round(prior_mastery, 3),
        "mastery_after": round(next_mastery, 3),
        "mastery_delta": round(next_mastery - prior_mastery, 3),
        "confidence_before": round(prior_confidence, 3),
        "confidence_after": round(next_confidence, 3),
        "confidence_delta": round(next_confidence - prior_confidence, 3),
        "attempts": state["attempts"],
        "streak": state["streak"],
        "timestamp": _now_iso(),
    })
    state["recent_outcomes"] = state["recent_outcomes"][-12:]
    return state


def _derive_adaptive_coaching(
    *,
    onboarding: Dict[str, Any],
    average_mastery: float,
    streak: int,
    recent_failures: int,
    repeated_error_count: int,
) -> Dict[str, Any]:
    learning_style = str(onboarding.get("learning_style") or "guided").strip().lower()
    preferred_pacing = str(onboarding.get("preferred_pacing") or "gentle").strip().lower()

    if recent_failures >= 2 or average_mastery < 0.4:
        hint_depth = "foundational"
    elif average_mastery < 0.7:
        hint_depth = "guided"
    else:
        hint_depth = "strategic"

    if preferred_pacing == "challenge" and streak >= 2 and recent_failures == 0:
        challenge_level = "stretch"
    elif preferred_pacing == "gentle" or recent_failures >= 2:
        challenge_level = "support"
    else:
        challenge_level = "balanced"

    remediation_needed = recent_failures >= 2 or repeated_error_count >= 3
    tone_map = {
        "guided": "step_by_step",
        "hands-on": "nudge_then_practice",
        "exploratory": "question_led",
    }
    return {
        "hint_depth": hint_depth,
        "challenge_level": challenge_level,
        "remediation_needed": remediation_needed,
        "coaching_tone": tone_map.get(learning_style, "step_by_step"),
        "style": learning_style,
        "pacing": preferred_pacing,
    }


def _build_learning_outcome_summary(recent_outcomes: List[Dict[str, Any]]) -> Dict[str, Any]:
    outcomes = [item for item in recent_outcomes if isinstance(item, dict)]
    attempts = len(outcomes)
    passes = sum(1 for item in outcomes if bool(item.get("passed")))
    failures = attempts - passes
    pass_rate = round((passes / attempts) * 100) if attempts else 0
    latest = outcomes[-1] if outcomes else {}
    latest_delta = float(latest.get("mastery_delta") or 0.0) if isinstance(latest, dict) else 0.0
    if latest_delta > 0.02 and passes >= failures:
        trend = "improving"
    elif latest_delta < -0.02 or failures > passes:
        trend = "needs_support"
    else:
        trend = "steady"
    if attempts == 0:
        progress_score = 0.0
        learning_signal = "starting"
    else:
        trend_weight = 1.0 if trend == "improving" else 0.6 if trend == "steady" else 0.25
        progress_score = round(min(1.0, max(0.0, ((pass_rate / 100.0) * 0.7) + (trend_weight * 0.3))), 2)
        if progress_score >= 0.8:
            learning_signal = "on_track"
        elif progress_score >= 0.55:
            learning_signal = "mixed"
        else:
            learning_signal = "needs_support"
    return {
        "recent_attempts": attempts,
        "recent_passes": passes,
        "recent_failures": failures,
        "pass_rate": pass_rate,
        "trend": trend,
        "progress_score": progress_score,
        "learning_signal": learning_signal,
        "latest_concept": str(latest.get("concept") or "").strip() if isinstance(latest, dict) else "",
        "latest_passed": bool(latest.get("passed")) if isinstance(latest, dict) else False,
    }


def build_learner_context(state: Optional[Dict[str, Any]] = None, *, topic: Optional[str] = None) -> Dict[str, Any]:
    model = _ensure_model_shape(state, (state or {}).get("user_id") or "default_user")
    mastery = model.get("mastery") or {}
    confidence = model.get("confidence") or {}
    recent_outcomes = list(model.get("recent_outcomes") or [])
    if topic:
        topic_key = _slugify(topic)
        recent_outcomes = [item for item in recent_outcomes if isinstance(item, dict) and (
            item.get("topic") == topic_key or (not item.get("topic") and topic_key in str(item.get("concept") or ""))
        )]
        concepts = {item.get("concept") for item in recent_outcomes}
        mastery = {key: value for key, value in mastery.items() if key in concepts or topic_key in key}
        confidence = {key: value for key, value in confidence.items() if key in concepts or topic_key in key}
    error_patterns = dict(model.get("error_patterns") or {})
    sorted_mastery = sorted(mastery.items(), key=lambda item: item[1])
    sorted_confidence = sorted(confidence.items(), key=lambda item: item[1], reverse=True)
    average_mastery = sum(mastery.values()) / len(mastery) if mastery else 0.5
    onboarding = model.get("onboarding") or _default_onboarding_profile()
    graph_summary = _memory_graph_summary(model.get("memory_graph"))

    levels = ["beginner", "intermediate", "advanced", "expert"]
    starting_level = onboarding.get("experience_level")
    if starting_level not in levels:
        starting_level = "beginner"
    recent = [item for item in recent_outcomes[-3:] if isinstance(item, dict)]
    level_index = levels.index(starting_level)
    adaptation_reason = "Using your selected starting level until there is enough practice evidence."
    consecutive_passes = 0
    for outcome in reversed(recent_outcomes):
        if not isinstance(outcome, dict) or not outcome.get("passed") or outcome.get("mastery_evidence") is False:
            break
        consecutive_passes += 1
    if consecutive_passes >= 3 and average_mastery >= 0.7:
        stretch = 3 if consecutive_passes >= 9 and average_mastery >= 0.9 else 2 if consecutive_passes >= 6 and average_mastery >= 0.8 else 1
        level_index = min(3, level_index + stretch)
        adaptation_reason = f"{consecutive_passes} consecutive passes and stronger mastery support {levels[level_index]} study."
    elif len(recent) >= 2 and sum(not bool(item.get("passed")) and item.get("mastery_evidence") is not False for item in recent) >= 2:
        level_index = max(0, level_index - 1)
        adaptation_reason = "Recent attempts suggest more foundational support before increasing difficulty."
    recommended_difficulty = levels[level_index]
    preferred_pacing = onboarding.get("preferred_pacing") or "gentle"

    weakest = [{"concept": concept, "mastery": round(value, 3)} for concept, value in sorted_mastery[:3]]
    strongest = [{"concept": concept, "confidence": round(value, 3)} for concept, value in sorted_confidence[:3]]
    recent_failures = sum(1 for item in recent_outcomes[-3:] if isinstance(item, dict) and not bool(item.get("passed")))
    repeated_error_count = max((int(count) for key, count in error_patterns.items() if key != "passed"), default=0)
    adaptive_coaching = _derive_adaptive_coaching(
        onboarding=onboarding,
        average_mastery=average_mastery,
        streak=int(model.get("streak") or 0),
        recent_failures=recent_failures,
        repeated_error_count=repeated_error_count,
    )
    latest_delta = recent_outcomes[-1] if recent_outcomes else None
    outcome_summary = _build_learning_outcome_summary(recent_outcomes)

    return {
        "user_id": model.get("user_id") or "default_user",
        "streak": int(model.get("streak") or 0),
        "attempts": int(model.get("attempts") or 0),
        "mastery": {concept: round(value, 3) for concept, value in mastery.items()},
        "confidence": {concept: round(value, 3) for concept, value in confidence.items()},
        "weakest_concepts": weakest,
        "strongest_concepts": strongest,
        "recommended_difficulty": recommended_difficulty,
        "starting_level": starting_level,
        "adaptation_reason": adaptation_reason,
        "preferred_pacing": preferred_pacing,
        "adaptive_coaching": adaptive_coaching,
        "latest_mastery_delta": latest_delta.get("mastery_delta") if isinstance(latest_delta, dict) else None,
        "latest_confidence_delta": latest_delta.get("confidence_delta") if isinstance(latest_delta, dict) else None,
        "outcome_summary": outcome_summary,
        "learning_signal": outcome_summary.get("learning_signal", "starting"),
        "progress_score": outcome_summary.get("progress_score", 0.0),
        "onboarding": onboarding,
        "memory_graph_summary": graph_summary,
        "error_patterns": error_patterns,
        "recent_outcomes": recent_outcomes,
    }


def build_lesson_plan(state: Optional[Dict[str, Any]] = None, topic: Optional[str] = None) -> Dict[str, Any]:
    model = (state or {}).get("learner_model") if isinstance((state or {}).get("learner_model"), dict) else state
    learner_context = build_learner_context(model, topic=topic)
    weakest = learner_context.get("weakest_concepts") or []
    onboarding = learner_context.get("onboarding") or {}
    focus_concept = weakest[0].get("concept") if weakest else None
    topic_text = (topic or "the current lesson").strip()
    learning_style = str(onboarding.get("learning_style") or "guided").strip().lower()
    goal_hint = onboarding.get("goals") or []

    if focus_concept:
        suggested_topic = f"{topic_text} + practice on {focus_concept}" if topic_text and topic_text != focus_concept else f"Practice {focus_concept}"
        rationale = f"{focus_concept} is currently your lowest-mastery concept, so ATLAS should emphasize it with a {learning_style} scaffold."
    else:
        suggested_topic = topic_text or "A fresh review lesson"
        rationale = "The learner profile is still emerging, so ATLAS will keep the next lesson broad and supportive."
    if goal_hint:
        rationale = f"{rationale} Primary learner goal: {goal_hint[0]}."

    return {
        "focus_concept": focus_concept,
        "suggested_topic": suggested_topic,
        "difficulty": learner_context.get("recommended_difficulty") or "beginner",
        "pacing": learner_context.get("preferred_pacing") or "gentle",
        "rationale": rationale,
        "weakest_concepts": weakest[:3],
        "onboarding": onboarding,
    }


def _infer_error_fingerprint(raw_result: Optional[Dict[str, Any]]) -> Optional[str]:
    if not isinstance(raw_result, dict):
        return None
    text = f"{raw_result.get('stdout', '')}\n{raw_result.get('stderr', '')}".lower()
    if 'syntaxerror' in text:
        return 'syntax_error'
    if 'indentationerror' in text:
        return 'indentation_error'
    if 'modulenotfounderror' in text or 'importerror' in text:
        return 'import_error'
    if 'assertionerror' in text or 'assert ' in text:
        return 'assertion_error'
    if 'typeerror' in text:
        return 'type_error'
    if 'nameerror' in text:
        return 'name_error'
    if 'timeout' in text:
        return 'timeout'
    if 'notimplementederror' in text:
        return 'not_implemented'
    if raw_result.get('passed'):
        return 'passed'
    return 'unknown_failure'
