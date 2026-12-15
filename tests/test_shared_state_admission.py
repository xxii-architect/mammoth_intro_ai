import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import pytest

from mammoth_os.shared_state import JsonStateStore, StateConflict, StateUnavailable, state_session
from mammoth_os.tenant_admission import CombinedLedger, TenantLedger
from mammoth_os.runtime_ledger import RuntimeLedger, RuntimeLimitReached, ledger_context
from mammoth_os.llm_completion import Completion, complete


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("backend", [None, "local"])
def test_tenant_policy_disabled_does_not_write_and_usage_remains_scoped(monkeypatch, backend):
    import api_server
    import mammoth_os.tenant_admission as admission
    from fastapi.testclient import TestClient

    user_id, outsider_id, tenant_id = (str(uuid.uuid4()) for _ in range(3))
    calls = []

    def rpc(name, params):
        calls.append((name, params["p_user"]))
        assert name == "mammoth_runtime_usage"
        return ({"contract": "mammoth.tenant-usage.v1"} if params["p_user"] == user_id
                else {"error": "membership_required"})

    if backend is None:
        monkeypatch.delenv("MAMMOTH_USAGE_BACKEND", raising=False)
    else:
        monkeypatch.setenv("MAMMOTH_USAGE_BACKEND", backend)
    monkeypatch.setattr(admission, "service_rpc", rpc)
    monkeypatch.setattr(api_server, "_completion_ledger", lambda: None)
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: {
        "id": token, "email": "", "is_admin": False,
    })
    body = {"tenant_id": tenant_id, "daily_token_limit": 10, "daily_usd_limit_micros": None}
    with TestClient(api_server.app) as client:
        assert client.put("/api/runtime/tenant-usage/policy", json=body).status_code == 401
        response = client.put("/api/runtime/tenant-usage/policy",
                              headers={"Authorization": f"Bearer {user_id}"}, json=body)
        assert response.status_code == 503
        assert response.json() == {
            "status": "error",
            "error": "Tenant admission is not enabled; tenant policy was not changed.",
            "code": "tenant_admission_disabled",
            "policy_outcome": "not_saved",
        }
        assert calls == []
        assert client.get(f"/api/runtime/tenant-usage?tenant_id={tenant_id}",
                          headers={"Authorization": f"Bearer {user_id}"}).status_code == 200
        assert client.get(f"/api/runtime/tenant-usage?tenant_id={tenant_id}",
                          headers={"Authorization": f"Bearer {outsider_id}"}).status_code == 403
        assert client.get(f"/api/runtime/tenant-usage?tenant_id={tenant_id}").status_code == 401
    assert calls == [("mammoth_runtime_usage", user_id), ("mammoth_runtime_usage", outsider_id)]


def test_tenant_policy_enabled_keeps_membership_checks(monkeypatch):
    import api_server
    import mammoth_os.tenant_admission as admission
    from fastapi.testclient import TestClient

    owner_id, member_id, tenant_id = (str(uuid.uuid4()) for _ in range(3))
    calls = []

    def rpc(name, params):
        calls.append((name, params["p_user"]))
        if name == "mammoth_runtime_policy":
            return {"saved": True} if params["p_user"] == owner_id else {"error": "tenant_admin_required"}
        assert name == "mammoth_runtime_usage"
        return {"contract": "mammoth.tenant-usage.v1"}

    monkeypatch.setenv("MAMMOTH_USAGE_BACKEND", "supabase")
    monkeypatch.setattr(admission, "service_rpc", rpc)
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: {
        "id": token, "email": "", "is_admin": False,
    })
    monkeypatch.setattr(api_server, "_completion_ledger", lambda: None)
    body = {"tenant_id": tenant_id, "daily_token_limit": 10, "daily_usd_limit_micros": None}
    with TestClient(api_server.app) as client:
        assert client.put("/api/runtime/tenant-usage/policy",
                          headers={"Authorization": f"Bearer {owner_id}"}, json=body).status_code == 200
        assert client.put("/api/runtime/tenant-usage/policy",
                          headers={"Authorization": f"Bearer {member_id}"}, json=body).status_code == 403
    assert calls == [("mammoth_runtime_policy", owner_id), ("mammoth_runtime_usage", owner_id),
                     ("mammoth_runtime_policy", member_id)]


@pytest.mark.parametrize(("failure", "outcome"), [
    ("write", "unknown"), ("unconfirmed", "unknown"), ("refresh", "saved"), ("revoked", "saved"),
])
def test_tenant_policy_api_reports_partial_or_unknown_outcome(monkeypatch, failure, outcome):
    import api_server
    import mammoth_os.tenant_admission as admission
    from fastapi.testclient import TestClient

    user_id, tenant_id = str(uuid.uuid4()), str(uuid.uuid4())
    calls = []

    def rpc(name, params):
        calls.append(name)
        if name == "mammoth_runtime_policy":
            if failure == "write":
                raise StateUnavailable("private backend details")
            return {"saved": failure != "unconfirmed"}
        if failure == "revoked":
            return {"error": "membership_required"}
        raise StateUnavailable("private backend details")

    monkeypatch.setattr(admission, "service_rpc", rpc)
    monkeypatch.setenv("MAMMOTH_USAGE_BACKEND", "supabase")
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: {
        "id": user_id, "email": "", "is_admin": False,
    })
    monkeypatch.setattr(api_server, "_completion_ledger", lambda: None)
    with TestClient(api_server.app) as client:
        response = client.put("/api/runtime/tenant-usage/policy",
                              headers={"Authorization": "Bearer fixture"},
                              json={"tenant_id": tenant_id, "daily_token_limit": 10,
                                    "daily_usd_limit_micros": None})
    assert response.status_code == 503
    assert response.json()["policy_outcome"] == outcome
    assert "Reload before" in response.json()["error"]
    assert "private backend details" not in response.text
    assert calls == (["mammoth_runtime_policy", "mammoth_runtime_usage"]
                     if outcome == "saved" else ["mammoth_runtime_policy"])


def test_local_conflicts_append_merge_and_corruption(tmp_path):
    store = JsonStateStore(tmp_path)
    path = tmp_path / "notes.json"
    with state_session():
        store.write(path, [{"id": "a", "text": "old"}])
    with state_session():
        first = store.read(path, [])
        with state_session():
            second = store.read(path, [])
            second.append({"id": "b", "text": "second"})
            store.write(path, second)
        first.append({"id": "c", "text": "first"})
        store.write(path, first)
    with state_session():
        first = store.read(path, [])
        assert [item["id"] for item in first] == ["a", "b", "c"]
        with state_session():
            second = store.read(path, [])
            second[0]["text"] = "winner"
            store.write(path, second)
        first[0]["text"] = "stale"
        with pytest.raises(StateConflict):
            store.write(path, first)
    assert json.loads(path.read_text())[0]["text"] == "winner"
    path.write_text("{", encoding="utf-8")
    with state_session(), pytest.raises(StateUnavailable, match="corrupt"):
        store.read(path, [])
    assert path.read_text() == "{"


def test_strict_learner_updates_and_retention_do_not_merge_past_bounds(tmp_path):
    store = JsonStateStore(tmp_path)
    path = tmp_path / "learner.json"
    with state_session():
        store.write(path, {"a": 0, "b": 0})
    with state_session():
        first = store.read(path, {})
        with state_session():
            second = store.read(path, {})
            second["b"] = 1
            store.write(path, second, strict=True)
        first["a"] = 1
        with pytest.raises(StateConflict):
            store.write(path, first, strict=True)
    path = tmp_path / "bounded.json"
    with state_session():
        store.write(path, [{"id": "a"}, {"id": "b"}])
    with state_session():
        store.read(path, [])
        with state_session():
            store.read(path, [])
            store.write(path, [{"id": "b"}, {"id": "c"}])
        with pytest.raises(StateConflict, match="retention"):
            store.write(path, [{"id": "b"}, {"id": "d"}])
    assert len(json.loads(path.read_text())) == 2


def test_inherited_request_contexts_keep_independent_read_snapshots(tmp_path):
    store = JsonStateStore(tmp_path)
    path = tmp_path / "notes.json"
    with state_session():
        store.write(path, [{"id": "original"}])
        first_context, second_context = copy_context(), copy_context()
        first = first_context.run(store.read, path, [])
        second = second_context.run(store.read, path, [])
        second.append({"id": "second"})
        second_context.run(store.write, path, second)
        first.append({"id": "first"})
        first_context.run(store.write, path, first)
    assert [row["id"] for row in json.loads(path.read_text())] == ["original", "second", "first"]


def test_bounded_append_is_atomic_under_contention_and_never_weakens_edit_conflicts(tmp_path):
    store = JsonStateStore(tmp_path)
    path = tmp_path / "events.json"
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda index: store.append(path, {"id": str(index)}, keep=10), range(30)))
    rows = store.read(path, [])
    assert len(rows) == len({row["id"] for row in rows}) == 10
    store.append(path, rows[-1], keep=10)
    assert store.read(path, []) == rows
    with pytest.raises(StateConflict, match="different content"):
        store.append(path, {**rows[-1], "message": "changed"}, keep=10)
    assert store.read(path, []) == rows


def test_bounded_rpc_append_recomputes_retention_after_compare_and_swap_conflict(tmp_path, monkeypatch):
    monkeypatch.setenv("MAMMOTH_STATE_NAMESPACE", "fixture")
    state = {"revision": 1, "payload": [{"id": "old"}, {"id": "recent"}]}
    raced = False

    def rpc(name, params):
        nonlocal raced
        if name == "mammoth_state_read":
            return json.loads(json.dumps(state))
        if not raced:
            raced = True
            state.update(revision=2, payload=[{"id": "recent"}, {"id": "concurrent"}])
            return {"saved": False}
        assert params["p_revision"] == state["revision"]
        state.update(revision=3, payload=params["p_payload"])
        return {"saved": True, "revision": 3}

    store = JsonStateStore(tmp_path, rpc)
    store.append(tmp_path / "events.json", {"id": "new"}, keep=2)
    assert state["payload"] == [{"id": "concurrent"}, {"id": "new"}]


def test_activity_retention_uses_atomic_append_instead_of_stale_collection_edits(tmp_path, monkeypatch):
    import api_server

    path = tmp_path / "activity.json"
    monkeypatch.setattr(api_server, "MAMMOTH_DIR", tmp_path)
    monkeypatch.setattr(api_server, "AGENT_ACTIVITY_FILE", path)
    store = JsonStateStore(tmp_path)
    with state_session():
        store.write(path, [{"id": str(index)} for index in range(250)])
        stale_context = copy_context()
        stale = stale_context.run(store.read, path, [])
        with state_session():
            store.append(path, {"id": "concurrent"}, keep=250)
        event = api_server._append_activity("completed after another writer")
    rows = store.read(path, [])
    assert len(rows) == 250 and rows[-2]["id"] == "concurrent" and rows[-1] == event
    with pytest.raises(StateConflict):
        stale_context.run(store.write, path, stale[1:] + [{"id": "stale-edit"}])


def test_process_appends_preserve_every_record(tmp_path):
    code = """
import sys,time
from pathlib import Path
from mammoth_os.shared_state import JsonStateStore,state_session
root=Path(sys.argv[1])
with state_session():
 store=JsonStateStore(root)
 rows=store.read(root/'notes.json',[])
 print('read',flush=True)
 input()
 rows.append({'id':sys.argv[2]})
 store.write(root/'notes.json',rows)
"""
    children = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path), str(i)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                for i in range(6)]
    try:
        for child in children:
            assert child.stdout.readline().strip() == "read"
        for child in children:
            child.stdin.write("\n")
            child.stdin.flush()
        for child in children:
            _, stderr = child.communicate(timeout=30)
            assert child.returncode == 0, stderr
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=10)
    assert {row["id"] for row in json.loads((tmp_path / "notes.json").read_text())} == set(map(str, range(6)))


def test_legacy_approval_is_claimed_before_side_effects(tmp_path, monkeypatch):
    import api_server

    monkeypatch.setattr(api_server, "MAMMOTH_DIR", tmp_path)
    path = tmp_path / "approvals.json"
    path.write_text(json.dumps([{"id": "a", "status": "pending", "operation": "fixture"}]))
    calls = []

    def execute(record):
        assert json.loads(path.read_text())[0]["status"] == "executing"
        calls.append(record["id"])
        raise RuntimeError("Simulated worker loss after side effect")

    monkeypatch.setattr(api_server, "_execute_approval_record", execute)
    with state_session(), pytest.raises(RuntimeError, match="worker loss"):
        api_server._approve_record("a")
    with state_session(), pytest.raises(StateConflict, match="claimed"):
        api_server._approve_record("a")
    with state_session(), pytest.raises(StateConflict, match="discarded"):
        api_server._delete_approval_record("a")
    assert calls == ["a"]


def test_tenant_audit_disabled_and_unavailable_reads_are_explicit(monkeypatch):
    from fastapi.testclient import TestClient

    import api_server
    import mammoth_os.tenant_admission as admission

    user_id, tenant_id = str(uuid.uuid4()), str(uuid.uuid4())
    calls = []
    snapshot = {"contract": "mammoth.tenant-audit.v1", "tenant_id": tenant_id,
                "coverage": "recorded_tenant_events_only_not_all_platform_actions", "events": []}

    def rpc(name, params):
        calls.append((name, params))
        return snapshot

    monkeypatch.setattr(admission, "service_rpc", rpc)
    monkeypatch.setattr(api_server, "_completion_ledger", lambda: None)
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: {
        "id": user_id, "email": "", "is_admin": False,
    })
    monkeypatch.delenv("MAMMOTH_TENANT_AUDIT_ENABLED", raising=False)
    headers = {"Authorization": "Bearer synthetic"}
    url = f"/api/runtime/tenant-audit?tenant_id={tenant_id}"
    with TestClient(api_server.app) as client:
        response = client.get(url, headers=headers)
        assert response.status_code == 503 and response.headers["cache-control"] == "no-store"
        assert calls == []
        monkeypatch.setenv("MAMMOTH_TENANT_AUDIT_ENABLED", "1")
        for invalid in (url + "&limit=0", url + "&limit=101", "/api/runtime/tenant-audit?tenant_id=invalid"):
            assert client.get(invalid, headers=headers).status_code == 400
        assert calls == []
        assert client.get(url + "&user_id=ignored", headers=headers).json() == snapshot
        assert calls == [("mammoth_tenant_audit", {"p_user": user_id, "p_tenant": tenant_id, "p_limit": 50})]
        snapshot["tenant_id"] = str(uuid.uuid4())
        response = client.get(url, headers=headers)
        assert response.status_code == 503 and snapshot["tenant_id"] not in response.text

        def unavailable(*args):
            calls.append("unavailable")
            raise StateUnavailable("synthetic private provider detail")

        monkeypatch.setattr(admission, "service_rpc", unavailable)
        response = client.get(url, headers=headers)
        assert response.status_code == 503 and response.headers["cache-control"] == "no-store"
        assert "synthetic private provider detail" not in response.text
        assert calls.count("unavailable") == 1
        monkeypatch.setattr(api_server, "_AUTH_REQUIRED", False)
        assert client.get(url).status_code == 503
        assert calls.count("unavailable") == 1


def test_tenant_audit_rejects_malformed_service_responses():
    from mammoth_os.tenant_admission import tenant_audit

    owner, tenant_id = str(uuid.uuid4()), str(uuid.uuid4())
    event = {"id": str(uuid.uuid4()), "actor_user_id": owner, "resource_id": None,
             "action": "fixture", "resource_type": "fixture", "metadata": None,
             "created_at": "2026-12-14T12:00:00+00:00"}
    snapshot = {"contract": "mammoth.tenant-audit.v1", "tenant_id": tenant_id,
                "coverage": "recorded_tenant_events_only_not_all_platform_actions", "events": [event]}
    calls = []

    def rpc(name, params):
        calls.append(name)
        return snapshot

    assert tenant_audit(owner, tenant_id, rpc=rpc) == snapshot
    assert calls == ["mammoth_tenant_audit"]
    for limit in (True, 0, 101):
        with pytest.raises(ValueError):
            tenant_audit(owner, tenant_id, limit, rpc=rpc)
    assert len(calls) == 1
    malformed = [None, {**snapshot, "tenant_id": str(uuid.uuid4())},
                 {**snapshot, "events": [{}]}, {**snapshot, "events": [event, event]}]
    malformed.extend({**snapshot, "events": [{**event, **change}]} for change in (
        {"created_at": "not-a-timestamp"}, {"created_at": "2026-12-14"},
        {"id": "invalid"}, {"metadata": {"amount": float("inf")}},
    ))
    for response in malformed:
        with pytest.raises(StateUnavailable, match="invalid response"):
            tenant_audit(owner, tenant_id, 1, rpc=lambda *args, response=response: response)


@pytest.fixture(scope="module")
def postgres():
    container = os.environ.get("MAMMOTH_TEST_POSTGRES_CONTAINER")
    if not container:
        if os.environ.get("MAMMOTH_REQUIRE_POSTGRES_TESTS") == "1":
            pytest.fail("A dedicated PostgreSQL test container is required.")
        pytest.skip("Set MAMMOTH_TEST_POSTGRES_CONTAINER to run real PostgreSQL integration tests.")
    database = "mammoth_admission_" + uuid.uuid4().hex

    def sql(statement, *, db=database, check=True):
        result = subprocess.run(
            ["docker", "exec", container, "psql", "-U", "postgres", "-d", db,
             "-X", "-q", "-A", "-t", "--set=ON_ERROR_STOP=1", "-c", statement],
            text=True, capture_output=True, timeout=30,
        )
        if check:
            assert result.returncode == 0, result.stderr
        return result.stdout.strip() if check else result

    sql(f"CREATE DATABASE {database}", db="postgres")
    try:
        sql("""
DO $$ BEGIN
 IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon; END IF;
 IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated; END IF;
 IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role BYPASSRLS; END IF;
END $$;
CREATE SCHEMA auth;
CREATE TABLE auth.users(id uuid PRIMARY KEY,email text,raw_user_meta_data jsonb DEFAULT '{}');
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql AS $$ SELECT NULL::uuid $$;
""")
        for migration in ("supabase_tenant_auth.sql", "supabase_runtime_state.sql", "supabase_tenant_admission.sql",
                          "supabase_agent_runs.sql", "supabase_private_admission.sql", "supabase_learning_controls.sql",
                          "supabase_documents.sql", "supabase_generated_artifacts.sql", "supabase_chat_threads.sql"):
            sql((ROOT / ".mammoth" / migration).read_text(encoding="utf-8"))
        # Reapplication is safe and does not erase existing operational records.
        sql((ROOT / ".mammoth" / "supabase_runtime_state.sql").read_text())
        sql((ROOT / ".mammoth" / "supabase_tenant_admission.sql").read_text())
        sql((ROOT / ".mammoth" / "supabase_agent_runs.sql").read_text())
        sql((ROOT / ".mammoth" / "supabase_generated_artifacts.sql").read_text())
        sql((ROOT / ".mammoth" / "supabase_chat_threads.sql").read_text())
        sql.database = database
        sql.container = container
        yield sql
    finally:
        sql(f"DROP DATABASE {database} WITH (FORCE)", db="postgres")


def rpc_for(sql):
    def literal(value):
        if value is None:
            return "NULL"
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, int):
            return str(value)
        if isinstance(value, (dict, list)):
            return "'" + json.dumps(value).replace("'", "''") + "'::jsonb"
        return "'" + value.replace("'", "''") + "'"

    def rpc(name, params):
        assert name.startswith("mammoth_") and name.replace("_", "").isalnum()
        arguments = ",".join(f"{key}=>{literal(value)}" for key, value in params.items())
        return json.loads(sql(f"SET ROLE service_role; SELECT public.{name}({arguments});"))
    return rpc


@pytest.fixture
def tenant(postgres):
    owner, member, outsider, tenant_id = [str(uuid.uuid4()) for _ in range(4)]
    postgres(f"""
INSERT INTO auth.users(id) VALUES('{owner}'),('{member}'),('{outsider}');
INSERT INTO public.tenants(id,slug,name,owner_user_id) VALUES('{tenant_id}','{tenant_id}','Fixture','{owner}');
INSERT INTO public.workspace_memberships(tenant_id,user_id,role) VALUES
 ('{tenant_id}','{owner}','owner'),('{tenant_id}','{member}','member');
INSERT INTO public.mammoth_runtime_prices VALUES
 ('fixture','fixture-v1','test-only-v1',1000000,2000000,'synthetic deterministic fixture',now()+interval '1 day')
 ON CONFLICT(provider,model) DO UPDATE SET expires_at=excluded.expires_at;
""")
    rpc = rpc_for(postgres)
    return (TenantLedger(owner, tenant_id, rpc=rpc), TenantLedger(member, tenant_id, rpc=rpc),
            TenantLedger(outsider, tenant_id, rpc=rpc), postgres)


def test_tenant_audit_api_requires_active_tenant_admin_and_limits_results(tenant, monkeypatch):
    from fastapi.testclient import TestClient

    import api_server
    import mammoth_os.tenant_admission as admission

    owner, member, outsider, sql = tenant
    rpc = rpc_for(sql)
    assert admission.tenant_audit(owner.user_id, owner.tenant_id, rpc=rpc)["events"] == []
    owner.set_limits(100, 100)
    owner.set_limits(200, 200)
    assert len(admission.tenant_audit(owner.user_id, owner.tenant_id, 100, rpc=rpc)["events"]) == 2
    other_tenant = str(uuid.uuid4())
    sql(f"""
INSERT INTO public.tenants(id,slug,name,owner_user_id)
VALUES('{other_tenant}','{other_tenant}','Other','{outsider.user_id}');
INSERT INTO public.audit_events(tenant_id,action,resource_type,metadata)
VALUES('{other_tenant}','foreign_secret','fixture','{{"private":"other tenant"}}');
""")
    sql((ROOT / ".mammoth" / "supabase_tenant_admission.sql").read_text(encoding="utf-8"))
    for role in ("anon", "authenticated"):
        result = sql(f"SET ROLE {role}; SELECT public.mammoth_tenant_audit("
                     f"'{owner.user_id}','{owner.tenant_id}',10)", check=False)
        assert result.returncode != 0 and "permission denied" in result.stderr
    for limit in ("NULL", "0", "101"):
        result = sql(f"SET ROLE service_role; SELECT public.mammoth_tenant_audit("
                     f"'{owner.user_id}','{owner.tenant_id}',{limit})", check=False)
        assert result.returncode != 0 and "Invalid audit limit" in result.stderr
    monkeypatch.setattr(admission, "service_rpc", rpc)
    monkeypatch.setattr(api_server, "_completion_ledger", lambda: None)
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: {
        "id": token, "email": "", "is_admin": token == outsider.user_id,
    } if token in {owner.user_id, member.user_id, outsider.user_id} else None)
    monkeypatch.setenv("MAMMOTH_TENANT_AUDIT_ENABLED", "1")
    url = f"/api/runtime/tenant-audit?tenant_id={owner.tenant_id}"
    owner_headers = {"Authorization": f"Bearer {owner.user_id}", "X-Mammoth-Tenant-ID": other_tenant}
    member_headers = {"Authorization": f"Bearer {member.user_id}"}
    outsider_headers = {"Authorization": f"Bearer {outsider.user_id}"}
    with TestClient(api_server.app) as client:
        assert client.get(url).status_code == 401
        assert client.get(url, headers=member_headers).status_code == 403
        assert client.get(url, headers=outsider_headers).status_code == 403
        response = client.get(url + "&limit=1", headers=owner_headers)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        payload = response.json()
        assert payload["contract"] == "mammoth.tenant-audit.v1"
        assert payload["tenant_id"] == owner.tenant_id
        assert payload["coverage"] == "recorded_tenant_events_only_not_all_platform_actions"
        assert len(payload["events"]) == 1
        assert payload["events"][0]["action"] == "runtime_admission_policy_changed"
        assert payload["events"][0]["metadata"]["daily_tokens"] == 200
        assert "foreign_secret" not in response.text and "other tenant" not in response.text
        sql(f"UPDATE public.workspace_memberships SET role='admin' "
            f"WHERE tenant_id='{owner.tenant_id}' AND user_id='{member.user_id}'")
        assert client.get(url, headers=member_headers).status_code == 200
        sql(f"UPDATE public.workspace_memberships SET status='revoked' WHERE tenant_id='{owner.tenant_id}'")
        assert client.get(url, headers=member_headers).status_code == 403
        assert client.get(url, headers=owner_headers).status_code == 403
    event_ids = ["00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"]
    for identity in event_ids:
        sql(f"INSERT INTO public.audit_events(id,tenant_id,action,resource_type,created_at) VALUES("
            f"'{identity}','{owner.tenant_id}','tie','fixture','2999-01-01T00:00:00Z')")
    sql(f"UPDATE public.workspace_memberships SET status='active' "
        f"WHERE tenant_id='{owner.tenant_id}' AND user_id='{owner.user_id}'")
    assert [row["id"] for row in admission.tenant_audit(owner.user_id, owner.tenant_id, 2, rpc=rpc)["events"]] == event_ids[::-1]


@pytest.mark.parametrize("change", ["revoked", "viewer"])
def test_tenant_audit_waits_for_membership_revocation(tenant, change):
    owner, _, _, postgres = tenant
    update = "status='revoked'" if change == "revoked" else "role='viewer'"
    application = "mammoth_test_" + uuid.uuid4().hex
    process = subprocess.Popen(
        ["docker", "exec", "-i", postgres.container, "psql", "-U", "postgres", "-d", postgres.database,
         "-X", "-q", "--set=ON_ERROR_STOP=1"],
        text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        process.stdin.write(
            f"SET application_name='{application}'; BEGIN; "
            f"UPDATE public.workspace_memberships SET {update} "
            f"WHERE tenant_id='{owner.tenant_id}' AND user_id='{owner.user_id}';\n"
        )
        process.stdin.flush()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if postgres(f"SELECT count(*) FROM pg_stat_activity WHERE application_name='{application}' "
                        "AND state='idle in transaction'") == "1":
                break
            if process.poll() is not None:
                raise AssertionError("Membership update exited before acquiring its lock")
            time.sleep(0.05)
        else:
            raise AssertionError("Membership update did not acquire its lock")
        query = f"SELECT public.mammoth_tenant_audit('{owner.user_id}','{owner.tenant_id}',50)"
        blocked = postgres(f"SET ROLE service_role; SET lock_timeout='200ms'; {query}", check=False)
        assert blocked.returncode != 0 and "lock timeout" in blocked.stderr
    finally:
        _, error = process.communicate(input="COMMIT;\n\\q\n", timeout=15)
        assert process.returncode == 0, error
    assert json.loads(postgres(f"SET ROLE service_role; {query}")) == {"error": "tenant_admin_required"}


def test_postgres_shared_state_cas_and_roles(postgres, tmp_path, monkeypatch):
    monkeypatch.setenv("MAMMOTH_STATE_NAMESPACE", "fixture")
    rpc = rpc_for(postgres)
    store = JsonStateStore(tmp_path, rpc)
    path = tmp_path / (uuid.uuid4().hex + ".json")
    with state_session():
        rows = store.read(path, [])
        with state_session():
            other = store.read(path, [])
            other.append({"id": "second"})
            store.write(path, other)
        rows.append({"id": "first"})
        store.write(path, rows)
    assert store.read(path, []) == [{"id": "second"}, {"id": "first"}]
    key = "fixture/" + uuid.uuid4().hex
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda index: rpc("mammoth_state_cas", {
            "p_key": key, "p_revision": 0, "p_payload": {"id": str(index)},
        }), range(12)))
    assert sum(result["saved"] is True for result in results) == 1
    assert rpc("mammoth_state_read", {"p_key": key})["revision"] == 1
    for role in ("anon", "authenticated"):
        for statement in (
            "SELECT public.mammoth_state_read('fixture/private.json')",
            "SELECT * FROM public.mammoth_runtime_state",
            "SELECT * FROM public.mammoth_tenant_runtime_attempts",
            "SELECT public.mammoth_runtime_memberships(NULL)",
        ):
            result = postgres(f"SET ROLE {role}; {statement}", check=False)
            assert result.returncode != 0 and "permission denied" in result.stderr


def test_postgres_tenant_access_and_policy_validation(tenant):
    owner, member, outsider, sql = tenant
    assert owner.snapshot()["attempts"] == 0
    with pytest.raises(RuntimeLimitReached, match="admin_required"):
        member.set_limits(100, 100)
    with pytest.raises(RuntimeLimitReached, match="access_denied"):
        outsider.snapshot()
    with pytest.raises(RuntimeLimitReached, match="access_denied"):
        outsider.reserve("fixture", "fixture-v1", 10, input_tokens=5, output_tokens=5)
    for value in (True, -1, 1.5, "12", 1_000_000_000_001):
        with pytest.raises(ValueError):
            owner.set_limits(None, value)
    owner.set_limits(0, 0)
    with pytest.raises(RuntimeLimitReached, match="token_limit"):
        member.reserve("fixture", "fixture-v1", 10, input_tokens=5, output_tokens=5)
    sql(f"UPDATE public.workspace_memberships SET role='viewer' WHERE tenant_id='{owner.tenant_id}' AND user_id='{member.user_id}'")
    assert member.snapshot()["attempts"] == 0
    with pytest.raises(RuntimeLimitReached, match="access_denied"):
        member.reserve("fixture", "fixture-v1", 10, input_tokens=5, output_tokens=5)
    sql(f"UPDATE public.workspace_memberships SET status='revoked' WHERE tenant_id='{owner.tenant_id}' AND user_id='{member.user_id}'")
    with pytest.raises(RuntimeLimitReached, match="access_denied"):
        member.snapshot()


def test_postgres_concurrent_tenant_dollar_reservations(tenant):
    owner, member, _, _ = tenant
    owner.set_limits(None, 45)  # Each synthetic 5-in/5-out allowance costs 15 microUSD.

    def reserve(_):
        try:
            return member.reserve("fixture", "fixture-v1", 10, input_tokens=5, output_tokens=5)
        except RuntimeLimitReached as exc:
            assert "dollar_limit" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        attempts = [item for item in pool.map(reserve, range(12)) if item]
    assert len(attempts) == 3
    snapshot = owner.snapshot()
    assert snapshot["attempts"] == 3 and snapshot["estimated_usd_micros"] == 45
    assert snapshot["unknown_attempts"] == 3 and snapshot["invoice_verified"] is False
    member.finish(attempts[0], usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2})
    member.finish(attempts[0], usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2})
    assert owner.snapshot()["estimated_usd_micros"] == 33
    with pytest.raises(StateUnavailable, match="settlement"):
        member.finish(attempts[0], usage={"total_tokens": 1})
    member.finish(attempts[1], failed=True)
    assert owner.snapshot()["estimated_usd_micros"] == 33
    identity = member.reserve("fixture", "fixture-v1", 6, input_tokens=2, output_tokens=4)
    member.finish(identity, usage={"total_tokens": 20})
    assert owner.snapshot()["estimated_usd_micros"] == 73
    with pytest.raises(RuntimeLimitReached, match="dollar_limit"):
        owner.reserve("fixture", "fixture-v1", 2, input_tokens=1, output_tokens=1)


def test_postgres_missing_expired_prices_and_unknown_accounting(tenant):
    owner, member, _, sql = tenant
    owner.set_limits(None, 100)
    with pytest.raises(RuntimeLimitReached, match="price_or_prior_cost_unknown"):
        member.reserve("unpriced", "model", 10, input_tokens=5, output_tokens=5)
    owner.set_limits(None, None)
    identity = member.reserve("unpriced", "model", 10, input_tokens=5, output_tokens=5)
    member.finish(identity, usage={"total_tokens": 4})
    assert owner.snapshot()["unknown_price_attempts"] == 1
    owner.set_limits(None, 100)
    with pytest.raises(RuntimeLimitReached, match="prior_cost_unknown"):
        member.reserve("fixture", "fixture-v1", 10, input_tokens=5, output_tokens=5)
    sql("UPDATE public.mammoth_runtime_prices SET expires_at=now()-interval '1 second'")
    # Separate tenant isolates the expired-price case from an existing unknown cost.
    sql(f"DELETE FROM public.mammoth_tenant_runtime_attempts WHERE tenant_id='{owner.tenant_id}'")
    with pytest.raises(RuntimeLimitReached, match="price_or_prior_cost_unknown"):
        member.reserve("fixture", "fixture-v1", 10, input_tokens=5, output_tokens=5)


def test_postgres_completion_wiring_and_additive_private_cap(tenant, tmp_path):
    owner, member, _, _ = tenant
    owner.set_limits(10000, 10000)
    private = RuntimeLedger(tmp_path / "private.sqlite3")
    ledger = CombinedLedger(private, member)

    class Client:
        model = "fixture-v1"
        calls = 0

        async def generate_completion(self, prompt, **kwargs):
            self.calls += 1
            return Completion("ok", usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2})

    # The leaf provider label is derived honestly from its adapter name.
    client = Client()
    owner.set_limits(0, None)
    with ledger_context(ledger), pytest.raises(RuntimeLimitReached):
        asyncio.run(complete(client, "hello", max_tokens=8))
    assert client.calls == 0 and private.snapshot()["attempts"] == 0
    owner.set_limits(10000, None)
    with ledger_context(ledger):
        assert asyncio.run(complete(client, "hello", max_tokens=8)).text == "ok"
    assert owner.snapshot()["reported_tokens"] == 2 and private.snapshot()["reported_tokens"] == 2
    private.set_limit(0)
    with ledger_context(ledger), pytest.raises(RuntimeLimitReached):
        asyncio.run(complete(client, "hello", max_tokens=8))
    assert client.calls == 1 and owner.snapshot()["attempts"] == 1


def test_loaded_tenant_routes_use_membership_not_global_admin(tenant, monkeypatch, tmp_path):
    import api_server
    import mammoth_os.tenant_admission as admission
    from fastapi.testclient import TestClient

    owner, member, outsider, sql = tenant
    monkeypatch.setattr(admission, "service_rpc", rpc_for(sql))
    monkeypatch.setenv("MAMMOTH_USAGE_BACKEND", "supabase")
    monkeypatch.setattr(api_server, "MAMMOTH_DIR", tmp_path)
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: {
        "id": token, "email": "", "is_admin": token == outsider.user_id,
    })
    with TestClient(api_server.app) as client:
        owner_headers = {"Authorization": f"Bearer {owner.user_id}"}
        member_headers = {"Authorization": f"Bearer {member.user_id}"}
        outsider_headers = {"Authorization": f"Bearer {outsider.user_id}"}
        assert client.get("/api/runtime/tenants").status_code == 401
        assert client.get("/api/runtime/tenants", headers=owner_headers).json()["tenants"][0]["tenant_id"] == owner.tenant_id
        body = {"tenant_id": owner.tenant_id, "daily_token_limit": 0, "daily_usd_limit_micros": 1}
        assert client.put("/api/runtime/tenant-usage/policy", headers=owner_headers, json=body).status_code == 200
        assert client.put("/api/runtime/tenant-usage/policy", headers=member_headers, json=body).status_code == 403
        assert client.put("/api/runtime/tenant-usage/policy", headers=outsider_headers, json=body).status_code == 403
        assert client.get(f"/api/runtime/tenant-usage?tenant_id={owner.tenant_id}", headers=outsider_headers).status_code == 403
        invalid = {**owner_headers, "X-Mammoth-Tenant-ID": "../foreign"}
        assert client.get("/api/runtime/tenants", headers=invalid).status_code == 400
        assert client.put("/api/runtime/tenant-usage/policy", headers=owner_headers, json={**body, "daily_token_limit": True}).status_code == 400
    assert sql(f"SELECT count(*) FROM public.audit_events WHERE tenant_id='{owner.tenant_id}' AND action='runtime_admission_policy_changed'") == "1"


def test_storage_errors_and_declared_replicas_are_explicit(tmp_path, monkeypatch):
    import api_server
    from fastapi.testclient import TestClient

    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", False)
    monkeypatch.setattr(api_server, "MAMMOTH_DIR", tmp_path)
    monkeypatch.setattr(api_server, "NOTES_FILE", tmp_path / "notes.json")
    (tmp_path / "notes.json").write_text("{")
    with TestClient(api_server.app) as client:
        response = client.get("/api/notes")
        assert response.status_code == 503 and response.json()["code"] == "storage_unavailable"
        assert (tmp_path / "notes.json").read_text() == "{"
        monkeypatch.setenv("MAMMOTH_REPLICA_COUNT", "2")
        response = client.get("/api/runtime/usage")
        assert response.status_code == 503 and response.json()["code"] == "storage_unavailable"


def test_hosted_preflight_cannot_certify_a_missing_service(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import scripts.quality.check_hosted_owner_container as probe

    calls = []

    def command(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(stdout="0\n")

    monkeypatch.setattr(probe.subprocess, "run", command)
    receipt = probe.inspect_host(tmp_path, "configured", "fixture-revision")
    assert receipt["status"] == "not_verified"
    assert receipt["reason"] == "live_service_not_found"
    assert receipt["deployment_modified"] is False and receipt["images_pulled"] is False
    assert calls == [["systemctl", "show", "mammothos", "--property=MainPID", "--value"]]


def test_explicit_migration_never_overwrites_a_destination(tmp_path, monkeypatch):
    import scripts.migrate_shared_state as migration

    path = tmp_path / "notes.json"
    path.write_text('[{"id":"fixture"}]')
    monkeypatch.setattr(migration, "service_rpc", lambda *args: {"saved": False})
    monkeypatch.setattr(sys, "argv", ["migrate", "import", "--key", "fixture/notes.json",
                                    "--file", str(path), "--confirm-quiesced"])
    with pytest.raises(RuntimeError, match="already exists"):
        migration.main()
    assert json.loads(path.read_text()) == [{"id": "fixture"}]
