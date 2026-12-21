import asyncio
import json
from copy import deepcopy

import pytest

from mammoth_os.agents.curriculum_agent import CurriculumAgent, LessonAuthoringError
from mammoth_os.curriculum_library import prepare_curriculum


def outline_for(course):
    rows = [lesson for module in course["modules"] for lesson in module["lessons"]]
    topics = ["Nutrition vocabulary", "Energy and balance", "Carbohydrates and fiber", "Protein and amino acids",
              "Fats and food sources", "Vitamins and minerals", "Reading food labels", "Dietary patterns", "Planning and reviewing meals"]
    return {"lessons": [
        {"lesson_id": row["lesson_id"], "title": topics[index], "subtopic": topics[index],
         "objectives": [f"Explain {topics[index]}", f"Apply {topics[index]} in practice"],
         "prerequisites": [rows[index - 1]["lesson_id"]] if index else []}
        for index, row in enumerate(rows)
    ]}


@pytest.fixture
def agent():
    return CurriculumAgent(None)


@pytest.fixture
def course(agent):
    return agent._build_template_curriculum("Nutrition", "nutrition", "now")


def install(monkeypatch, payload):
    class Client:
        def __init__(self):
            self.calls = []
        async def generate(self, prompt, **kwargs):
            self.calls.append(prompt)
            return json.dumps(payload)
    client = Client()
    monkeypatch.setattr("mammoth_os.agents.curriculum_agent.get_llm_client", lambda: client)
    return client


def test_outline_covers_distinct_topics_and_preserves_ids(agent, course, monkeypatch):
    planned = outline_for(course)
    client = install(monkeypatch, planned)
    result = asyncio.run(agent._plan_curriculum(course, "Nutrition", {"recommended_difficulty": "beginner"}))
    rows = [lesson for module in result["modules"] for lesson in module["lessons"]]
    assert [row["title"] for row in rows] == [row["title"] for row in planned["lessons"]]
    assert result["outline_status"] == "validated_structure"
    assert len(client.calls) == 1
    assert "every named part" in client.calls[0]


@pytest.mark.parametrize("reason", ["length", "refusal", "content_filter"])
def test_outline_rejects_incomplete_or_refused_completion_without_retry(agent, course, monkeypatch, reason):
    from mammoth_os.llm_completion import Completion

    original = deepcopy(course)
    calls = []

    class Client:
        async def generate(self, prompt, **kwargs):
            return (await self.generate_completion(prompt, **kwargs)).text

        async def generate_completion(self, prompt, **kwargs):
            calls.append(kwargs["max_tokens"])
            return Completion(text=json.dumps(outline_for(course)), finish_reason=reason)

    monkeypatch.setattr("mammoth_os.agents.curriculum_agent.get_llm_client", lambda: Client())
    with pytest.raises(ValueError, match="truncated|declined"):
        asyncio.run(agent._plan_curriculum(course, "Nutrition", {}))
    assert calls == [2600]
    assert course == original


def test_original_request_reaches_outline_and_lesson_authoring(agent, monkeypatch):
    request = "Create a curriculum for Nutrition: protein, carbohydrates, and food labels for a beginner"
    seen = []
    monkeypatch.setattr(agent, "_load_from_mammoth_supabase", lambda *args: None)
    monkeypatch.setattr(agent, "_inject_chunks_into_lessons", lambda curriculum: curriculum)

    async def outline(curriculum, subject, learner_context, course_request):
        seen.append(("outline", subject, course_request))
        return curriculum

    async def author(lesson, **kwargs):
        seen.append(("author", kwargs["subject"], kwargs["course_request"]))
        return lesson

    monkeypatch.setattr(agent, "_plan_curriculum", outline)
    monkeypatch.setattr(agent, "_author_lesson_with_llm", author)
    result = agent.run({"prompt": request, "learner_context": {"recommended_difficulty": "beginner"}})
    assert result["curriculum"]["subject"] == "Nutrition"
    assert len(seen) == 10
    assert all(subject == "Nutrition" and original == request for _, subject, original in seen)


def test_outline_prompt_includes_original_scope(agent, course, monkeypatch):
    client = install(monkeypatch, outline_for(course))
    request = "Nutrition: protein, carbohydrates, and food labels"
    asyncio.run(agent._plan_curriculum(course, "Nutrition", {}, request))
    assert request in client.calls[0]


def scripted_course(monkeypatch, agent, course, *, omitted_topic=None, failed_lesson=None):
    client = install(monkeypatch, outline_for(course))
    monkeypatch.setattr(agent, "_load_from_mammoth_supabase", lambda *args: None)
    monkeypatch.setattr(agent, "_build_template_curriculum", lambda *args: deepcopy(course))
    monkeypatch.setattr(agent, "_inject_chunks_into_lessons", lambda curriculum: curriculum)
    author_calls = []

    async def author(lesson, **kwargs):
        author_calls.append((lesson["lesson_id"], kwargs["course_request"]))
        if lesson["lesson_id"] == failed_lesson:
            raise RuntimeError("private provider failure")
        topic = lesson["subtopic"]
        if omitted_topic and omitted_topic in topic.lower():
            topic = "general dietary choices"
        content = (f"Nutrition instruction about {topic} explains a concept with careful examples and practical context. " * 22).strip()
        return {**lesson, "source": "llm_generated", "status": "ready", "summary": f"Nutrition: {topic}.",
                "content": content,
                "teaching_points": ["Define the concept before applying it.", "Compare the available information carefully.",
                                    "Explain the limits of the chosen approach."],
                "examples": ["A worked comparison follows the first option through each step.",
                             "A second worked comparison explains why the other option differs."]}

    monkeypatch.setattr(agent, "_author_lesson_with_llm", author)
    request = "Nutrition: protein, carbohydrates, and food labels"
    result = agent.run({"prompt": request})
    return result, request, client, author_calls


@pytest.mark.parametrize("omitted_topic", [None, "food labels"])
def test_scripted_course_scope_probe_detects_missing_requested_topic(agent, course, monkeypatch, omitted_topic):
    result, request, client, author_calls = scripted_course(monkeypatch, agent, course, omitted_topic=omitted_topic)
    lessons = [lesson for module in result["curriculum"]["modules"] for lesson in module["lessons"]]
    teaching_text = " ".join(lesson.get("content", "") for lesson in lessons).lower()
    missing = {topic for topic in ("protein", "carbohydrates", "food labels") if topic not in teaching_text}
    assert missing == ({omitted_topic} if omitted_topic else set())
    assert request in client.calls[0]
    assert len(author_calls) == 9
    assert all(original == request for _, original in author_calls)
    # Literal fixture coverage is not semantic coverage or factual verification.
    assert result["quality"]["ready"] is True
    assert "requested-topic coverage" in result["quality"]["note"]


@pytest.mark.parametrize("failed_lesson", ["nutrition-m1-l1", "nutrition-m3-l3"])
def test_scripted_partial_course_preserves_successes_and_stays_draft(agent, course, monkeypatch, failed_lesson):
    result, _, _, author_calls = scripted_course(monkeypatch, agent, course, failed_lesson=failed_lesson)
    lessons = [lesson for module in result["curriculum"]["modules"] for lesson in module["lessons"]]
    failed = next(lesson for lesson in lessons if lesson["lesson_id"] == failed_lesson)
    assert len(author_calls) == 9
    assert failed["status"] == "failed" and failed["content"] == ""
    assert all(lesson["content"] for lesson in lessons if lesson["lesson_id"] != failed_lesson)
    assert result["quality"]["status"] == "draft"
    assert [item["lesson_id"] for item in result["quality"]["lessons"] if not item["ready"]] == [failed_lesson]
    assert result["curriculum"]["generation_diagnostics"][0]["lesson_id"] == failed_lesson
    assert "private provider failure" not in str(result)
    result["curriculum"]["quality"] = {"ready": True}
    assert not prepare_curriculum(result["curriculum"])["quality"]["ready"]


@pytest.mark.parametrize("defect", ["count", "future", "identity", "duplicate"])
def test_invalid_outline_is_rejected_before_authoring(agent, course, monkeypatch, defect):
    planned = outline_for(course)
    if defect == "count":
        planned["lessons"].pop()
    elif defect == "future":
        planned["lessons"][0]["prerequisites"] = ["nutrition-m3-l3"]
    elif defect == "identity":
        planned["lessons"][0]["lesson_id"] = "invented"
    else:
        planned["lessons"][1]["subtopic"] = planned["lessons"][0]["subtopic"]
    install(monkeypatch, planned)
    original = deepcopy(course)
    with pytest.raises(ValueError):
        asyncio.run(agent._plan_curriculum(course, "Nutrition", {}))
    assert course == original


def test_failed_outline_does_not_spend_on_nine_lessons(agent, course, monkeypatch):
    install(monkeypatch, {"lessons": []})
    monkeypatch.setattr(agent, "_author_lesson_with_llm", lambda *args, **kwargs: pytest.fail("No author calls after failed outline"))
    result = agent._enrich_curriculum_lessons(course, "Nutrition", {})
    assert result["generation_diagnostics"][0]["code"] == "sequence_planning_failed"
    assert all(not row.get("content") for module in result["modules"] for row in module["lessons"])


def test_authors_receive_real_sequence_and_navigation_is_manifest_derived(agent, course, monkeypatch):
    sequence = outline_for(course)["lessons"]
    lesson = {**sequence[0], "source": "template"}
    body = ("Nutrition vocabulary defines what energy, food, and nutrients mean before we compare dietary choices. " * 20).strip()
    payload = {**lesson, "summary": "Nutrition vocabulary.", "content": body,
               "estimated_minutes": 20, "teaching_points": ["Food provides energy.", "Nutrients have distinct roles.", "Dietary choices have context."],
               "examples": ["Example one: compare a food label step by step.", "Example two: distinguish energy from nutrient amounts."]}
    client = install(monkeypatch, payload)
    result = asyncio.run(agent._author_lesson_with_llm(lesson, subject="Nutrition", module_title="Foundations", curriculum_title="Nutrition", course_sequence=sequence, course_request="Include food labels."))
    assert result["next_lesson_id"] == sequence[1]["lesson_id"]
    assert result["next_lesson_title"] == sequence[1]["title"]
    assert result["content"].endswith("Next lesson: Energy and balance.")
    assert "Vitamins and minerals" in client.calls[0]
    assert "Include food labels." in client.calls[0]
    payload["content"] += "\n\nIn the next lesson we will cover vitamins."
    corrected = asyncio.run(agent._author_lesson_with_llm(lesson, subject="Nutrition", module_title="Foundations", curriculum_title="Nutrition", course_sequence=sequence))
    assert "cover vitamins" not in corrected["content"]
    assert corrected["content"].endswith("Next lesson: Energy and balance.")
    assert corrected["sequence_review"]["removed_forward_promises"]


def test_numerical_study_examples_must_be_labeled(agent):
    lesson = {"lesson_id": "n1", "title": "Nutrition studies"}
    body = ("Nutrition studies need careful comparison of methods, populations, and limitations before applying findings. " * 20).strip()
    payload = {"title": lesson["title"], "summary": "Evaluate evidence.", "content": body + "\n\nA study of 100 participants found a 40% improvement.",
               "objectives": ["Distinguish observations from causes"], "estimated_minutes": 20,
               "teaching_points": ["Comparisons require context.", "Associations are not causes.", "Population differences matter."],
               "examples": ["Trace an illustrative comparison with two groups.", "Identify alternative explanations in a scenario."]}
    with pytest.raises(LessonAuthoringError) as failure:
        agent._parse_authored_lesson(json.dumps(payload), lesson, subject="Nutrition")
    assert failure.value.code == "unsupported_study_claim"
    payload["content"] = body + "\n\nHypothetical example: a study of 100 participants found a 40% improvement."
    assert agent._parse_authored_lesson(json.dumps(payload), lesson, subject="Nutrition")["status"] == "ready"
