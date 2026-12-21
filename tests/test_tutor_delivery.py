import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

import api_server
from mammoth_os import tutor_delivery
from mammoth_os.atlas_session import ATLASSession, LessonGateError


CODE_EXERCISE = {
    "exercise_id": "ex-1",
    "lesson_id": "lesson-2",
    "title": "Add two numbers",
    "prompt": "Write solution(a, b) that returns the sum.",
    "expected_test": (
        "from solution import solution\n\n"
        "def test_add():\n"
        "    assert solution(2, 3) == 5\n"
        "    assert solution(-1, 1) == 0\n"
    ),
}

CURRICULUM = {
    "modules": [
        {
            "module_id": "module-1",
            "title": "Module 1",
            "lessons": [
                {"lesson_id": "lesson-1", "title": "Intro"},
                {"lesson_id": "lesson-2", "title": "Functions", "objectives": ["Define a function", "Return values"]},
                {"lesson_id": "lesson-3", "title": "Loops"},
            ],
        }
    ]
}


def _failing(stderr="AssertionError: assert 4 == 5"):
    return {"passed": False, "result": {"stderr": stderr}}


# --- manifest -----------------------------------------------------------------

def test_lecture_sections_are_real_revision_bound_transcripts_without_audio():
    lesson = {"lesson_id": "lesson-2", "title": "Evidence", "content":
              "Introduction\n\nCompare original records.\n\n## Sources\n\nPrefer primary evidence."}
    before = json.dumps(lesson)
    lecture = tutor_delivery.build_lesson_lecture(lesson)
    assert lecture["contract"] == "mammoth.lesson_lecture.v1"
    assert lecture["status"] == "transcript_only" and lecture["model_calls"] == 0
    assert [section["title"] for section in lecture["sections"]] == ["Introduction", "Sources"]
    assert [section["content_markdown"] for section in lecture["sections"]] == [
        "Compare original records.", "Prefer primary evidence.",
    ]
    assert all(section["audio_start_seconds"] is None and section["audio_duration_seconds"] is None
               for section in lecture["sections"])
    assert lecture["narration"] == {"status": "not_configured", "provider": None, "voice": None, "duration_seconds": None}
    assert json.dumps(lesson) == before
    assert tutor_delivery.build_lesson_lecture(lesson) == lecture


def test_lecture_identity_survives_unrelated_insertions_but_revision_does_not():
    lesson = {"lesson_id": "one", "content": "## A\n\nFirst concept.\n\n## B\n\nSecond concept."}
    original = tutor_delivery.build_lesson_lecture(lesson)
    lesson["content"] = "## New\n\nInserted concept.\n\n" + lesson["content"]
    updated = tutor_delivery.build_lesson_lecture(lesson)
    assert original["lesson_revision"] != updated["lesson_revision"]
    assert [section["section_id"] for section in original["sections"]] == [
        section["section_id"] for section in updated["sections"][1:]
    ]
    lesson["content"] = lesson["content"].replace("Second concept.", "Changed concept.")
    changed = tutor_delivery.build_lesson_lecture(lesson)
    assert updated["sections"][-1]["section_id"] != changed["sections"][-1]["section_id"]
    assert updated["sections"][1]["section_id"] == changed["sections"][1]["section_id"]
    assert tutor_delivery.build_lesson_lecture(lesson, lesson_id="other")["lesson_revision"] != changed["lesson_revision"]


@pytest.mark.parametrize("fence", ["```", "~~~~"])
def test_lecture_does_not_treat_code_fence_contents_as_sections(fence):
    content = f"## Code\n\n{fence}python\n# Not a section\nIntroduction\n{fence}\n\n## Recap\n\nDone."
    sections = tutor_delivery.build_lesson_lecture({"content": content})["sections"]
    assert len(sections) == 2
    assert "# Not a section\nIntroduction" in sections[0]["content_markdown"]


def test_lecture_has_unique_duplicate_sections_and_no_invented_missing_content():
    assert tutor_delivery.build_lesson_lecture(None)["status"] == "empty"
    assert tutor_delivery.build_lesson_lecture({"title": "Only title", "objectives": ["Learn everything."]})["sections"] == []
    lecture = tutor_delivery.build_lesson_lecture({
        "content": "## Same\n\nRepeated passage.\n\n## Same\n\nRepeated passage.",
        "teaching_points": None, "examples": 42,
    })
    assert len({section["section_id"] for section in lecture["sections"]}) == 2
    assert lecture["sections"][0]["content_markdown"] == lecture["sections"][1]["content_markdown"]


def test_lecture_strips_reasoning_and_preserves_real_summary_teaching_points_and_examples():
    lecture = tutor_delivery.build_lesson_lecture({
        "summary": "<think>Not learner-facing.</think>Actual summary.",
        "teaching_points": ["Original records retain evidence.", None],
        "examples": ["A field log.", {"not": "a passage"}],
    })
    assert [section["content_markdown"] for section in lecture["sections"]] == [
        "Actual summary.", "Original records retain evidence.", "A field log.",
    ]
    assert "Not learner-facing" not in json.dumps(lecture)


def test_lecture_ignores_unverified_audio_metadata_and_normalizes_line_endings():
    lesson = {"lesson_id": "one", "content": "## Source\r\n\r\nA real passage.\r\n",
              "audio_duration_seconds": 99, "narration": {"status": "ready", "voice": "unreviewed"}}
    lecture = tutor_delivery.build_lesson_lecture(lesson)
    lesson["content"] = lesson["content"].replace("\r\n", "\n")
    assert lecture == tutor_delivery.build_lesson_lecture(lesson)
    assert lecture["narration"]["duration_seconds"] is None
    assert lecture["narration"]["voice"] is None


def test_lecture_reads_do_not_change_session_mastery_or_sdk_usage():
    from mammoth_os import AtlasFAB, MammothMind

    session = ATLASSession(user_id="lecture-reader")
    session._lesson_id = "lesson-2"
    session.current_lesson = {"title": "Evidence", "content": "## Sources\n\nUse original records."}
    session.current_exercise = dict(CODE_EXERCISE)
    session.lesson_telemetry = {"lesson-2": {"attempts": 2}}
    sdk = MammothMind(session=session)
    before = json.dumps(session.__dict__, sort_keys=True)
    usage = sdk.get_usage()
    assert MammothMind is AtlasFAB
    assert sdk.lesson_lecture() == session.lesson_lecture()
    assert sdk.lesson_lecture()["lesson_id"] == "lesson-2"
    assert sdk.get_usage() == usage
    assert json.dumps(session.__dict__, sort_keys=True) == before


def test_manifest_derives_examples_criteria_and_prereqs_from_real_data():
    lesson = CURRICULUM["modules"][0]["lessons"][1]
    manifest = tutor_delivery.build_lesson_manifest(lesson, CODE_EXERCISE, CURRICULUM)

    assert manifest["contract"] == tutor_delivery.MANIFEST_CONTRACT
    assert manifest["lesson_id"] == "lesson-2"
    assert manifest["prerequisites"] == ["Intro"]
    assert manifest["objectives"] == ["Define a function", "Return values"]
    assert manifest["submission_mode"] == "code"
    assert manifest["sample_data"] == ["solution(2, 3)", "solution(-1, 1)"]
    assert manifest["expected_output"] == ["solution(2, 3) -> 5", "solution(-1, 1) -> 0"]
    assert manifest["success_criteria"][0] == "All provided tests pass."
    assert "`solution(2, 3)` returns `5`." in manifest["success_criteria"]


def test_manifest_does_not_invent_content_when_data_is_missing():
    manifest = tutor_delivery.build_lesson_manifest({"lesson_id": "x", "title": "Reading"}, {}, None)
    assert manifest["has_exercise"] is False
    assert manifest["prerequisites"] == []
    assert manifest["sample_data"] == []
    assert manifest["expected_output"] == []
    assert manifest["success_criteria"] == []
    assert manifest["estimated_minutes"] is None


def test_manifest_prefers_explicit_fields_and_handles_text_rubrics():
    exercise = {
        "prompt": "Explain recursion.",
        "submission_mode": "text",
        "expected_test": "- Mentions a base case\n- Mentions the recursive step\n",
    }
    manifest = tutor_delivery.build_lesson_manifest(
        {"lesson_id": "r", "prerequisites": ["Functions"], "estimated_minutes": "15"}, exercise
    )
    assert manifest["prerequisites"] == ["Functions"]
    assert manifest["success_criteria"] == ["Mentions a base case", "Mentions the recursive step"]
    assert manifest["sample_data"] == []
    assert manifest["estimated_minutes"] == 15


def test_manifest_tolerates_unparseable_tests():
    manifest = tutor_delivery.build_lesson_manifest({"lesson_id": "x"}, {"prompt": "p", "expected_test": "assert ((("})
    assert manifest["sample_data"] == []
    assert manifest["success_criteria"] == ["All provided tests pass."]


# --- telemetry / stall ----------------------------------------------------------

def test_repeated_identical_error_flags_stall_with_targeted_suggestion():
    telemetry = {}
    tutor_delivery.record_attempt(telemetry, "l1", _failing())
    entry = tutor_delivery.record_attempt(telemetry, "l1", _failing("AssertionError: assert 7 == 5"))
    signal = tutor_delivery.stall_signal(entry)

    assert entry["attempts"] == 2
    assert entry["repeat_error_streak"] == 2  # numbers are normalized out of the fingerprint
    assert signal["stalled"] is True
    assert "same error" in signal["suggestion"]


def test_consecutive_distinct_failures_flag_stall():
    telemetry = {}
    for stderr in ("NameError: x", "TypeError: y", "ValueError: z"):
        entry = tutor_delivery.record_attempt(telemetry, "l1", _failing(stderr))
    signal = tutor_delivery.stall_signal(entry)
    assert signal["stalled"] is True
    assert any("3 failed attempts" in reason for reason in signal["reasons"])
    assert "Shrink the problem" in signal["suggestion"]


def test_pass_clears_stall_and_records_passed_at():
    telemetry = {}
    for _ in range(3):
        tutor_delivery.record_attempt(telemetry, "l1", _failing())
    entry = tutor_delivery.record_attempt(telemetry, "l1", {"passed": True})
    assert entry["passed_at"]
    assert tutor_delivery.stall_signal(entry)["stalled"] is False


def test_idle_time_without_progress_flags_stall():
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    telemetry = {}
    entry = tutor_delivery.record_attempt(telemetry, "l1", _failing(), now=start)
    signal = tutor_delivery.stall_signal(entry, now=start + timedelta(minutes=45))
    assert signal["stalled"] is True
    assert any("no progress" in reason for reason in signal["reasons"])


def test_telemetry_is_bounded():
    telemetry = {}
    for idx in range(10):
        tutor_delivery.record_attempt(telemetry, f"l{idx}", _failing(), max_lessons=5)
    assert len(telemetry) == 5
    assert "l9" in telemetry and "l0" not in telemetry


# --- gate -----------------------------------------------------------------------

def test_gate_blocks_unpassed_exercise_and_allows_override():
    gate = tutor_delivery.comprehension_gate(lesson_id="l1", exercise=CODE_EXERCISE)
    assert gate["allowed"] is False
    assert gate["reason"] == "not_attempted"

    override = tutor_delivery.comprehension_gate(lesson_id="l1", exercise=CODE_EXERCISE, override=True)
    assert override["allowed"] is True and override["overridden"] is True


def test_gate_allows_passed_or_ungraded_lessons():
    assert tutor_delivery.comprehension_gate(lesson_id="l1", exercise={})["allowed"] is True
    assert tutor_delivery.comprehension_gate(
        lesson_id="l1", exercise=CODE_EXERCISE, history_submission={"passed": True}
    )["allowed"] is True
    assert tutor_delivery.comprehension_gate(
        lesson_id="l1", exercise=CODE_EXERCISE, telemetry_entry={"attempts": 1, "passed_at": "2025-01-01T00:00:00+00:00"}
    )["allowed"] is True


def test_coverage_feedback_does_not_create_a_pass_or_unlock_the_gate():
    telemetry = {}
    coverage = {"passed": True, "mastery_evidence": False}
    entry = tutor_delivery.record_attempt(telemetry, "l1", coverage)
    assert entry["attempts"] == 1
    assert entry["passed_at"] is None
    assert entry["failures"] == 0
    gate = tutor_delivery.comprehension_gate(
        lesson_id="l1", exercise=CODE_EXERCISE, telemetry_entry=entry, history_submission=coverage,
    )
    assert gate["allowed"] is False
    assert gate["reason"] == "not_verified"
    assert tutor_delivery.comprehension_gate(
        lesson_id="l1", exercise=CODE_EXERCISE, telemetry_entry=entry, history_submission=coverage, override=True,
    )["overridden"] is True


def test_coverage_history_does_not_trust_ambiguous_legacy_pass_but_keeps_assessed_pass():
    coverage = {"passed": True, "mastery_evidence": False}
    old_entry = {"attempts": 1, "passed_at": "2025-01-01T00:00:00+00:00"}
    assert not tutor_delivery.comprehension_gate(
        lesson_id="l1", exercise=CODE_EXERCISE, telemetry_entry=old_entry, history_submission=coverage,
    )["allowed"]
    telemetry = {}
    entry = tutor_delivery.record_attempt(telemetry, "l1", {"passed": True, "mastery_evidence": True})
    tutor_delivery.record_attempt(telemetry, "l1", coverage)
    assert tutor_delivery.comprehension_gate(
        lesson_id="l1", exercise=CODE_EXERCISE, telemetry_entry=entry, history_submission=coverage,
    )["allowed"]


@pytest.mark.parametrize("coverage_is_previous", [False, True])
def test_ambiguous_legacy_pass_stays_gated_after_coverage_and_failure(coverage_is_previous):
    coverage = {"passed": True, "mastery_evidence": False}
    failure = {"passed": False, "mastery_evidence": True}
    telemetry = {"l1": {"attempts": 1, "passed_at": "2025-01-01T00:00:00+00:00"}}
    if coverage_is_previous:
        entry = tutor_delivery.record_attempt(telemetry, "l1", failure, previous_submission=coverage)
    else:
        tutor_delivery.record_attempt(telemetry, "l1", coverage)
        entry = tutor_delivery.record_attempt(telemetry, "l1", failure)
    gate = tutor_delivery.comprehension_gate(
        lesson_id="l1", exercise=CODE_EXERCISE, telemetry_entry=entry, history_submission=failure,
    )
    assert gate["allowed"] is False
    assert tutor_delivery.comprehension_gate(
        lesson_id="l1", exercise=CODE_EXERCISE, telemetry_entry=entry, history_submission=failure, override=True,
    )["overridden"] is True
    entry = tutor_delivery.record_attempt(telemetry, "l1", {"passed": True, "mastery_evidence": True})
    assert tutor_delivery.comprehension_gate(
        lesson_id="l1", exercise=CODE_EXERCISE, telemetry_entry=entry, history_submission=failure,
    )["allowed"] is True


# --- retrieval hygiene ----------------------------------------------------------

def test_clean_chunks_dedupes_and_labels_sources():
    chunks = [
        {"lesson_id": "l1", "chunk_index": 0, "chunk_text": "Functions let you reuse code blocks."},
        {"lesson_id": "l1", "chunk_index": 1, "chunk_text": "Functions  let you reuse code blocks."},
        {"lesson_id": "l1", "chunk_index": 2, "chunk_text": "   "},
        {"lesson_id": "l1", "chunk_index": 3, "chunk_text": "Loops repeat work until a condition changes."},
    ]
    cleaned = tutor_delivery.clean_chunks(chunks)
    assert [c["chunk_index"] for c in cleaned] == [0, 3]
    assert cleaned[0]["source_label"] == "Lesson l1 · part 1"


def test_clean_chunks_caps_total_context():
    chunks = [{"chunk_text": f"chunk number {word} " * 10} for word in ("alpha", "beta", "gamma")]
    cleaned = tutor_delivery.clean_chunks(chunks, max_total_chars=250)
    assert len(cleaned) == 1


def test_retriever_rerank_removes_duplicates():
    from mammoth_os.rag_retrieval import LessonChunkRetriever

    retriever = LessonChunkRetriever.__new__(LessonChunkRetriever)
    chunks = [
        {"chunk_index": 0, "chunk_text": "Same text here", "score": 0.9},
        {"chunk_index": 1, "chunk_text": "Same text here", "score": 0.8},
        {"chunk_index": 2, "chunk_text": "Different", "score": 0.1},
    ]
    ranked = retriever.rerank_chunks(chunks, {}, top_k=5)
    assert [c["chunk_index"] for c in ranked] == [0, 2]


# --- ATLASSession / SDK -----------------------------------------------------------

def _session_on_lesson_2():
    session = ATLASSession(user_id="u1")
    session.curriculum = CURRICULUM
    session.current_lesson = CURRICULUM["modules"][0]["lessons"][1]
    session.current_exercise = dict(CODE_EXERCISE)
    session._lesson_id = "lesson-2"
    return session


def test_session_require_mastery_raises_until_override(monkeypatch):
    session = _session_on_lesson_2()
    with pytest.raises(LessonGateError) as excinfo:
        session.next_lesson(require_mastery=True)
    assert excinfo.value.gate["reason"] == "not_attempted"

    monkeypatch.setattr(session, "_load_lesson", lambda lesson: {"lesson_id": lesson["lesson_id"]})
    assert session.next_lesson()["lesson_id"] == "lesson-3"  # legacy behaviour is unchanged


def test_session_manifest_and_telemetry_round_trip(tmp_path):
    session = _session_on_lesson_2()
    tutor_delivery.record_attempt(session.lesson_telemetry, "lesson-2", _failing())
    assert session.lesson_manifest()["prerequisites"] == ["Intro"]

    path = tmp_path / "state.json"
    session.save_state(str(path))
    assert "lesson_telemetry" in json.loads(path.read_text())
    restored = ATLASSession.load_state(str(path))
    assert restored.lesson_telemetry["lesson-2"]["attempts"] == 1
    assert restored.stall_status()["attempts"] == 1


def test_mammoth_mind_sdk_exposes_manifest_and_stall():
    from mammoth_os.sdk import MammothMind

    fab = MammothMind(session=_session_on_lesson_2())
    assert fab.lesson_manifest()["lesson_id"] == "lesson-2"
    assert fab.stall_status()["stalled"] is False


# --- HTTP API ---------------------------------------------------------------------

@pytest.fixture
def api_state(monkeypatch):
    state = {
        "topic": "python",
        "module_id": "module-1",
        "lesson_id": "lesson-2",
        "curriculum": CURRICULUM,
        "current_lesson": CURRICULUM["modules"][0]["lessons"][1],
        "current_exercise": dict(CODE_EXERCISE),
    }
    monkeypatch.setattr(api_server, "_load_atlas_state", lambda: state)
    monkeypatch.setattr(api_server, "_save_atlas_state", lambda updated: None)
    monkeypatch.setattr(api_server, "_append_lesson_history", lambda *args, **kwargs: None)
    monkeypatch.setattr(api_server, "_sync_resume_packet", lambda *args, **kwargs: None)
    monkeypatch.setattr(api_server, "_append_audit_event", lambda *args, **kwargs: None)
    return state


def test_api_next_is_gated_until_passed_or_overridden(api_state):
    gated = asyncio.run(api_server.atlas_next({}))
    assert gated["status"] == "gated"
    assert gated["gate"]["reason"] == "not_attempted"
    assert api_state["lesson_id"] == "lesson-2"

    advanced = asyncio.run(api_server.atlas_next({"override": True}))
    assert advanced["status"] == "ok"
    assert advanced["lesson_id"] == "lesson-3"
    assert advanced["gate"]["overridden"] is True
    assert advanced["lesson_manifest"]["lesson_id"] == "lesson-3"


def test_api_next_allows_advance_after_pass(api_state):
    tutor_delivery.record_attempt(api_state.setdefault("lesson_telemetry", {}), "lesson-2", {"passed": True})
    advanced = asyncio.run(api_server.atlas_next())
    assert advanced["status"] == "ok"
    assert advanced["lesson_id"] == "lesson-3"


def test_api_status_decoration_includes_manifest_and_stall(api_state, monkeypatch):
    monkeypatch.setattr(api_server, "_load_eval_history", lambda: [])
    monkeypatch.setattr(api_server, "_build_atlas_observability", lambda state, eval_history=None: {})
    decorated = api_server._decorate_atlas_state(api_state)
    assert decorated["lesson_manifest"]["sample_data"] == ["solution(2, 3)", "solution(-1, 1)"]
    assert decorated["lesson_stall"]["stalled"] is False
