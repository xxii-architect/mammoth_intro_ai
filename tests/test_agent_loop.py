import asyncio
import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from mammoth_os.agent_loop import (
    AgentRun,
    AgentRunner,
    MCPBridge,
    MCPServerConfig,
    RunStore,
    ToolContext,
    ToolRegistry,
    ToolSpec,
    parse_decision,
    register_repo_tools,
    validate_args,
)
from mammoth_os.agent_loop.mcp_client import MCPStdioClient, load_mcp_registry


class ScriptedLLM:
    """Returns queued responses in order; records prompts."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []
        self.model = "scripted"

    async def generate(self, prompt, **kwargs):
        self.prompts.append(prompt)
        item = self.responses.pop(0) if self.responses else {"final": "fallback final"}
        return item if isinstance(item, str) else json.dumps(item)


def _collect(agen):
    async def _run():
        return [event async for event in agen]
    return asyncio.run(_run())


@pytest.fixture()
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("def hello():\n    return 'hi'\n", encoding="utf-8")
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (root / "README.md").write_text("# Demo\n", encoding="utf-8")
    return root


def _runner(llm, tmp_path, registry=None, **kwargs):
    if registry is None:
        registry = ToolRegistry()
        register_repo_tools(registry)
    return AgentRunner(registry, lambda: llm, RunStore(tmp_path / "runs"), **kwargs), registry


def test_reasoning_lane_guidance_reaches_decision_and_final_prompts(tmp_path):
    runner, _ = _runner(ScriptedLLM([]), tmp_path)
    run = AgentRun(id="run-0123456789abcdef", user_id="learner", message="Compare two options", agent_id="reasoning_agent")
    ctx = ToolContext(user_id="learner")
    for prompt in (runner._build_prompt(run, ctx), runner._final_prompt(run, ctx)):
        assert "plausible alternative explanation" in prompt
        assert "primary sources first" in prompt
        assert "Brainstorming does not require" in prompt
        assert "do not discard an idea merely" in prompt
        assert "not externally verified fact" in prompt
        assert "not private chain-of-thought" in prompt
    run.agent_id = "coding_agent"
    assert "divergent exploration" not in runner._build_prompt(run, ctx)


def test_validate_args_subset():
    schema = {
        "type": "object",
        "properties": {"q": {"type": "string", "maxLength": 3}, "n": {"type": "integer", "minimum": 1}},
        "required": ["q"],
        "additionalProperties": False,
    }
    assert validate_args(schema, {"q": "abc", "n": 2}) == []
    errors = validate_args(schema, {"q": "abcd", "n": 0, "x": 1})
    assert any("longer" in e for e in errors)
    assert any("minimum" in e for e in errors)
    assert any("not allowed" in e for e in errors)
    assert validate_args(schema, {}) == ["args.q: required"]
    assert validate_args({"type": "integer"}, True) == ["args: expected integer"]


def test_parse_decision_handles_fences_and_prose():
    assert parse_decision('```json\n{"final": "ok"}\n```') == {"final": "ok"}
    assert parse_decision('Sure! {"tool": "x", "args": {}} done')["tool"] == "x"
    assert parse_decision("plain answer") is None
    assert parse_decision('{"other": 1}') is None


@pytest.mark.parametrize("tool,repeated", [
    ("owner_execution_run", True), ("owner_execution_apply", True), ("owner_execution_prepare", False),
])
def test_read_does_not_make_consumed_execution_approval_reusable(tool, repeated):
    run = AgentRun(id=AgentRun.new_id(), user_id="owner", message="Edit")
    args = {"execution_id": "job", "approval_digest": "digest"}
    run.transcript = [
        {"tool": tool, "args": args, "result": {"status": "error"}},
        {"tool": "repo_read_file", "args": {"path": "app.py"}, "result": {"status": "ok"}},
    ]
    assert AgentRunner._is_repeat(run, tool, args) is repeated


def test_run_reads_file_then_answers(tmp_path, repo):
    llm = ScriptedLLM([
        {"reasoning": "Need the source.", "plan": ["Read app.py", "Answer"], "tool": "repo_read_file", "args": {"path": "src/app.py"}},
        {"reasoning": "Have it.", "final": "hello() returns 'hi'."},
    ])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="What does hello return?")
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant", repo_slug="me/demo")
    events = _collect(runner.start(run, ctx))
    types = [e.type for e in events]
    assert types[0] == "run.started"
    assert "plan.updated" in types and "reasoning.summary" in types
    call = next(e for e in events if e.type == "tool.call")
    result = next(e for e in events if e.type == "tool.result")
    assert call.data["trace_kind"] == "read"
    assert "return 'hi'" in result.data["result"]["content"]
    assert "Decision budget remaining:" in llm.prompts[0]
    assert "owner_execution_prepare for owner" in llm.prompts[0]
    assert types[-1] == "run.completed"
    assert events[-1].data["reply"] == "hello() returns 'hi'."
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert "return 'hi'" in llm.prompts[1]
    stored = runner.store.get(run.id, "u1")
    assert stored is not None and stored.status == "completed"
    assert runner.store.get(run.id, "someone-else") is None


def test_requested_application_cannot_complete_on_a_prose_claim(tmp_path, repo):
    llm = ScriptedLLM([{"final": "Done, everything was applied."}])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Make this change",
                   request={"completion_goal": "applied"})
    events = _collect(runner.start(run, ToolContext(user_id="u1", repo_root=repo)))
    assert run.status == "partial" and run.failure_code == "missing_evidence"
    assert events[-1].data["progress"]["goal_met"] is False
    assert run.public()["can_continue"] is True
    assert run.reply.startswith("Incomplete: the required result is applied")
    loaded = RunStore(tmp_path / "runs").get(run.id, "u1")
    assert loaded.completion_goal == "applied" and loaded.progress()["stage"] == "answer"


def test_goal_cannot_be_lowered_and_read_evidence_can_be_recalled(tmp_path, repo):
    llm = ScriptedLLM([
        {"tool": "repo_read_file", "args": {"path": "src/app.py"}},
        {"goal": "answer", "tool": "repo_recall_observation", "args": {"observation": 0}},
        {"goal": "answer", "final": "Only inspected; not prepared."},
    ])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Prepare changes",
                   request={"completion_goal": "proposal"})
    _collect(runner.start(run, ToolContext(user_id="u1", repo_root=repo)))
    assert run.completion_goal == "proposal" and run.status == "partial"
    assert run.transcript[1]["result"]["content"] == run.transcript[0]["result"]["content"]
    assert run.progress()["inspected"][0]["content_sha256"]
    assert "Persistent work evidence" in llm.prompts[-1]


def test_recall_rejects_stale_file_and_other_run_evidence(tmp_path, repo):
    from mammoth_os.agent_loop.builtin_tools import _read_file, _recall_observation
    ctx = ToolContext(user_id="u1", repo_root=repo)
    result = _read_file({"path": "src/app.py"}, ctx)
    ctx.extras["observations"] = [{"tool": "repo_read_file", "result": result}]
    (repo / "src" / "app.py").write_text("changed")
    assert _recall_observation({"observation": 0}, ctx)["code"] == "stale_observation"
    ctx.extras["observations"] = []
    assert _recall_observation({"observation": 0}, ctx)["code"] == "not_found"


def test_failed_checks_preserve_blocker_without_fabricating_validation():
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Validate",
                   completion_goal="validated", status="partial")
    run.transcript = [{"tool": "owner_execution_run", "result": {
        "status": "error", "execution": {
            "id": "exec-failed", "status": "failed", "error": "Candidate build failed.",
            "checks": {"candidate": {"passed": False}},
        },
    }}]
    progress = run.progress()
    assert progress["stage"] == "proposal" and progress["goal_met"] is False
    assert progress["blocker"] == "Candidate build failed." and progress["state"] == "blocked"


def test_final_prompt_adapts_depth_and_includes_recent_conversation(tmp_path):
    llm = ScriptedLLM([])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(
        id=AgentRun.new_id(),
        user_id="u1",
        message="Compare the tradeoffs and give me a thorough migration plan.",
        request={"history_text": "user: We use PostgreSQL.\nassistant: Got it."},
    )

    prompt = runner._final_prompt(run)

    assert "simple requests get a brief, natural reply" in prompt
    assert "multi-part, technical, consequential, or explicitly thorough requests" in prompt
    assert "Do not reveal private chain-of-thought" in prompt
    assert "We use PostgreSQL." in prompt
    assert "Do not output JSON" in prompt


def test_prompts_state_connected_repo_context(tmp_path, repo):
    llm = ScriptedLLM([])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="What does this repo do?")

    platform_ctx = ToolContext(user_id="u1", is_admin=True, repo_root=repo, repo_scope="platform", repo_slug="platform")
    for prompt in (runner._build_prompt(run, platform_ctx), runner._final_prompt(run, platform_ctx)):
        assert "connected to MammothOS platform repository (owner only)" in prompt
        assert "proposal-only" in prompt

    tenant_ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant", repo_slug="me/demo")
    assert "connected to me/demo (scope=tenant)" in runner._final_prompt(run, tenant_ctx)

    none_ctx = ToolContext(user_id="u1")
    assert "No repository is connected" in runner._build_prompt(run, none_ctx)
    assert "No repository is connected" in runner._final_prompt(run, none_ctx)


def test_direct_final_answer_sees_repo_context(tmp_path, repo):
    llm = ScriptedLLM([{"reasoning": "Wrap up.", "tool": None, "final": None}, "It is a demo repo."])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Do you have my repo?")
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant", repo_slug="me/demo")
    events = _collect(runner.start(run, ctx))
    assert events[-1].type == "run.completed"
    assert "connected to me/demo" in llm.prompts[-1]


@pytest.mark.parametrize("path", [".env", "../outside.txt", "/etc/passwd", "C:/Windows/win.ini", ".git/config"])
def test_repo_tools_refuse_secrets_and_escapes(tmp_path, repo, path):
    registry = ToolRegistry()
    register_repo_tools(registry)
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant")
    result = asyncio.run(registry.invoke("repo_read_file", {"path": path}, ctx))
    assert result["status"] == "error"


def test_repo_list_hides_secrets(tmp_path, repo):
    registry = ToolRegistry()
    register_repo_tools(registry)
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant")
    result = asyncio.run(registry.invoke("repo_list_files", {}, ctx))
    assert "src/app.py" in result["files"]
    assert ".env" not in result["files"]


@pytest.mark.parametrize("tracked", [False, True])
def test_repo_tools_exclude_secret_named_directories(repo, tracked):
    private = repo / "credentials-vault" / "nested"
    private.mkdir(parents=True)
    (private / "data.txt").write_text("private-needle", encoding="utf-8")
    (repo / "src" / "public.txt").write_text("private-needle", encoding="utf-8")
    if tracked:
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "add", "-f", "--", "."], cwd=repo, check=True, capture_output=True)
    registry = ToolRegistry()
    register_repo_tools(registry)
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant")
    path = "credentials-vault/nested/data.txt"
    read = asyncio.run(registry.invoke("repo_read_file", {"path": path}, ctx))
    listing = asyncio.run(registry.invoke("repo_list_files", {}, ctx))
    scoped_listing = asyncio.run(registry.invoke("repo_list_files", {"path": "credentials-vault"}, ctx))
    search = asyncio.run(registry.invoke("repo_search", {"query": "private-needle"}, ctx))
    proposal = asyncio.run(registry.invoke("repo_propose_patch", {
        "title": "Change file", "files": [{"path": path, "content": "replacement"}],
    }, ctx))
    assert read["code"] == "invalid_path"
    assert scoped_listing["code"] == "invalid_path"
    assert path not in listing["files"]
    assert {match["path"] for match in search["matches"]} == {"src/public.txt"}
    assert proposal["code"] == "invalid_path"


def test_repo_tools_exclude_nested_git_metadata(repo):
    metadata = repo / "src" / ".GiT"
    metadata.mkdir()
    (metadata / "config").write_text("private-needle", encoding="utf-8")
    registry = ToolRegistry()
    register_repo_tools(registry)
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant")
    read = asyncio.run(registry.invoke("repo_read_file", {"path": "src/.GiT/config"}, ctx))
    listing = asyncio.run(registry.invoke("repo_list_files", {}, ctx))
    search = asyncio.run(registry.invoke("repo_search", {"query": "private-needle"}, ctx))
    assert read["code"] == "invalid_path"
    assert "src/.GiT/config" not in listing["files"]
    assert search["matches"] == []


def test_repo_tools_hidden_without_repo():
    registry = ToolRegistry()
    register_repo_tools(registry)
    ctx = ToolContext(user_id="u1")
    assert registry.catalog(ctx) == []
    result = asyncio.run(registry.invoke("repo_read_file", {"path": "x"}, ctx))
    assert result["code"] == "unknown_tool"


def test_propose_patch_returns_diff_without_writing(tmp_path, repo):
    llm = ScriptedLLM([
        {"tool": "repo_propose_patch", "args": {"title": "Change greeting", "files": [{"path": "src/app.py", "content": "def hello():\n    return 'hello'\n"}]}},
        {"final": "Proposed."},
    ])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Change greeting")
    ctx = ToolContext(user_id="u1", is_admin=True, repo_root=repo, repo_scope="platform")
    events = _collect(runner.start(run, ctx))
    diff = next(e for e in events if e.type == "diff.proposed")
    assert "+    return 'hello'" in diff.data["diff"]
    assert (repo / "src" / "app.py").read_text(encoding="utf-8") == "def hello():\n    return 'hi'\n"


def test_admin_only_tool_hidden_from_tenants():
    registry = ToolRegistry()
    registry.register(ToolSpec(name="ops", description="", input_schema={"type": "object"}, tier="exec", handler=lambda a, c: {}, admin_only=True))
    assert registry.catalog(ToolContext(user_id="u")) == []
    assert [t["name"] for t in registry.catalog(ToolContext(user_id="u", is_admin=True))] == ["ops"]


def test_exec_tool_requires_approval_then_resumes(tmp_path):
    calls = []
    registry = ToolRegistry()
    registry.register(ToolSpec(
        name="run_tests", description="Run tests", input_schema={"type": "object"}, tier="exec",
        handler=lambda a, c: calls.append(a) or {"status": "ok", "passed": True},
    ))
    llm = ScriptedLLM([
        {"reasoning": "Run tests.", "tool": "run_tests", "args": {}},
        {"final": "Tests pass."},
    ])
    runner, _ = _runner(llm, tmp_path, registry=registry)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="run tests")
    ctx = ToolContext(user_id="u1")
    events = _collect(runner.start(run, ctx))
    assert events[-1].type == "run.awaiting_approval"
    assert calls == []
    approval = next(e for e in events if e.type == "approval.requested").data

    bad = _collect(runner.resume(run, ctx, approval_id="apr-wrong", approved=True))
    assert bad[-1].type == "run.failed"

    resumed = _collect(runner.resume(run, ctx, approval_id=approval["id"], approved=True))
    types = [e.type for e in resumed]
    assert types[0] == "approval.resolved"
    assert "tool.result" in types and types[-1] == "run.completed"
    assert calls == [{}]


def test_rejected_approval_is_reported_to_model(tmp_path):
    registry = ToolRegistry()
    registry.register(ToolSpec(name="danger", description="", input_schema={"type": "object"}, tier="exec", handler=lambda a, c: {"status": "ok"}))
    llm = ScriptedLLM([{"tool": "danger", "args": {}}, {"final": "Okay, skipped."}])
    runner, _ = _runner(llm, tmp_path, registry=registry)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="x")
    ctx = ToolContext(user_id="u1")
    approval = next(e for e in _collect(runner.start(run, ctx)) if e.type == "approval.requested").data
    resumed = _collect(runner.resume(run, ctx, approval_id=approval["id"], approved=False, note="no"))
    assert resumed[-1].type == "run.completed"
    assert '"rejected"' in llm.prompts[-1]


def test_cancel_stops_before_next_step(tmp_path, repo):
    llm = ScriptedLLM([{"tool": "repo_list_files", "args": {}}, {"final": "never"}])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="x")
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant")

    async def _go():
        out = []
        async for event in runner.start(run, ctx):
            out.append(event)
            if event.type == "tool.result":
                runner.cancel(run)
        return out

    events = asyncio.run(_go())
    assert events[-1].type == "run.cancelled"


def test_step_budget_forces_final(tmp_path, repo):
    llm = ScriptedLLM([
        {"tool": "repo_list_files", "args": {"limit": 1}},
        {"tool": "repo_list_files", "args": {"limit": 2}},
        {"final": "Summary."},
    ])
    runner, _ = _runner(llm, tmp_path, max_steps=2)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="x")
    events = _collect(runner.start(run, ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant")))
    assert events[-1].type == "run.partial"
    assert events[-1].data["code"] == "step_limit"
    assert events[-1].data["can_continue"]
    assert events[-1].data["reply"] == "Summary."
    assert sum(1 for e in events if e.type == "tool.call") == 2
    assert "Do not output JSON" in llm.prompts[-1]


def test_coding_discovery_checkpoint_exposes_reads_not_more_searches(tmp_path, repo):
    class Model(ScriptedLLM):
        async def generate(self, prompt, **kwargs):
            names = set(kwargs["decision_schema"]["properties"]["tool"]["enum"])
            if len(self.prompts) == 2:
                assert "repo_search" not in names and "repo_list_files" not in names
                assert "repo_read_file" in names
                assert "Discovery checkpoint" in prompt
            return await super().generate(prompt, **kwargs)

    model = Model([
        {"tool": "repo_search", "args": {"query": "hello", "path": "src"}},
        {"tool": "repo_search", "args": {"query": "return", "path": "src/app.py"}},
        {"tool": "repo_read_file", "args": {"path": "src/app.py", "start_line": 1, "end_line": 2}},
        {"tool": "repo_propose_patch", "args": {"title": "Greeting", "files": [
            {"path": "src/app.py", "edits": [{"old": "'hi'", "new": "'hey'"}]},
        ]}},
        {"final": "Saved an inspected proposal; not applied."},
    ])
    runner, _ = _runner(model, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", agent_id="coding_agent", message="Edit greeting",
                   request={"completion_goal": "proposal"})
    events = _collect(runner.start(run, ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant")))
    assert events[-1].type == "run.completed"
    assert [step["tool"] for step in run.transcript] == [
        "repo_search", "repo_search", "repo_read_file", "repo_propose_patch",
    ]
    assert (repo / "src" / "app.py").read_text() == "def hello():\n    return 'hi'\n"


def test_discovery_checkpoint_does_not_invent_source_locations(tmp_path):
    runner, _ = _runner(ScriptedLLM([]), tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", agent_id="coding_agent", message="Find target")
    run.transcript = [
        {"tool": "repo_search", "result": {"status": "ok", "matches": []}},
        {"tool": "repo_list_files", "result": {"status": "ok", "files": ["README.md"]}},
    ]
    assert not runner._discovery_read_due(run)
    run.transcript[0]["result"]["matches"] = [{"path": "src/app.py", "line": 1}]
    assert runner._discovery_read_due(run)
    run.transcript.append({"tool": "repo_read_file", "result": {"status": "ok", "content": "real source"}})
    assert not runner._discovery_read_due(run)
    run.agent_id = "research_agent"
    run.transcript.pop()
    assert not runner._discovery_read_due(run)


@pytest.mark.parametrize("tracked", [False, True])
def test_repo_search_scopes_literal_file_and_directory_and_preserves_policy(repo, tracked):
    from mammoth_os.agent_loop.builtin_tools import _search
    (repo / "README.md").write_text("hello docs", encoding="utf-8")
    (repo / "src" / "[target].py").write_text("hello bracket", encoding="utf-8")
    if tracked:
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "add", "."], cwd=repo, check=True)
    ctx = ToolContext(user_id="u1", repo_root=repo)
    result = _search({"query": "hello", "path": "src/app.py"}, ctx)
    assert result["path"] == "src/app.py"
    assert [match["path"] for match in result["matches"]] == ["src/app.py"]
    directory = _search({"query": "hello", "path": "src"}, ctx)
    assert {match["path"] for match in directory["matches"]} == {"src/app.py", "src/[target].py"}
    literal = _search({"query": "hello", "path": "src/[target].py"}, ctx)
    assert len(literal["matches"]) == 1
    for path in ["../outside", ".env", ".git/config", "C:\\outside", "missing.py"]:
        assert _search({"query": "hello", "path": path}, ctx)["code"] == "invalid_path"
    assert _search({"query": "-e", "path": "src"}, ctx)["status"] == "ok"


def test_optional_run_router_selects_client_without_breaking_zero_argument_factory(tmp_path, repo):
    routed = []
    model = ScriptedLLM([{"final": "Observed answer only."}])
    runner, _ = _runner(None, tmp_path, llm_router=lambda run: routed.append(run.agent_id) or model)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", agent_id="coding_agent", message="Explain")
    events = _collect(runner.start(run, ToolContext(user_id="u1", repo_root=repo)))
    assert routed == ["coding_agent"] and events[-1].type == "run.completed"


def test_repeated_identical_call_is_not_re_executed(tmp_path, repo):
    llm = ScriptedLLM([
        {"tool": "repo_read_file", "args": {"path": "README.md"}},
        {"tool": "repo_read_file", "args": {"path": "README.md"}},
        "The README is a demo heading.",
    ])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="x")
    events = _collect(runner.start(run, ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant")))
    assert sum(1 for e in events if e.type == "tool.call") == 1
    assert events[-1].data["reply"] == "The README is a demo heading."


def test_offline_local_adapter_is_honest(tmp_path):
    runner, _ = _runner(ScriptedLLM(['[LOCAL_ADAPTER] {"final": "echo"}']), tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="hi")
    events = _collect(runner.start(run, ToolContext(user_id="u1")))
    assert events[-1].type == "run.failed"
    assert events[-1].data["offline"] is True
    assert "No language model provider" in events[-1].data["reply"]


def test_non_json_reply_becomes_final(tmp_path):
    runner, _ = _runner(ScriptedLLM(["Just a plain answer."]), tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="hi")
    events = _collect(runner.start(run, ToolContext(user_id="u1")))
    assert events[-1].data["reply"] == "Just a plain answer."


FAKE_MCP_SERVER = textwrap.dedent(
    """
    import json, sys
    for line in sys.stdin:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        method = msg.get("method")
        if method == "initialize":
            result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "0"}}
        elif method == "tools/list":
            result = {"tools": [{"name": "echo", "inputSchema": {"type": "object"}}]}
        elif method == "tools/call":
            text = json.dumps(msg["params"]["arguments"])
            result = {"content": [{"type": "text", "text": "echo:" + text}]}
        else:
            result = {}
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}) + "\\n")
        sys.stdout.flush()
    """
)


def test_mcp_bridge_calls_allowlisted_tool(tmp_path):
    script = tmp_path / "fake_mcp.py"
    script.write_text(FAKE_MCP_SERVER, encoding="utf-8")
    server = MCPServerConfig(id="fake", label="Fake", command=sys.executable, args=[str(script)], tools=["echo", "write_file"], access="admin")
    bridge = MCPBridge(tmp_path, servers=[server])
    registry = ToolRegistry()
    bridge.register(registry)

    tenant = ToolContext(user_id="u")
    admin = ToolContext(user_id="owner", is_admin=True)
    assert registry.catalog(tenant) == []
    names = {t["name"]: t for t in registry.catalog(admin)}
    assert names["mcp__fake__write_file"]["requires_approval"] is True
    assert names["mcp__fake__write_file"]["tier"] == "exec"
    assert names["mcp__fake__echo"]["requires_approval"] is False
    assert names["mcp__fake__echo"]["tier"] == "read"

    async def _call():
        try:
            return await registry.invoke("mcp__fake__echo", {"x": 1}, admin)
        finally:
            await bridge.close()

    result = asyncio.run(_call())
    assert result["status"] == "ok"
    assert result["content"] == 'echo:{"x": 1}'


def test_mcp_close_allows_server_to_exit_on_stdin_eof(tmp_path):
    script = tmp_path / "fake_mcp.py"
    marker = tmp_path / "closed.txt"
    script.write_text(FAKE_MCP_SERVER + "\nwith open(sys.argv[1], 'w') as f:\n    f.write('closed')\n", encoding="utf-8")

    async def run():
        client = MCPStdioClient([sys.executable, str(script), str(marker)], cwd=tmp_path)
        await client.start()
        await client.close()
        assert not client.running

    asyncio.run(run())
    assert marker.read_text(encoding="utf-8") == "closed"


def test_repo_mcp_configs_are_admin_only():
    root = Path(__file__).resolve().parents[1]
    servers = load_mcp_registry(root)
    assert servers, "mcp/index.json should load"
    assert all(s.access == "admin" for s in servers)


def test_external_filesystem_mcp_disabled_but_builtin_repo_tools_available(tmp_path):
    root = Path(__file__).resolve().parents[1]
    index = json.loads((root / "mcp" / "index.json").read_text(encoding="utf-8"))
    entry = next(item for item in index["servers"] if item["id"] == "filesystem")
    config = json.loads((root / "mcp" / "filesystem.json").read_text(encoding="utf-8"))
    assert entry["enabled"] is False
    assert config["enabled"] is False
    registry = ToolRegistry()
    register_repo_tools(registry)
    MCPBridge(root).register(registry)
    owner = ToolContext(user_id="owner", is_admin=True, repo_root=tmp_path, repo_scope="platform")
    names = {tool["name"] for tool in registry.catalog(owner)}
    assert not any(name.startswith("mcp__filesystem__") for name in names)
    assert {"repo_list_files", "repo_read_file", "repo_search", "repo_propose_patch"}.issubset(names)


def test_tenant_mcp_is_unavailable_without_process_isolation(tmp_path, caplog):
    server = MCPServerConfig(id="tenant", label="Tenant", command="example",
                             tools=["read_file", "write_file"], access="tenant", category="repo")
    registry = ToolRegistry()
    MCPBridge(tmp_path, servers=[server]).register(registry)
    assert "process isolation and path enforcement are required" in caplog.text
    tenant = ToolContext(user_id="user", repo_root=tmp_path, repo_scope="tenant")
    assert registry.catalog(tenant) == []
    result = asyncio.run(registry.invoke("mcp__tenant__read_file", {"path": ".env"}, tenant))
    assert result["status"] == "error" and result["code"] == "unknown_tool"


def test_repo_category_mcp_requires_platform_scope_and_never_pushes(tmp_path):
    server = MCPServerConfig(id="git", label="Git", command="git", tools=["git_status"], approval_required_tools=["git_commit", "git_push"], category="repo")
    registry = ToolRegistry()
    MCPBridge(tmp_path, servers=[server]).register(registry)
    assert "mcp__git__git_push" not in registry.names()
    owner_no_repo = ToolContext(user_id="owner", is_admin=True)
    owner_platform = ToolContext(user_id="owner", is_admin=True, repo_root=tmp_path, repo_scope="platform")
    owner_tenant = ToolContext(user_id="owner", is_admin=True, repo_root=tmp_path, repo_scope="tenant")
    assert registry.catalog(owner_no_repo) == []
    assert registry.catalog(owner_tenant) == []
    names = {t["name"]: t for t in registry.catalog(owner_platform)}
    assert set(names) == {"mcp__git__git_status", "mcp__git__git_commit"}
    assert names["mcp__git__git_commit"]["requires_approval"] is True
    assert names["mcp__git__git_commit"]["tier"] == "exec"

def test_propose_patch_accepts_small_edits(tmp_path, repo):
    registry = ToolRegistry()
    register_repo_tools(registry)
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="platform")
    args = {"title": "Change greeting", "files": [{"path": "src/app.py", "edits": [{"old": "return 'hi'", "new": "return 'hello'"}]}]}
    result = asyncio.run(registry.invoke("repo_propose_patch", args, ctx))
    assert result["status"] == "ok"
    assert "+    return 'hello'" in result["diff"] and "-    return 'hi'" in result["diff"]
    assert (repo / "src" / "app.py").read_text(encoding="utf-8").endswith("return 'hi'\n")


@pytest.mark.parametrize("change,code", [
    ({"path": "src/app.py", "edits": [{"old": "missing text", "new": "x"}]}, "edit_mismatch"),
    ({"path": "src/new.py", "edits": [{"old": "a", "new": "b"}]}, "not_found"),
    ({"path": "src/app.py", "content": "x", "edits": [{"old": "def", "new": "x"}]}, "invalid_change"),
    ({"path": "src/app.py"}, "invalid_change"),
])
def test_propose_patch_edit_errors(tmp_path, repo, change, code):
    registry = ToolRegistry()
    register_repo_tools(registry)
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="platform")
    result = asyncio.run(registry.invoke("repo_propose_patch", {"title": "Bad edit", "files": [change]}, ctx))
    assert result["status"] == "error" and result["code"] == code


TRUNCATED = '{"reasoning":"Ready to patch.","plan":[],"tool":"repo_propose_patch","args":{"title":"Big","files":[{"path":"src/app.py","content":"def hello():\\n    ret'


def test_truncated_decision_is_never_shown_and_model_retries(tmp_path, repo):
    llm = ScriptedLLM([
        TRUNCATED,
        {"reasoning": "Use a small edit.", "tool": "repo_propose_patch",
         "args": {"title": "Greeting", "files": [{"path": "src/app.py", "edits": [{"old": "'hi'", "new": "'hey'"}]}]}},
        {"reasoning": "Done.", "final": "Proposed a one-line patch."},
    ])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Change the greeting")
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="platform")
    events = _collect(runner.start(run, ctx))
    assert "did not pass the completion/decision checks" in llm.prompts[1]
    assert any(e.type == "diff.proposed" for e in events)
    assert events[-1].type == "run.completed"
    assert events[-1].data["reply"] == "Proposed a one-line patch."
    assert all('"tool"' not in str(e.data.get("text") or "") for e in events if e.type == "message.delta")


def test_repeated_truncation_ends_with_clean_message(tmp_path, repo):
    llm = ScriptedLLM([TRUNCATED, TRUNCATED, TRUNCATED])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Rewrite everything")
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="platform")
    events = _collect(runner.start(run, ctx))
    reply = events[-1].data["reply"]
    assert events[-1].type == "run.failed"
    assert events[-1].data["code"] == "invalid_response"
    assert "Continue task" in reply and "{" not in reply
    assert run.steps == 0


def test_output_limit_retry_is_bounded_and_owner_guidance_is_not_proposal_only(tmp_path, repo):
    from mammoth_os.agent_loop.runner import (
        DECISION_OUTPUT_TOKENS,
        REPAIR_OUTPUT_TOKENS,
    )
    from mammoth_os.llm_completion import Completion
    class Model:
        def __init__(self):
            self.limits = []
            self.prompts = []
        async def generate_completion(self, prompt, **kwargs):
            self.limits.append(kwargs["max_tokens"])
            self.prompts.append(prompt)
            if len(self.limits) == 1:
                return Completion(text=TRUNCATED, finish_reason="length")
            return Completion(text='{"final":"Could not prepare this change."}', finish_reason="stop")
    model = Model()
    runner, _ = _runner(model, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Change code",
                   request={"completion_goal": "applied"})
    events = _collect(runner.start(run, ToolContext(user_id="u1", repo_root=repo)))
    assert model.limits == [DECISION_OUTPUT_TOKENS, REPAIR_OUTPUT_TOKENS]
    assert REPAIR_OUTPUT_TOKENS == 8192
    assert "owner_execution_prepare" in model.prompts[1]
    assert "Do not reread unchanged excerpts" in model.prompts[1]
    assert events[-1].type == "run.partial"
    assert run.diagnostics[1]["output_token_limit"] == REPAIR_OUTPUT_TOKENS


def test_inventory_retains_current_head_and_observation_indices_do_not_shift(tmp_path):
    runner, _ = _runner(ScriptedLLM([]), tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Change code")
    run.transcript = [{"tool": "owner_execution_status", "result": {
        "status": "ok", "base_sha": "a" * 40, "isolation": {"ready": True, "profiles": {"ui_build": True}},
    }}] + [{"tool": "repo_read_file", "result": {"status": "ok", "path": f"file-{i}"}} for i in range(12)]
    assert run.progress()["readiness"]["base_sha"] == "a" * 40
    observations = runner._observations_text(run)
    assert "[3] repo_read_file" in observations and "[12] repo_read_file" in observations


def test_response_repairs_do_not_evict_recent_source_excerpts(tmp_path):
    runner, _ = _runner(ScriptedLLM([]), tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Edit")
    content = "x" * 2500 + "\nEXACT_HEADER_END"
    run.transcript = [
        {"tool": "repo_read_file", "result": {"status": "ok", "content": content, "start_line": 1}},
        {"tool": "repo_read_file", "result": {"status": "ok", "content": "toolbar", "start_line": 1}},
        {"tool": "(invalid response)", "result": {"code": "output_limit"}},
        {"tool": "(blocked repeat)", "result": {"code": "repeated_tool"}},
    ]
    assert "EXACT_HEADER_END" in runner._observations_text(run)


@pytest.mark.parametrize("goal,ready,read,expected", [
    ("answer", True, True, 4096),
    ("proposal", True, True, 4096),
    ("applied", False, True, 4096),
    ("applied", True, False, 4096),
    ("validated", True, True, 8192),
    ("applied", True, True, 8192),
])
def test_larger_output_budget_requires_owner_goal_readiness_and_source(tmp_path, goal, ready, read, expected):
    from mammoth_os.llm_completion import Completion

    class Model:
        async def generate_completion(self, prompt, **kwargs):
            assert kwargs["max_tokens"] == expected
            return Completion(text='{"final":"Observed only."}')

    runner, _ = _runner(Model(), tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Edit", completion_goal=goal)
    run.transcript = [
        {"tool": "owner_execution_status", "result": {"status": "ok" if ready else "error"}},
        {"tool": "repo_read_file", "result": {"status": "ok" if read else "error", "content": "source"}},
    ]
    asyncio.run(runner._generate(run, "Choose next action."))
    assert run.diagnostics[-1]["output_token_limit"] == expected


def test_owner_edit_budget_and_duplicate_repair_reach_preparation_approval(tmp_path, repo):
    from mammoth_os.agent_loop.runner import (
        DECISION_OUTPUT_TOKENS,
        OWNER_EDIT_OUTPUT_TOKENS,
    )
    from mammoth_os.llm_completion import Completion

    read = {"tool": "repo_read_file", "args": {"path": "src/app.py"}}
    responses = [
        {"tool": "owner_execution_status", "args": {}},
        read,
        Completion(text=TRUNCATED, finish_reason="length"),
        read,
        {"tool": "owner_execution_prepare", "args": {"base_sha": "a" * 40, "changes": [
            {"path": "src/app.py", "edits": [{"old": "'hi'", "new": "'hey'"}]},
        ]}},
    ]

    class Model:
        def __init__(self):
            self.limits, self.prompts = [], []

        async def generate_completion(self, prompt, **kwargs):
            self.limits.append(kwargs["max_tokens"])
            self.prompts.append(prompt)
            item = responses.pop(0)
            return item if isinstance(item, Completion) else Completion(text=json.dumps(item))

    model = Model()
    registry = ToolRegistry()
    register_repo_tools(registry)
    registry.register(ToolSpec(
        name="owner_execution_status", description="", input_schema={"type": "object"}, tier="read",
        handler=lambda a, c: {"status": "ok", "base_sha": "a" * 40},
    ))
    prepared = []
    registry.register(ToolSpec(
        name="owner_execution_prepare", description="", input_schema={"type": "object"}, tier="write",
        handler=lambda a, c: prepared.append(a) or {"status": "ok"}, requires_approval=True,
    ))
    runner, _ = _runner(model, tmp_path, registry)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Change greeting",
                   request={"completion_goal": "applied"})
    events = _collect(runner.start(run, ToolContext(user_id="u1", repo_root=repo, repo_scope="platform")))
    assert model.limits == [DECISION_OUTPUT_TOKENS] * 2 + [OWNER_EDIT_OUTPUT_TOKENS] * 3
    assert "duplicate repo_read_file call was not executed" in model.prompts[-1]
    assert "return 'hi'" in model.prompts[-1]
    assert events[-1].type == "run.awaiting_approval"
    assert run.pending_approval["tool"] == "owner_execution_prepare"
    assert prepared == []
    assert sum(event.type == "tool.call" for event in events) == 2
    assert run.steps == 3
    assert [event.data["code"] for event in events if event.type == "run.recovering"] == [
        "output_limit", "repeated_tool",
    ]


def test_duplicate_correction_is_bounded_and_never_reexecutes(tmp_path, repo):
    read = {"tool": "repo_read_file", "args": {"path": "README.md"}}
    llm = ScriptedLLM([read, read, read, {"final": "Stopped repeating; no change prepared."}])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Edit", request={"completion_goal": "applied"})
    events = _collect(runner.start(run, ToolContext(user_id="u1", repo_root=repo)))
    assert sum(event.type == "tool.call" for event in events) == 1
    assert sum(event.type == "run.recovering" for event in events) == 1
    assert events[-1].type == "run.partial"
    assert events[-1].data["code"] == "repeated_tool"
    assert len(llm.prompts) == 4


def test_repeat_guard_allows_required_reread_and_retry_after_edit_mismatch():
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Edit")
    read = {"tool": "repo_read_file", "args": {"path": "app.py"}, "result": {"status": "ok"}}
    edit = {"tool": "owner_execution_prepare", "args": {"changes": []},
            "result": {"status": "error", "code": "edit_mismatch"}}
    run.transcript = [read, edit]
    assert AgentRunner._is_repeat(run, "repo_read_file", read["args"]) is False
    run.transcript.append(read)
    assert AgentRunner._is_repeat(run, "repo_read_file", read["args"]) is True
    assert AgentRunner._is_repeat(run, "owner_execution_prepare", edit["args"]) is False
    run.transcript.append({**edit, "result": {"status": "ok"}})
    assert AgentRunner._is_repeat(run, "owner_execution_prepare", edit["args"]) is True


def test_final_answer_hides_truncated_json(tmp_path):
    llm = ScriptedLLM([TRUNCATED])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="x")
    result = asyncio.run(runner._final_answer(run))
    assert "{" not in result["final"] and result["_invalid"] == "invalid_response"


DSML_CALL = (
    'Let me look.\n<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name="repo_search">\n'
    '<｜｜DSML｜｜ parameter name="query" string="true">hello</｜｜DSML｜｜ parameter>\n'
    '<｜｜DSML｜｜ parameter name="max_results" string="false">5</｜｜DSML｜｜ parameter>\n'
    '</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>'
)


def test_parse_dsml_tool_call():
    from mammoth_os.agent_loop.runner import parse_dsml_tool_call
    decision = parse_dsml_tool_call(DSML_CALL)
    assert decision["tool"] == "repo_search"
    assert decision["args"] == {"query": "hello", "max_results": 5}
    assert decision["reasoning"] == "Let me look."
    single_bar = '<｜DSML｜invoke name="repo_read_file"><｜DSML｜parameter name="path" string="true">src/app.py</｜DSML｜parameter></｜DSML｜invoke>'
    assert parse_dsml_tool_call(single_bar)["args"] == {"path": "src/app.py"}
    assert parse_dsml_tool_call("plain text") is None


def test_dsml_tool_calls_execute_instead_of_leaking(tmp_path, repo):
    llm = ScriptedLLM([DSML_CALL, {"reasoning": "Found it.", "final": "hello() is in src/app.py."}])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Where is hello?")
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="platform")
    events = _collect(runner.start(run, ctx))
    call = next(e for e in events if e.type == "tool.call")
    assert call.data["tool"] == "repo_search" and call.data["args"]["max_results"] == 5
    assert events[-1].data["reply"] == "hello() is in src/app.py."
    assert all("DSML" not in str(e.data.get("text") or "") for e in events)


def test_unparseable_dsml_is_never_shown(tmp_path):
    llm = ScriptedLLM(['<｜｜DSML｜｜ calls><｜｜DSML｜｜ invoke name="repo_search">'] * 3)
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="x")
    events = _collect(runner.start(run, ToolContext(user_id="u1")))
    assert "DSML" not in events[-1].data["reply"]

def _big_file(repo, lines=3000):
    body = "".join(f"const line{n} = 'value {n} padded to look like real source code';\n" for n in range(1, lines + 1))
    (repo / "src" / "Big.jsx").write_text(body, encoding="utf-8")


def test_read_file_reaches_the_end_of_large_files(repo):
    _big_file(repo)
    registry = ToolRegistry()
    register_repo_tools(registry)
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant")
    head = asyncio.run(registry.invoke("repo_read_file", {"path": "src/Big.jsx"}, ctx))
    assert head["total_lines"] == 3000
    assert head["next_start_line"] == head["end_line"] + 1
    tail = asyncio.run(registry.invoke("repo_read_file", {"path": "src/Big.jsx", "start_line": 2990}, ctx))
    assert tail["end_line"] == 3000 and "line3000 " in tail["content"]
    assert "next_start_line" not in tail
    past = asyncio.run(registry.invoke("repo_read_file", {"path": "src/Big.jsx", "start_line": 5000}, ctx))
    assert past["code"] == "out_of_range"


def test_observations_show_raw_content_and_never_clip_silently():
    from mammoth_os.agent_loop.runner import render_observation
    content = "\n".join(f'  <div className="row-{n}">"quoted"</div>' for n in range(1, 401))
    result = {"status": "ok", "path": "a.jsx", "start_line": 1, "end_line": 400, "total_lines": 900, "content": content}
    text = render_observation(result, 4_000)
    assert '<div className="row-1">"quoted"</div>' in text  # raw, not JSON-escaped
    assert len(text) <= 4_200
    meta = json.loads(text.split("\n", 1)[0])
    shown_end = meta["end_line"]
    assert shown_end < 400 and meta["next_start_line"] == shown_end + 1
    assert f'row-{shown_end}"' in text and f'row-{shown_end + 1}"' not in text
    assert render_observation({"status": "ok", "matches": ["x" * 5000]}, 1_000).endswith("read a smaller range]")


def test_latest_observation_gets_the_large_budget(tmp_path, repo):
    _big_file(repo)
    llm = ScriptedLLM([
        {"tool": "repo_read_file", "args": {"path": "src/Big.jsx", "start_line": 2601}},
        {"final": "done"},
    ])
    runner, _ = _runner(llm, tmp_path)
    run = AgentRun(id=AgentRun.new_id(), user_id="u1", message="Inspect the end of Big.jsx")
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="tenant")
    _collect(runner.start(run, ctx))
    second_prompt = llm.prompts[1]
    assert "line2601 " in second_prompt and "line2700 " in second_prompt


def test_edit_mismatch_points_to_likely_lines(tmp_path, repo):
    registry = ToolRegistry()
    register_repo_tools(registry)
    ctx = ToolContext(user_id="u1", repo_root=repo, repo_scope="platform", is_admin=True)
    change = {"path": "src/app.py", "edits": [{"old": "def hello():\n  return 'hi'", "new": "x"}]}
    result = asyncio.run(registry.invoke("repo_propose_patch", {"title": "Bad edit hint", "files": [change]}, ctx))
    assert result["code"] == "edit_mismatch"
    assert "line(s) 1" in result["error"]
