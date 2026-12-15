import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Barrier, Event

import pytest
from test_postgres_learner_bundle import (
    bundle_store as bundle_store_fixture,
)
from test_postgres_learner_bundle import (
    postgres as postgres_fixture,
)
from test_postgres_learner_bundle import (
    stores as run_stores_fixture,
)

from mammoth_os import learner_model
from mammoth_os.learning_controls import LearningLimitReached
from mammoth_os.learning_workspace import workspace_snapshot
from mammoth_os.postgres import database
from mammoth_os.postgres_learner_bundle import PostgresLearnerBundle
from mammoth_os.postgres_learner_transactions import PostgresLearnerTransactions
from mammoth_os.postgres_learning_controls import PostgresLearningControls
from mammoth_os.shared_state import StateConflict, StateUnavailable

bundle_store = bundle_store_fixture
postgres = postgres_fixture
stores = run_stores_fixture
FENCE_SCHEMA = Path(__file__).resolve().parents[1] / ".mammoth" / "supabase_learner_operation_fences.sql"


@pytest.fixture
def transactions(bundle_store, postgres):
    postgres(FENCE_SCHEMA.read_text(encoding="utf-8"))
    bundle = {
        "state": {"active_account_id": "default", "workspace_epoch": "fixture",
                  "lesson_id": "one", "current_exercise": {"starter_response": "Start"},
                  "account_sessions": {"other": {"topic": "Preserve"}},
                  "learner_erasure": {"other": {"epoch": "a" * 32, "status": "pending"}}},
        "drafts": {},
        "models": {"default": {"user_id": "workspace:default", "mastery": {"evidence": 0.7}}},
    }
    bundle_store.write(bundle, revision=0)
    return PostgresLearnerTransactions(bundle_store.dsn, bundle_store.namespace, bundle_store.user_id), bundle_store, bundle


def write_draft(store, workspace, revision, **changes):
    return store.save_draft(
        revision=revision, account="default", exercise_key=workspace["exercise_key"],
        draft_revision=workspace["revision"], values={**workspace["values"], **changes},
        saved_at="2026-12-14T20:00:00+00:00")


def test_draft_reads_saves_and_clears_are_revision_bound_and_scoped(transactions):
    store, raw, original = transactions
    workspace, revision = store.read_workspace(account="default")
    assert (workspace, revision) == (workspace_snapshot(original["state"]), 1)
    for other in (
        PostgresLearnerTransactions(store.dsn, store.namespace, "different-owner"),
        PostgresLearnerTransactions(store.dsn, store.namespace + "-other", store.user_id),
    ):
        with pytest.raises(StateConflict):
            other.read_workspace(account="default")
        with pytest.raises(StateConflict):
            write_draft(other, workspace, revision)
    with pytest.raises(StateConflict):
        store.read_workspace(account="other")
    saved, revision = write_draft(store, workspace, revision, lesson_response="Private draft")
    with pytest.raises(StateConflict):
        write_draft(store, workspace, 1)
    with pytest.raises(StateConflict):
        store.read_workspace(account="default", revision=1)
    kwargs = {"revision": revision, "account": "default", "exercise_key": saved["exercise_key"],
              "draft_revision": saved["revision"], "saved_at": "cleared"}
    for change in ({"draft_revision": 0}, {"exercise_key": "stale"}, {"account": "other"}):
        with pytest.raises(StateConflict):
            store.clear_draft(**{**kwargs, **change})
    assert raw.read()[1] == 2
    cleared, revision = store.clear_draft(**kwargs)
    assert revision == 3 and cleared["revision"] == 2
    assert cleared["values"] == workspace["values"] and cleared["saved_at"] == "cleared"
    with pytest.raises(StateConflict):
        store.clear_draft(**kwargs)
    stored, _ = raw.read()
    assert stored["state"] == original["state"] and stored["models"] == original["models"]


def test_account_roundtrip_retains_draft_but_rejects_old_exercise_token(transactions):
    store, raw, _ = transactions
    workspace, revision = store.read_workspace(account="default")
    old, revision = write_draft(store, workspace, revision, lesson_response="Retain")
    bundle, _ = raw.read()
    bundle["state"].update(active_account_id="other", learning_account_epoch="away")
    revision = raw.write(bundle, revision=revision)
    with pytest.raises(StateConflict):
        store.read_workspace(account="default")
    bundle["state"].update(active_account_id="default", learning_account_epoch="back")
    revision = raw.write(bundle, revision=revision)
    restored, _ = store.read_workspace(account="default")
    assert restored["values"]["lesson_response"] == "Retain"
    assert restored["exercise_key"] != old["exercise_key"]
    with pytest.raises(StateConflict):
        write_draft(store, old, revision, lesson_response="Late old tab")
    current, _ = write_draft(store, restored, revision, lesson_response="Resumed")
    assert current["values"]["lesson_response"] == "Resumed"


def test_draft_save_preserves_extensions_and_other_accounts(transactions):
    store, raw, original = transactions
    workspace, revision = store.read_workspace(account="default")
    saved, revision = write_draft(store, workspace, revision, lesson_response="First")
    bundle, _ = raw.read()
    bundle["drafts"]["default"]["extension"] = {"retain": True}
    bundle["drafts"]["other"] = deepcopy(bundle["drafts"]["default"])
    revision = raw.write(bundle, revision=revision)
    saved, revision = write_draft(store, saved, revision, lesson_response="Updated")
    after, _ = raw.read()
    assert after["drafts"]["default"]["extension"] == {"retain": True}
    assert after["drafts"]["other"] == bundle["drafts"]["other"]
    store.clear_draft(revision=revision, account="default", exercise_key=saved["exercise_key"],
                      draft_revision=saved["revision"], saved_at="cleared")
    after, _ = raw.read()
    assert after["drafts"]["other"] == bundle["drafts"]["other"]
    assert after["state"] == original["state"] and after["models"] == original["models"]


@pytest.mark.parametrize("kind", ["draft", "null_draft", "exercise", "sessions"])
def test_corrupt_storage_is_not_reset_or_overwritten(transactions, kind):
    store, raw, original = transactions
    workspace, _ = store.read_workspace(account="default")
    broken = deepcopy(original)
    if kind == "draft":
        broken["drafts"]["default"] = {"values": "invalid"}
    elif kind == "null_draft":
        broken["drafts"]["default"] = None
    elif kind == "exercise":
        broken["state"]["current_exercise"] = "invalid"
    else:
        broken["state"]["account_sessions"] = []
    raw.write(broken, revision=1)
    with pytest.raises(StateUnavailable):
        store.read_workspace(account="default")
    with pytest.raises(StateUnavailable):
        write_draft(store, workspace, 2)
    with pytest.raises(StateUnavailable):
        store.clear_draft(revision=2, account="default", exercise_key=workspace["exercise_key"],
                          draft_revision=0, saved_at="now")
    assert raw.read() == (broken, 2)


def test_workspace_uses_active_session_fallback_without_returning_private_context(transactions):
    store, raw, original = transactions
    bundle = deepcopy(original)
    for field in ("current_exercise", "lesson_id", "workspace_epoch"):
        bundle["state"]["account_sessions"].setdefault("default", {})[field] = bundle["state"].pop(field)
    bundle["state"]["account_sessions"]["default"]["learner_context"] = {"private": "do not return"}
    bundle["state"]["account_sessions"]["default"]["learning_account_epoch"] = "not-a-root-fence"
    raw.write(bundle, revision=1)
    snapshot, _ = store.read_workspace(account="default")
    assert snapshot == workspace_snapshot(original["state"])
    assert "private" not in str(snapshot)


def test_invalid_input_and_failed_database_write_preserve_original(transactions):
    store, raw, original = transactions
    workspace, _ = store.read_workspace(account="default")
    with pytest.raises(ValueError):
        write_draft(store, workspace, 1, lesson_response="x" * 100_001)
    for revision in (True, 0, -1):
        with pytest.raises(ValueError):
            write_draft(store, workspace, revision)
    for draft_revision in (True, -1):
        with pytest.raises(ValueError):
            store.clear_draft(revision=1, account="default", exercise_key=workspace["exercise_key"],
                              draft_revision=draft_revision, saved_at="now")
    with pytest.raises(StateUnavailable):
        store.save_draft(revision=1, account="default", exercise_key=workspace["exercise_key"],
                         draft_revision=0, values=workspace["values"], saved_at="invalid\x00timestamp")
    assert raw.read() == (original, 1)


def test_concurrent_save_and_clear_have_one_winner_without_mutating_learning(transactions):
    store, raw, original = transactions
    workspace, revision = store.read_workspace(account="default")

    def update(kind):
        try:
            if kind == "save":
                result = write_draft(store, workspace, revision, lesson_response="New")
            else:
                result = store.clear_draft(revision=revision, account="default",
                                          exercise_key=workspace["exercise_key"], draft_revision=0, saved_at="clear")
            return result
        except StateConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(update, ("save", "clear")))
    assert results.count(None) == 1
    winner = next(result for result in results if result is not None)
    assert store.read_workspace(account="default") == winner
    after, revision = raw.read()
    assert revision == 2 and after["state"] == original["state"] and after["models"] == original["models"]


@pytest.fixture
def account_transactions(transactions):
    store, raw, original = transactions
    bundle = deepcopy(original)
    state = bundle["state"]
    state["accounts"] = {
        name: {"profile": {"display_name": name, "email": "", "organization": ""},
               "tier": "explorer", "developer_access": False, "extension": {"retain": name}}
        for name in ("default", "other")
    }
    state["account_sessions"]["default"] = {"extension": {"retain": True}}
    state["account_sessions"]["other"].update(
        lesson_id="two", workspace_epoch="other-workspace",
        current_exercise={"starter_response": "Other starter"},
        lesson_telemetry={"two": {"visits": 1}}, curriculum_library=["other-course"],
        learner_context={"private": "do not restore"}, learning_account_epoch="not-a-root-epoch")
    state.update(lesson_telemetry={"one": {"visits": 2}}, curriculum_library=["default-course"],
                 learning_account_epoch="original-account-epoch", extension={"retain": True})
    for field in ("learner_model", "learner_context", "learner_profile", "learner_storage"):
        state[field] = {"private": "departing account"}
    bundle["models"]["other"] = {"mastery": {"retain": 0.9}}
    raw.write(bundle, revision=1)
    return store, raw, bundle


def queue_learner_approval(store, kind="atlas_onboard_update", **changes):
    operation = kind
    guard, revision = store.read_approval_guard(account="default")
    target = {"atlas_onboard_update": "atlas/onboarding", "atlas_learner_reset": "atlas/learner",
              "atlas_session_reset": "atlas/session"}[operation]
    record = {
        "id": uuid.uuid4().hex, "task_id": "approval-fixture", "agent_id": "tutor_agent",
        "operation": operation, "target": target,
        "payload": {"onboarding": {"experience_level": "advanced", "goals": ["Build safely"]}}
        if operation == "atlas_onboard_update" else {},
        "preview": {"target": target}, "requested_by": store.user_id, "trace_id": "",
        "created_at": "2026-12-14T20:00:00+00:00", "learner_write_guard": guard,
    }
    return store.create_learner_approval(
        revision=revision, account="default", approval_guard=guard, record={**record, **changes})


@pytest.mark.parametrize("operation", ["atlas_onboard_update", "atlas_learner_reset", "atlas_session_reset"])
def test_learner_approval_effect_receipt_audit_and_replay_are_atomic(account_transactions, operation):
    store, raw, original = account_transactions
    running = store.begin_operation(revision=2, account="default", route="/fixture")
    workspace, revision = store.read_workspace(account="default")
    write_draft(store, workspace, revision, lesson_response="Unsubmitted private answer")
    before, _ = raw.read()
    requested = queue_learner_approval(store, operation)
    queued, revision = raw.read()
    assert queued["models"] == before["models"] and queued["drafts"] == before["drafts"]
    assert store.read_learner_approvals() == [requested]
    result = store.approve_learner_approval(record_id=requested["id"], actor=store.user_id)
    saved, saved_revision = raw.read()
    assert saved_revision == revision + 1
    assert result["approval"]["status"] == "approved" and result["result"]["status"] == "ok"
    assert [item["action"] for item in saved["state"]["learner_approval_audit"]] == ["requested", "approved"]
    model = saved["models"]["default"]
    if operation == "atlas_onboard_update":
        assert model["onboarding"]["goals"] == ["Build safely"]
        assert model["mastery"] == original["models"]["default"]["mastery"]
        assert saved["drafts"] == before["drafts"]
    else:
        assert model["mastery"] == {}
        assert saved["drafts"]["default"]["values"]["lesson_response"] == "Start"
        assert saved["drafts"]["default"]["revision"] > before["drafts"]["default"]["revision"]
        assert (saved["state"].get("status") == "reset") == (operation == "atlas_session_reset")
    assert PostgresLearningControls(store.dsn, store.namespace, store.user_id).is_cancelled(running) == (
        operation != "atlas_onboard_update")
    assert store.approve_learner_approval(record_id=requested["id"], actor=store.user_id) == result
    assert raw.read() == (saved, saved_revision)
    assert saved["models"]["other"] == original["models"]["other"]
    assert saved["state"]["extension"] == original["state"]["extension"]


def test_learner_approval_scope_payload_and_discard_are_bound(account_transactions):
    store, raw, _ = account_transactions
    before = raw.read()
    for changes in ({"operation": "write_file"}, {"requested_by": "another-owner"},
                    {"payload": {"onboarding": {}, "command": "ignored"}},
                    {"payload": {"onboarding": []}}):
        with pytest.raises(ValueError):
            queue_learner_approval(store, **changes)
    assert raw.read() == before
    requested = queue_learner_approval(store)
    before = raw.read()
    with pytest.raises(ValueError):
        store.approve_learner_approval(record_id=requested["id"], actor="another-owner")
    for owner in ("different-owner",):
        other = PostgresLearnerTransactions(store.dsn, store.namespace, owner)
        with pytest.raises(StateConflict):
            other.approve_learner_approval(record_id=requested["id"], actor=owner)
    assert raw.read() == before
    discarded = store.delete_learner_approval(record_id=requested["id"], actor=store.user_id)
    assert discarded["approval"]["status"] == "deleted"
    before = raw.read()
    with pytest.raises(StateConflict):
        store.approve_learner_approval(record_id=requested["id"], actor=store.user_id)
    with pytest.raises(StateConflict):
        store.delete_learner_approval(record_id=requested["id"], actor=store.user_id)
    assert raw.read() == before


def test_learner_approval_is_invalidated_by_account_roundtrip(account_transactions):
    store, raw, _ = account_transactions
    requested = queue_learner_approval(store, "atlas_learner_reset")
    _, revision = raw.read()
    revision = store.switch_account(revision=revision, account="default", target="other")
    store.switch_account(revision=revision, account="other", target="default")
    before = raw.read()
    with pytest.raises(StateConflict):
        store.approve_learner_approval(record_id=requested["id"], actor=store.user_id)
    assert raw.read() == before
    assert store.delete_learner_approval(record_id=requested["id"], actor=store.user_id)["status"] == "ok"


@pytest.mark.parametrize("change", ["reset", "adaptation", "learning", "metadata", "typed_epoch"])
def test_learner_approval_cannot_resurrect_stale_private_state(account_transactions, change):
    store, raw, _ = account_transactions
    requested = queue_learner_approval(store)
    if change == "reset":
        guard, revision = store.read_approval_guard(account="default")
        store.reset_learner(revision=revision, account="default", approval_guard=guard,
                            session_reset=False, saved_at="reset")
    elif change in ("adaptation", "learning"):
        preview = getattr(store, f"preview_{change}_erasure")(account="default")
        assert "learner_approval_history" in preview["excludes"]
        getattr(store, f"confirm_{change}_erasure")(
            revision=preview["revision"], account="default", preview_token=preview["preview_token"],
            confirmation="DELETE PRIVATE ADAPTATION" if change == "adaptation" else "DELETE SAVED LEARNING")
    elif change == "metadata":
        store.update_account_metadata(revision=raw.read()[1], account="default",
                                      changes={"tier": "pro"}, action="tier", updated_at="updated")
    else:
        bundle, revision = raw.read()
        bundle["state"]["learning_reset_epoch"] = 0
        bundle["state"]["learner_approvals"][0]["learner_write_guard"]["fence"]["reset_epoch"] = False
        raw.write(bundle, revision=revision)
    before = raw.read()
    with pytest.raises(StateConflict):
        store.approve_learner_approval(record_id=requested["id"], actor=store.user_id)
    assert raw.read() == before


@pytest.mark.parametrize("action", ["create", "approve", "delete"])
def test_learner_approval_database_failure_rolls_back_effect_receipt_audit_and_cancellation(
        account_transactions, postgres, action):
    store, raw, _ = account_transactions
    running = store.begin_operation(revision=2, account="default", route="/fixture")
    requested = queue_learner_approval(store, "atlas_session_reset") if action != "create" else None
    before = raw.read()
    postgres("""
CREATE FUNCTION public.reject_approval_write() RETURNS trigger LANGUAGE plpgsql
AS $$ BEGIN RAISE EXCEPTION 'fixture failure'; END $$;
CREATE TRIGGER reject_approval_write BEFORE UPDATE ON public.mammoth_learner_bundles
FOR EACH ROW EXECUTE FUNCTION public.reject_approval_write();
""")
    try:
        with pytest.raises(StateUnavailable):
            if action == "create":
                queue_learner_approval(store)
            else:
                getattr(store, f"{action}_learner_approval")(record_id=requested["id"], actor=store.user_id)
        assert raw.read() == before
        assert not PostgresLearningControls(store.dsn, store.namespace, store.user_id).is_cancelled(running)
    finally:
        postgres("DROP TRIGGER reject_approval_write ON public.mammoth_learner_bundles; "
                 "DROP FUNCTION public.reject_approval_write();")


@pytest.mark.parametrize("discard", [False, True])
def test_learner_approval_concurrent_claims_do_not_replay(account_transactions, discard):
    store, raw, _ = account_transactions
    requested = queue_learner_approval(store, "atlas_session_reset")
    _, revision = raw.read()
    gate = Barrier(2)

    def act(delete):
        gate.wait(timeout=10)
        try:
            method = store.delete_learner_approval if delete else store.approve_learner_approval
            return method(record_id=requested["id"], actor=store.user_id)
        except StateConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(act, False)
        second = pool.submit(act, discard)
        results = [first.result(timeout=15), second.result(timeout=15)]
    saved, saved_revision = raw.read()
    assert saved_revision == revision + 1
    assert len(saved["state"]["learner_approval_audit"]) == 2
    if discard:
        assert sum(result is not None for result in results) == 1
    else:
        assert results[0] == results[1] and results[0]["approval"]["status"] == "approved"


@pytest.mark.parametrize("corrupt", ["null_model", "wrong_model", "null_draft", "queue", "audit", "payload", "receipt"])
def test_learner_approval_corruption_fails_without_partial_writes(account_transactions, corrupt):
    store, raw, _ = account_transactions
    requested = queue_learner_approval(store, "atlas_session_reset")
    bundle, revision = raw.read()
    if corrupt == "null_model":
        bundle["models"]["default"] = None
    elif corrupt == "wrong_model":
        bundle["models"]["default"]["user_id"] = "workspace:another"
    elif corrupt == "null_draft":
        bundle["drafts"]["default"] = None
    elif corrupt == "queue":
        bundle["state"]["learner_approvals"] = None
    elif corrupt == "audit":
        bundle["state"]["learner_approval_audit"] = [{"operation": []}]
    elif corrupt == "payload":
        bundle["state"]["learner_approvals"][0]["payload"] = {"unreviewed": True}
    else:
        bundle["state"]["learner_approvals"][0]["status"] = "approved"
    raw.write(bundle, revision=revision)
    before = raw.read()
    with pytest.raises(StateUnavailable):
        store.approve_learner_approval(record_id=requested["id"], actor=store.user_id)
    assert raw.read() == before


def test_learner_approval_copies_requests_and_enforces_exact_owner_namespace(account_transactions):
    store, raw, original = account_transactions
    requested = queue_learner_approval(store)
    requested["payload"]["onboarding"]["goals"] = ["Not reviewed"]
    for namespace, owner in ((store.namespace, store.user_id.lower()), (store.namespace + "-other", store.user_id)):
        other_raw = PostgresLearnerBundle(store.dsn, namespace, owner)
        other_raw.write(deepcopy(original), revision=0)
        other = PostgresLearnerTransactions(store.dsn, namespace, owner)
        assert other.read_learner_approvals() == []
        with pytest.raises(StateConflict):
            other.approve_learner_approval(record_id=requested["id"], actor=owner)
        with pytest.raises(StateConflict):
            other.delete_learner_approval(record_id=requested["id"], actor=owner)
        assert other_raw.read() == (original, 1)
    with pytest.raises(StateConflict):
        queue_learner_approval(store, id=requested["id"])
    result = store.approve_learner_approval(record_id=requested["id"], actor=store.user_id)
    assert raw.read()[0]["models"]["default"]["onboarding"]["goals"] == ["Build safely"]
    result["approval"]["payload"]["onboarding"]["goals"] = ["Also not reviewed"]
    assert store.read_learner_approvals()[0]["payload"]["onboarding"]["goals"] == ["Build safely"]


def test_learner_approval_retention_never_evicts_pending_requests(account_transactions):
    store, raw, _ = account_transactions
    requested = queue_learner_approval(store)
    bundle, revision = raw.read()
    bundle["state"]["learner_approvals"] = [{**deepcopy(requested), "id": f"pending-{i}"} for i in range(400)]
    bundle["state"]["learner_approval_audit"] *= 400
    raw.write(bundle, revision=revision)
    before = raw.read()
    with pytest.raises(StateConflict, match="queue is full"):
        queue_learner_approval(store)
    assert raw.read() == before
    store.delete_learner_approval(record_id="pending-0", actor=store.user_id)
    latest = queue_learner_approval(store)
    queued = store.read_learner_approvals()
    assert len(queued) == 400
    assert {item["id"] for item in queued} == {f"pending-{i}" for i in range(1, 400)} | {latest["id"]}
    assert len(raw.read()[0]["state"]["learner_approval_audit"]) == 400


@pytest.fixture
def shared_approval_bridge(account_transactions, monkeypatch):
    from fastapi.testclient import TestClient

    import api_server

    store, _, original = account_transactions
    PostgresLearnerBundle(store.dsn, store.namespace, "Another-admin").write(deepcopy(original), revision=0)
    monkeypatch.setenv("MAMMOTH_POSTGRES_DSN", store.dsn)
    monkeypatch.setenv("MAMMOTH_STATE_NAMESPACE", store.namespace)
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: (
        {"id": token, "email": "", "is_admin": token != "member"}
        if token in {store.user_id, "Another-admin", "member"} else None))
    monkeypatch.setattr(api_server, "_completion_ledger", lambda: None)
    monkeypatch.setattr(api_server, "_load_approvals", api_server._read_shared_learner_approvals)
    monkeypatch.setattr(api_server, "_approve_record", api_server._approve_shared_learner_record)
    monkeypatch.setattr(api_server, "_delete_approval_record", api_server._delete_shared_learner_record)

    def reject_local(*args, **kwargs):
        raise AssertionError("The shared approval bridge must not use local state, tasks or execution.")

    for name in ("_read_json", "_write_json", "_load_atlas_state", "_load_learning_export_state",
                 "_upsert_task", "_append_activity", "_execute_approval_record"):
        monkeypatch.setattr(api_server, name, reject_local)
    user_token = api_server._REQUEST_USER_ID.set(store.user_id)
    admin_token = api_server._REQUEST_IS_ADMIN.set(True)
    try:
        yield api_server, TestClient(api_server.app), {"Authorization": f"Bearer {store.user_id}"}
    finally:
        api_server._REQUEST_IS_ADMIN.reset(admin_token)
        api_server._REQUEST_USER_ID.reset(user_token)


def test_shared_approval_api_bridge_binds_owner_and_reviewed_payload(shared_approval_bridge, account_transactions):
    api, client, headers = shared_approval_bridge
    store, raw, _ = account_transactions
    queued = api._create_shared_learner_approval(
        "atlas_onboard_update",
        onboarding={"experience_level": "advanced", "goals": ["Reviewed goals"], "user_id": "Another-admin"})
    approval_id = queued["approval"]["id"]
    assert queued["preview"]["experience_level"] == "advanced"
    assert queued["preview"]["account_id"] == "default"
    assert queued["preview"]["onboarding"]["goals"] == ["Reviewed goals"]
    assert queued["approval"]["requested_by"] == store.user_id
    assert client.get("/api/approvals", headers=headers).json() == [queued["approval"]]
    other_headers = {"Authorization": "Bearer Another-admin"}
    assert client.get("/api/approvals", headers=other_headers).json() == []
    assert client.post(f"/api/approvals/{approval_id}/approve", headers=other_headers).status_code == 409
    assert client.delete(f"/api/approvals/{approval_id}", headers=other_headers).status_code == 409
    applied = client.post(
        f"/api/approvals/{approval_id}/approve", headers=headers,
        json={"user_id": "Another-admin", "operation": "write_file", "payload": {"onboarding": {"goals": ["Not reviewed"]}}})
    assert applied.status_code == 200, applied.text
    bundle, revision = raw.read()
    assert bundle["models"]["default"]["user_id"] == "workspace:default"
    assert bundle["models"]["default"]["onboarding"]["goals"] == ["Reviewed goals"]
    assert all(item["actor"] == store.user_id for item in bundle["state"]["learner_approval_audit"])
    replay = client.post(f"/api/approvals/{approval_id}/approve", headers=headers)
    assert replay.status_code == 200 and replay.json() == applied.json()
    assert raw.read() == (bundle, revision)


def test_shared_approval_api_bridge_preserves_admin_checks_and_discard(shared_approval_bridge, account_transactions):
    api, client, headers = shared_approval_bridge
    _, raw, _ = account_transactions
    queued = api._create_shared_learner_approval("atlas_session_reset")
    approval_id = queued["approval"]["id"]
    before = raw.read()
    for method, path in (("get", "/api/approvals"), ("post", f"/api/approvals/{approval_id}/approve"),
                         ("delete", f"/api/approvals/{approval_id}")):
        assert getattr(client, method)(path, headers={"Authorization": "Bearer member"}).status_code == 403
        assert getattr(client, method)(path).status_code == 401
    assert raw.read() == before
    discarded = client.delete(f"/api/approvals/{approval_id}", headers=headers)
    assert discarded.status_code == 200 and discarded.json()["approval"]["status"] == "deleted"
    assert client.post(f"/api/approvals/{approval_id}/approve", headers=headers).status_code == 409
    assert raw.read()[0]["models"] == before[0]["models"]


def test_shared_approval_api_bridge_fails_closed_for_storage_auth_and_bad_requests(
        shared_approval_bridge, account_transactions, monkeypatch):
    from fastapi import HTTPException

    api, client, headers = shared_approval_bridge
    _, raw, _ = account_transactions
    before = raw.read()
    for operation, onboarding in (("write_file", None), ("atlas_onboard_update", []), ("atlas_learner_reset", {})):
        with pytest.raises(HTTPException) as exc:
            api._create_shared_learner_approval(operation, onboarding=onboarding)
        assert exc.value.status_code == 400
    with monkeypatch.context() as patch:
        patch.setattr(api, "_AUTH_REQUIRED", False)
        with pytest.raises(HTTPException) as exc:
            api._create_shared_learner_approval("atlas_learner_reset")
        assert exc.value.status_code == 503
    with monkeypatch.context() as patch:
        patch.setenv("MAMMOTH_STATE_NAMESPACE", "")
        response = client.get("/api/approvals", headers=headers)
        assert response.status_code == 503
        assert "No local fallback" in response.json()["detail"]
    assert raw.read() == before


def test_shared_approval_api_bridge_maps_stale_context_without_execution(shared_approval_bridge, account_transactions):
    api, client, headers = shared_approval_bridge
    store, raw, _ = account_transactions
    queued = api._create_shared_learner_approval("atlas_learner_reset")
    guard, revision = store.read_approval_guard(account="default")
    store.reset_learner(revision=revision, account="default", approval_guard=guard,
                        session_reset=False, saved_at="reset")
    before = raw.read()
    response = client.post(f"/api/approvals/{queued['approval']['id']}/approve", headers=headers)
    assert response.status_code == 409 and "stale" in response.json()["detail"]
    assert raw.read() == before


def test_real_account_roundtrip_preserves_drafts_and_fences_old_requests(account_transactions):
    store, raw, original = account_transactions
    first, revision = store.read_workspace(account="default")
    saved, revision = write_draft(store, first, revision, lesson_response="Keep my draft")
    before_switch, _ = raw.read()
    revision = store.switch_account(revision=revision, account="default", target="other")
    assert store.read_active_account() == ("other", revision)
    away, _ = raw.read()
    state = away["state"]
    first_epoch = state["learning_account_epoch"]
    assert state["lesson_id"] == "two" and state["curriculum_library"] == ["other-course"]
    assert state["lesson_telemetry"] == {"two": {"visits": 1}}
    assert all(field not in state for field in
               ("learner_model", "learner_context", "learner_profile", "learner_storage"))
    assert first_epoch != "not-a-root-epoch"
    assert state["account_sessions"]["default"]["extension"] == {"retain": True}
    assert away["models"] == before_switch["models"] and away["drafts"] == before_switch["drafts"]
    assert store.read_workspace(account="other")[0]["values"]["lesson_response"] == "Other starter"
    revision = store.switch_account(revision=revision, account="other", target="default")
    restored, _ = store.read_workspace(account="default")
    final, _ = raw.read()
    assert final["state"]["learning_account_epoch"] != first_epoch
    assert final["state"]["account_collections_epoch"] != state["account_collections_epoch"]
    assert final["state"]["lesson_telemetry"] == original["state"]["lesson_telemetry"]
    assert final["state"]["extension"] == original["state"]["extension"]
    assert restored["values"] == saved["values"] and restored["exercise_key"] != saved["exercise_key"]
    with pytest.raises(StateConflict):
        write_draft(store, saved, revision, lesson_response="Late old tab")
    write_draft(store, restored, revision, lesson_response="Resumed safely")


@pytest.mark.parametrize("target", ["default", "other"])
def test_account_removal_is_revision_bound_not_private_data_erasure(account_transactions, target):
    store, raw, original = account_transactions
    workspace, revision = store.read_workspace(account="default")
    _, revision = write_draft(store, workspace, revision, lesson_response="Retained private draft")
    before, _ = raw.read()
    new_revision = store.delete_account(
        revision=revision, account="default", target=target, deleted_at="fixture-deleted")
    after, actual_revision = raw.read()
    remaining = "other" if target == "default" else "default"
    assert actual_revision == new_revision == revision + 1
    assert store.read_active_account() == (remaining, new_revision)
    assert target not in after["state"]["accounts"] and target not in after["state"]["account_sessions"]
    assert after["drafts"] == before["drafts"] and after["models"] == original["models"]
    assert after["state"]["learner_erasure"] == original["state"]["learner_erasure"]
    assert after["state"]["updated_at"] == "fixture-deleted"
    if target == "other":
        expected = deepcopy(before["state"])
        del expected["accounts"]["other"]
        del expected["account_sessions"]["other"]
        expected.update(updated_at="fixture-deleted",
                        account_collections_epoch=after["state"]["account_collections_epoch"])
        assert after["state"] == expected
    with pytest.raises(StateConflict):
        store.delete_account(revision=revision, account="default", target=target, deleted_at="stale")
    with pytest.raises(StateConflict):
        store.delete_account(revision=new_revision, account=remaining, target=remaining, deleted_at="last")
    with pytest.raises(StateConflict):
        store.switch_account(revision=new_revision, account=remaining, target=target)
    assert raw.read() == (after, new_revision)


def test_switch_preserves_rootless_session_fallback_and_same_account_is_noop(account_transactions):
    store, raw, original = account_transactions
    bundle = deepcopy(original)
    for key in ("workspace_epoch", "lesson_id", "current_exercise"):
        bundle["state"]["account_sessions"]["default"][key] = bundle["state"].pop(key)
    revision = raw.write(bundle, revision=2)
    assert store.switch_account(revision=revision, account="default", target="default") == revision
    assert raw.read() == (bundle, revision)
    expected, _ = store.read_workspace(account="default")
    revision = store.switch_account(revision=revision, account="default", target="other")
    revision = store.switch_account(revision=revision, account="other", target="default")
    restored, actual_revision = store.read_workspace(account="default")
    assert actual_revision == revision and restored["values"] == expected["values"]
    assert raw.read()[0]["state"]["lesson_id"] == original["state"]["lesson_id"]


@pytest.mark.parametrize("legacy_account", [None, "default"])
def test_legacy_account_identity_fallback_remains_compatible(account_transactions, legacy_account):
    store, raw, original = account_transactions
    bundle = deepcopy(original)
    bundle["state"]["active_account_id"] = None
    bundle["state"]["current_account_id"] = legacy_account
    revision = raw.write(bundle, revision=2)
    assert store.read_active_account() == ("default", revision)
    assert store.read_workspace(account="default")[1] == revision
    revision = store.switch_account(revision=revision, account="default", target="other")
    assert store.read_active_account() == ("other", revision)


def test_active_removal_selects_deterministic_replacement_without_resaving_deleted_session(account_transactions):
    store, raw, original = account_transactions
    bundle = deepcopy(original)
    bundle["state"]["accounts"]["alpha"] = deepcopy(bundle["state"]["accounts"]["other"])
    bundle["state"]["account_sessions"]["alpha"] = {
        "lesson_id": "alpha", "current_exercise": {"starter_response": "Alpha"},
    }
    revision = raw.write(bundle, revision=2)
    revision = store.delete_account(revision=revision, account="default", target="default", deleted_at="deleted")
    after, _ = raw.read()
    assert store.read_active_account() == ("alpha", revision)
    assert "default" not in after["state"]["account_sessions"]
    assert all(field not in after["state"] for field in
               ("learner_model", "learner_context", "learner_profile", "learner_storage"))
    assert after["state"]["account_sessions"]["other"] == bundle["state"]["account_sessions"]["other"]
    assert store.read_workspace(account="alpha")[0]["values"]["lesson_response"] == "Alpha"


def test_account_changes_require_exact_owner_namespace_active_account_and_revision(account_transactions):
    store, raw, original = account_transactions
    for other in (
        PostgresLearnerTransactions(store.dsn, store.namespace, "different-owner"),
        PostgresLearnerTransactions(store.dsn, store.namespace + "-other", store.user_id),
    ):
        with pytest.raises(StateConflict):
            other.read_active_account()
        with pytest.raises(StateConflict):
            other.switch_account(revision=2, account="default", target="other")
        with pytest.raises(StateConflict):
            other.delete_account(revision=2, account="default", target="other", deleted_at="deleted")
    for change in ({"revision": 1}, {"account": "other"}, {"target": "missing"}):
        args = {"revision": 2, "account": "default", "target": "other", **change}
        with pytest.raises(StateConflict):
            store.switch_account(**args)
        with pytest.raises(StateConflict):
            store.delete_account(**args, deleted_at="deleted")
    assert raw.read() == (original, 2)


def test_invalid_account_change_input_cannot_write(account_transactions):
    store, raw, original = account_transactions
    for revision in (None, True, 0, -1, 2.0):
        with pytest.raises(ValueError):
            store.switch_account(revision=revision, account="default", target="other")
        with pytest.raises(ValueError):
            store.delete_account(revision=revision, account="default", target="other", deleted_at="deleted")
    for target in (None, "Other", "--other", ["other"]):
        with pytest.raises(ValueError):
            store.switch_account(revision=2, account="default", target=target)
        with pytest.raises(ValueError):
            store.delete_account(revision=2, account="default", target=target, deleted_at="deleted")
    for timestamp in (None, "", 1):
        with pytest.raises(ValueError):
            store.delete_account(revision=2, account="default", target="other", deleted_at=timestamp)
    assert raw.read() == (original, 2)


@pytest.mark.parametrize("changes", [
    {"accounts": []},
    {"accounts": {"other": {}}},
    {"account_sessions": []},
    {"account_sessions": {"other": None}},
    {"account_sessions": {"Not-Canonical": {}}},
    {"active_account_id": False},
    {"active_account_id": "missing"},
    {"accounts": {"default": {}, "other": {}}},
    {"accounts": {"default": {"profile": {"email": []}, "tier": "explorer", "developer_access": False}}},
    {"accounts": {"default": {"profile": {}, "tier": [], "developer_access": False}}},
    {"accounts": {"default": {"profile": {}, "tier": "explorer", "developer_access": 1}}},
    {"accounts": {"default": {"profile": {}, "tier": "explorer", "developer_access": False, "created_at": 1}}},
    {"accounts": {"default": {"profile": {}, "tier": "explorer", "developer_access": False, "updated_at": []}}},
])
def test_corrupt_account_state_is_not_normalized_or_partially_changed(account_transactions, changes):
    store, raw, original = account_transactions
    broken = deepcopy(original)
    broken["state"].update(changes)
    revision = raw.write(broken, revision=2)
    for action in (
        store.read_active_account,
        store.read_account_view,
        lambda: store.switch_account(revision=revision, account=broken["state"]["active_account_id"], target="other"),
        lambda: store.delete_account(revision=revision, account=broken["state"]["active_account_id"],
                                     target="other", deleted_at="deleted"),
        lambda: store.create_account(revision=revision, account=broken["state"]["active_account_id"],
                                     target="third", profile={"display_name": "Third", "email": "", "organization": ""},
                                     created_at="created"),
        lambda: store.update_account_metadata(revision=revision, account=broken["state"]["active_account_id"],
                                              changes={"tier": "pro"}, action="fixture", updated_at="updated"),
    ):
        with pytest.raises(StateUnavailable):
            action()
    assert raw.read() == (broken, revision)


@pytest.mark.parametrize("action", ["switch", "remove"])
def test_account_change_and_draft_write_race_has_one_winner(account_transactions, action):
    store, raw, original = account_transactions
    workspace, revision = store.read_workspace(account="default")

    def update(kind):
        try:
            if kind == "draft":
                return write_draft(store, workspace, revision, lesson_response="Concurrent draft")[1]
            if action == "switch":
                return store.switch_account(revision=revision, account="default", target="other")
            return store.delete_account(revision=revision, account="default", target="default", deleted_at="deleted")
        except StateConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(update, ("draft", "account")))
    assert results.count(None) == 1 and results.count(revision + 1) == 1
    after, actual_revision = raw.read()
    assert actual_revision == revision + 1 and after["models"] == original["models"]
    if results[0] is not None:
        assert after["state"] == original["state"]
        assert after["drafts"]["default"]["values"]["lesson_response"] == "Concurrent draft"
    else:
        assert after["drafts"] == original["drafts"]
        assert store.read_active_account() == ("other", actual_revision)
        with pytest.raises(StateConflict):
            write_draft(store, workspace, actual_revision, lesson_response="Late write")


@pytest.mark.parametrize("action", ["switch", "remove"])
def test_failure_after_account_update_rolls_back_whole_transaction(account_transactions, monkeypatch, action):
    store, raw, original = account_transactions
    save = store._save_account_state_locked

    def fail_after_update(connection, state, revision):
        save(connection, state, revision)
        raise StateUnavailable("Fixture failure after UPDATE.")

    monkeypatch.setattr(store, "_save_account_state_locked", fail_after_update)
    with pytest.raises(StateUnavailable, match="Fixture failure"):
        if action == "switch":
            store.switch_account(revision=2, account="default", target="other")
        else:
            store.delete_account(revision=2, account="default", target="default", deleted_at="deleted")
    assert raw.read() == (original, 2)
    assert store.read_active_account() == ("default", 2)


def test_database_rejection_does_not_confirm_account_removal(account_transactions):
    store, raw, original = account_transactions
    with pytest.raises(StateUnavailable):
        store.delete_account(revision=2, account="default", target="default", deleted_at="invalid\x00timestamp")
    assert raw.read() == (original, 2)


def test_tracked_operation_publishes_only_learning_session_fields(account_transactions):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    controls = PostgresLearningControls(store.dsn, store.namespace, store.user_id)
    assert controls.snapshot()["admitted_requests"] == 1
    assert raw.read() == (original, 2)
    result, revision = store.update_learning_session(
        revision=2, account="default", operation_id=operation,
        changes={"topic": "Updated", "current_lesson": {"title": "New"}}, remove=["lesson_id"])
    assert result["topic"] == "Updated" and "lesson_id" not in result and revision == 3
    assert store.read_learning_session(account="default") == (result, revision)
    after, _ = raw.read()
    assert after["models"] == original["models"] and after["drafts"] == original["drafts"]
    assert after["state"]["account_sessions"]["default"]["topic"] == "Updated"
    assert after["state"]["account_sessions"]["other"] == original["state"]["account_sessions"]["other"]
    assert after["state"]["learner_context"] == original["state"]["learner_context"]
    assert "learner_context" not in result and "accounts" not in result
    controls.cancel(operation)
    with pytest.raises(StateConflict):
        store.update_learning_session(revision=revision, account="default", operation_id=operation,
                                      changes={"topic": "Cancelled result"})
    assert raw.read() == (after, revision)


def test_account_roundtrip_cancels_operation_and_rejects_late_result(account_transactions):
    store, raw, _ = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    controls = PostgresLearningControls(store.dsn, store.namespace, store.user_id)
    revision = store.switch_account(revision=2, account="default", target="other")
    assert controls.is_cancelled(operation)
    revision = store.switch_account(revision=revision, account="other", target="default")
    before = raw.read()
    with pytest.raises(StateConflict):
        store.update_learning_session(revision=revision, account="default", operation_id=operation,
                                      changes={"topic": "Late old-account result"})
    assert raw.read() == before


def test_guarded_and_legacy_admission_share_one_ceiling_without_replaying_work(account_transactions):
    store, raw, original = account_transactions
    controls = PostgresLearningControls(store.dsn, store.namespace, store.user_id)
    controls.set_limit(3)

    def admit(index):
        try:
            if index % 2:
                return store.begin_operation(revision=2, account="default", route="/fixture")
            return controls.begin("/legacy-fixture", "default")
        except LearningLimitReached:
            return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(admit, range(12)))
    assert sum(result is not None for result in results) == 3
    snapshot = controls.snapshot()
    assert snapshot["admitted_requests"] == 3 and len(snapshot["operations"]) == 3
    assert raw.read() == (original, 2)
    with pytest.raises(LearningLimitReached):
        store.begin_operation(revision=2, account="default", route="/fixture")
    assert controls.snapshot()["admitted_requests"] == 3


def test_failed_fence_insert_rolls_back_admission_and_operation(account_transactions, postgres):
    store, raw, original = account_transactions
    controls = PostgresLearningControls(store.dsn, store.namespace, store.user_id)
    postgres("""
CREATE FUNCTION public.fixture_reject_fence() RETURNS trigger LANGUAGE plpgsql
AS $$ BEGIN RAISE EXCEPTION 'fixture failure'; END $$;
CREATE TRIGGER fixture_reject_fence BEFORE INSERT ON public.mammoth_learner_operation_fences
FOR EACH ROW EXECUTE FUNCTION public.fixture_reject_fence();
""")
    try:
        with pytest.raises(StateUnavailable):
            store.begin_operation(revision=2, account="default", route="/fixture")
        snapshot = controls.snapshot()
        assert snapshot["admitted_requests"] == 0 and snapshot["operations"] == []
        assert raw.read() == (original, 2)
    finally:
        postgres("DROP TRIGGER fixture_reject_fence ON public.mammoth_learner_operation_fences; "
                 "DROP FUNCTION public.fixture_reject_fence();")


@pytest.mark.parametrize("changes", [
    {"learning_account_epoch": "changed"},
    {"account_collections_epoch": "changed"},
    {"learning_erasure_epoch": "changed"},
    {"learning_reset_epoch": "changed"},
    {"learner_erasure": {"default": {"epoch": "b" * 32, "status": "complete"}}},
])
def test_saved_fence_rejects_stale_results_even_with_fresh_revision(account_transactions, changes):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    newer = deepcopy(original)
    newer["state"].update(changes)
    revision = raw.write(newer, revision=2)
    with pytest.raises(StateConflict, match="stale"):
        store.update_learning_session(revision=revision, account="default", operation_id=operation,
                                      changes={"topic": "Stale result"})
    assert raw.read() == (newer, revision)
    fresh = store.begin_operation(revision=revision, account="default", route="/fixture")
    result, _ = store.update_learning_session(revision=revision, account="default", operation_id=fresh,
                                              changes={"topic": "Fresh result"})
    assert result["topic"] == "Fresh result"


def test_unfenced_missing_or_foreign_operations_cannot_publish(account_transactions):
    store, raw, original = account_transactions
    operations = ["missing"]
    for owner, namespace, account in (
        (store.user_id, store.namespace, "default"),
        (store.user_id, store.namespace, "other"),
        ("other-owner", store.namespace, "default"),
        (store.user_id, store.namespace + "-other", "default"),
    ):
        operations.append(PostgresLearningControls(store.dsn, namespace, owner).begin("/legacy-fixture", account))
    for operation in operations:
        with pytest.raises(StateConflict):
            store.update_learning_session(revision=2, account="default", operation_id=operation,
                                          changes={"topic": "Unbound result"})
    for owner, namespace in (("other-owner", store.namespace), (store.user_id, store.namespace + "-other")):
        other = PostgresLearnerTransactions(store.dsn, namespace, owner)
        with pytest.raises(StateConflict):
            other.begin_operation(revision=2, account="default", route="/fixture")
        with pytest.raises(StateConflict):
            other.read_learning_session(account="default")
    assert raw.read() == (original, 2)


@pytest.mark.parametrize("status", ["finished", "failed", "cancelled_at_boundary"])
def test_terminal_operation_cannot_publish_or_be_revived(account_transactions, status):
    store, raw, original = account_transactions
    controls = PostgresLearningControls(store.dsn, store.namespace, store.user_id)
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    controls.finish(operation, status)
    with pytest.raises(StateConflict):
        store.update_learning_session(revision=2, account="default", operation_id=operation, changes={"topic": "Late"})
    with database(store.dsn) as connection:
        connection.execute("UPDATE public.mammoth_learning_operations SET status='running' "
                           "WHERE namespace=%s AND user_id=%s AND id=%s", (store.namespace, store.user_id, operation))
    with pytest.raises(StateConflict):
        store.update_learning_session(revision=2, account="default", operation_id=operation, changes={"topic": "Revived"})
    assert raw.read() == (original, 2)


def test_invalid_session_changes_and_requests_leave_state_unchanged(account_transactions):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    for changes, remove in (
        ({}, ()), ({"accounts": {}}, ()), ({"learner_model": {}}, ()), ({"learner_profile": {}}, ()),
        ({"learning_account_epoch": "caller"}, ()), ({"topic": float("nan")}, ()),
        ({"topic": ("lossy",)}, ()), ({"topic": "x"}, ["topic"]), ({}, ["topic", "topic"]),
        ({}, ["learner_context"]), ({}, [None]),
    ):
        with pytest.raises(ValueError):
            store.update_learning_session(revision=2, account="default", operation_id=operation,
                                          changes=changes, remove=remove)
    for revision in (None, True, 0):
        with pytest.raises(ValueError):
            store.begin_operation(revision=revision, account="default", route="/fixture")
        with pytest.raises(ValueError):
            store.update_learning_session(revision=revision, account="default", operation_id=operation,
                                          changes={"topic": "x"})
    for route in (None, ""):
        with pytest.raises(ValueError):
            store.begin_operation(revision=2, account="default", route=route)
    for operation_id in (None, ""):
        with pytest.raises(ValueError):
            store.update_learning_session(revision=2, account="default", operation_id=operation_id, changes={"topic": "x"})
    assert raw.read() == (original, 2)


@pytest.mark.parametrize("broken_field", ["pending", "erasure", "sessions"])
def test_pending_erasure_and_corrupt_state_prevent_admission_or_results(account_transactions, broken_field):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    broken = deepcopy(original)
    if broken_field == "pending":
        broken["state"]["learner_erasure"]["default"] = {"epoch": "b" * 32, "status": "pending"}
        error = StateConflict
    elif broken_field == "erasure":
        broken["state"]["learner_erasure"] = {"default": {"status": "invalid"}}
        error = StateUnavailable
    else:
        broken["state"]["account_sessions"]["default"] = None
        error = StateUnavailable
    revision = raw.write(broken, revision=2)
    with pytest.raises(error):
        store.begin_operation(revision=revision, account="default", route="/fixture")
    with pytest.raises(error):
        store.update_learning_session(revision=revision, account="default", operation_id=operation,
                                      changes={"topic": "Blocked"})
    assert raw.read() == (broken, revision)
    assert PostgresLearningControls(store.dsn, store.namespace, store.user_id).snapshot()["admitted_requests"] == 1


@pytest.mark.parametrize("action", ["switch", "remove"])
def test_account_transaction_failure_rolls_back_cancellation_too(account_transactions, monkeypatch, action):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    save = store._save_account_state_locked

    def fail_after_update(connection, state, revision):
        save(connection, state, revision)
        raise StateUnavailable("Fixture failure after coordinated cancellation.")

    monkeypatch.setattr(store, "_save_account_state_locked", fail_after_update)
    with pytest.raises(StateUnavailable, match="Fixture failure"):
        if action == "switch":
            store.switch_account(revision=2, account="default", target="other")
        else:
            store.delete_account(revision=2, account="default", target="default", deleted_at="deleted")
    assert raw.read() == (original, 2)
    assert not PostgresLearningControls(store.dsn, store.namespace, store.user_id).is_cancelled(operation)


def test_account_removal_cancels_only_target_and_noop_cancels_nothing(account_transactions):
    store, _, _ = account_transactions
    controls = PostgresLearningControls(store.dsn, store.namespace, store.user_id)
    active = store.begin_operation(revision=2, account="default", route="/fixture")
    other = controls.begin("/legacy-fixture", "other")
    foreign = PostgresLearningControls(store.dsn, store.namespace, "different-owner")
    foreign_operation = foreign.begin("/legacy-fixture", "other")
    assert store.switch_account(revision=2, account="default", target="default") == 2
    assert not controls.is_cancelled(active)
    store.delete_account(revision=2, account="default", target="other", deleted_at="deleted")
    assert controls.is_cancelled(other) and not controls.is_cancelled(active)
    assert not foreign.is_cancelled(foreign_operation)


def test_admission_race_with_switch_cannot_leave_live_departed_account_work(account_transactions):
    store, _, _ = account_transactions

    def change(kind):
        if kind == "switch":
            return store.switch_account(revision=2, account="default", target="other")
        try:
            return store.begin_operation(revision=2, account="default", route="/fixture")
        except StateConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        admitted, revision = list(pool.map(change, ("admit", "switch")))
    snapshot = PostgresLearningControls(store.dsn, store.namespace, store.user_id).snapshot()
    assert store.read_active_account() == ("other", revision)
    assert snapshot["admitted_requests"] == (1 if admitted else 0)
    assert all(operation["status"] == "cancellation_requested" for operation in snapshot["operations"])


def test_fences_are_private_immutable_owner_bound_and_follow_operation_retention(account_transactions, postgres):
    from psycopg.conninfo import make_conninfo

    store, _, _ = account_transactions
    dsn = make_conninfo(store.dsn, options="-c role=service_role")
    service = PostgresLearnerTransactions(dsn, store.namespace, store.user_id)
    operation = service.begin_operation(revision=2, account="default", route="/fixture")
    result, _ = service.update_learning_session(revision=2, account="default", operation_id=operation,
                                                changes={"topic": "Service result"})
    assert result["topic"] == "Service result"
    postgres(FENCE_SCHEMA.read_text(encoding="utf-8"))
    for role in ("anon", "authenticated"):
        denied = postgres(f"SET ROLE {role}; SELECT * FROM public.mammoth_learner_operation_fences", check=False)
        assert denied.returncode != 0 and "permission denied" in denied.stderr
    for statement in (
        "UPDATE public.mammoth_learner_operation_fences SET fence='{}'::jsonb WHERE false",
        "DELETE FROM public.mammoth_learner_operation_fences WHERE false",
    ):
        with pytest.raises(StateUnavailable), database(dsn) as connection:
            connection.execute(statement)
    orphan_controls = PostgresLearningControls(dsn, store.namespace, "no-bundle-owner")
    orphan = orphan_controls.begin("/legacy-fixture", "default")
    with pytest.raises(StateUnavailable), database(dsn) as connection:
        connection.execute(
            "INSERT INTO public.mammoth_learner_operation_fences VALUES(%s,%s,%s,'{}'::jsonb)",
            (store.namespace, "no-bundle-owner", orphan),
        )
    with database(dsn) as connection:
        assert connection.execute(
            "SELECT count(*) FROM public.mammoth_learner_operation_fences "
            "WHERE namespace=%s AND user_id=%s AND operation_id=%s",
            (store.namespace, store.user_id, operation),
        ).fetchone()[0] == 1
    PostgresLearningControls(dsn, store.namespace, store.user_id).finish(operation, "finished")
    with database(dsn) as connection:
        connection.execute("DELETE FROM public.mammoth_learning_operations "
                           "WHERE namespace=%s AND user_id=%s AND id=%s", (store.namespace, store.user_id, operation))
        assert connection.execute(
            "SELECT count(*) FROM public.mammoth_learner_operation_fences "
            "WHERE namespace=%s AND user_id=%s AND operation_id=%s",
            (store.namespace, store.user_id, operation),
        ).fetchone()[0] == 0


def test_cancellation_waits_for_guarded_publication_to_commit(account_transactions, monkeypatch):
    from psycopg.conninfo import make_conninfo

    store, _, _ = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    application = "cancel_fixture_" + uuid.uuid4().hex
    controls = PostgresLearningControls(
        make_conninfo(store.dsn, application_name=application), store.namespace, store.user_id)
    entered, proceed = Event(), Event()
    save = store._save_account_state_locked

    def pause_before_write(connection, state, revision):
        entered.set()
        assert proceed.wait(10)
        return save(connection, state, revision)

    monkeypatch.setattr(store, "_save_account_state_locked", pause_before_write)
    with ThreadPoolExecutor(max_workers=2) as pool:
        publish = pool.submit(store.update_learning_session, revision=2, account="default",
                              operation_id=operation, changes={"topic": "Committed before cancellation"})
        try:
            assert entered.wait(5)
            cancel = pool.submit(controls.cancel, operation)
            with database(store.dsn) as connection:
                deadline = time.monotonic() + 4
                waiting = False
                while time.monotonic() < deadline and not cancel.done():
                    connection.execute("SELECT pg_stat_clear_snapshot()")
                    waiting = connection.execute(
                        "SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE application_name=%s "
                        "AND wait_event_type='Lock')", (application,),
                    ).fetchone()[0]
                    if waiting:
                        break
                    time.sleep(0.05)
            assert waiting and not cancel.done()
        finally:
            proceed.set()
        result, revision = publish.result(timeout=10)
        assert cancel.result(timeout=10) == "cancellation_requested"
    assert result["topic"] == "Committed before cancellation" and revision == 3
    with pytest.raises(StateConflict):
        store.update_learning_session(revision=revision, account="default", operation_id=operation,
                                      changes={"topic": "Late after cancellation"})
    assert store.read_learning_session(account="default") == (result, revision)


def test_failed_session_publication_preserves_state_and_running_operation(account_transactions):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    with pytest.raises(StateUnavailable):
        store.update_learning_session(revision=2, account="default", operation_id=operation,
                                      changes={"topic": "invalid\x00value"})
    assert raw.read() == (original, 2)
    snapshot = PostgresLearningControls(store.dsn, store.namespace, store.user_id).snapshot()
    assert snapshot["admitted_requests"] == 1
    assert [(entry["id"], entry["status"]) for entry in snapshot["operations"]] == [(operation, "running")]


@pytest.mark.parametrize("activate", [True, False])
def test_account_creation_is_atomic_scoped_and_fences_old_work(account_transactions, activate):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    profile = {"display_name": "Third", "email": "", "organization": ""}
    revision = store.create_account(revision=2, account="default", target="third",
                                    profile=profile, created_at="fixture-created", activate=activate)
    after, actual_revision = raw.read()
    state = after["state"]
    assert revision == actual_revision == 3
    assert state["accounts"]["third"] == {
        "profile": profile, "tier": "explorer", "developer_access": False,
        "created_at": "fixture-created", "updated_at": "fixture-created",
        "profile_updated_at": "fixture-created",
    }
    assert state["account_sessions"]["third"] == {"status": "no_session", "updated_at": "fixture-created"}
    assert after["models"] == original["models"] and after["drafts"] == original["drafts"]
    assert state["account_sessions"]["other"] == original["state"]["account_sessions"]["other"]
    assert state["extension"] == original["state"]["extension"]
    assert state["account_collections_epoch"] != original["state"].get("account_collections_epoch")
    assert state["active_account_id"] == ("third" if activate else "default")
    controls = PostgresLearningControls(store.dsn, store.namespace, store.user_id)
    assert controls.is_cancelled(operation) is activate
    if activate:
        assert state["learning_account_epoch"] != original["state"]["learning_account_epoch"]
        assert state["account_sessions"]["default"]["current_exercise"] == original["state"]["current_exercise"]
        assert all(key not in state for key in ("current_exercise", "learner_model", "learner_context"))
    else:
        assert state["learning_account_epoch"] == original["state"]["learning_account_epoch"]
        assert state["current_exercise"] == original["state"]["current_exercise"]
        with pytest.raises(StateConflict):
            store.update_learning_session(revision=revision, account="default", operation_id=operation,
                                          changes={"topic": "Stale result"})
    assert raw.read() == (after, revision)


def test_account_metadata_updates_preserve_extensions_and_return_private_safe_view(account_transactions):
    store, raw, original = account_transactions
    before = deepcopy(original)
    before["state"]["accounts"]["default"]["profile"]["extension"] = {"private": "retain"}
    revision = raw.write(before, revision=2)
    operation = store.begin_operation(revision=revision, account="default", route="/fixture")
    profile = {"display_name": "Updated", "email": "fixture@example.test", "organization": "Fixture"}
    changes = {"profile": profile, "tier": "pro", "developer_access": True}
    revision = store.update_account_metadata(revision=revision, account="default", changes=changes,
                                             action="fixture_metadata", updated_at="fixture-updated")
    after, actual_revision = raw.read()
    state = after["state"]
    assert revision == actual_revision == 4
    expected_profile = {**profile, "extension": {"private": "retain"}}
    assert state["account_profile"] == state["accounts"]["default"]["profile"] == expected_profile
    for key in ("tier", "developer_access"):
        assert state[key] == state["accounts"]["default"][key] == changes[key]
        assert state[key + "_updated_at"] == "fixture-updated"
    assert state["account_profile_updated_at"] == state["accounts"]["default"]["profile_updated_at"] == "fixture-updated"
    assert state["accounts"]["default"]["extension"] == before["state"]["accounts"]["default"]["extension"]
    assert state["accounts"]["other"] == before["state"]["accounts"]["other"]
    assert state["account_sessions"] == before["state"]["account_sessions"]
    assert state["learning_account_epoch"] == before["state"]["learning_account_epoch"]
    assert state["account_collections_epoch"] != before["state"].get("account_collections_epoch")
    assert state["account_metadata_audit"] == [{
        "account_id": "default", "action": "fixture_metadata",
        "fields": ["developer_access", "profile", "tier"], "timestamp": "fixture-updated",
    }]
    assert after["models"] == before["models"] and after["drafts"] == before["drafts"]
    view, view_revision = store.read_account_view()
    assert view_revision == revision
    assert set(view) == {"active_account_id", "accounts", "account_sessions"}
    assert view["active_account_id"] == "default" and view["account_sessions"] == {}
    assert view["accounts"]["default"]["profile"] == profile
    assert "extension" not in repr(view) and "learner_" not in repr(view)
    with pytest.raises(StateConflict):
        store.update_learning_session(revision=revision, account="default", operation_id=operation,
                                      changes={"topic": "Stale metadata result"})
    assert raw.read() == (after, revision)


@pytest.mark.parametrize("collection", ["accounts", "account_sessions", "drafts", "models", "learner_erasure"])
def test_new_account_cannot_reattach_existing_or_retained_private_identity(account_transactions, collection):
    store, raw, original = account_transactions
    before = deepcopy(original)
    if collection in ("drafts", "models"):
        before[collection]["third"] = None
    elif collection == "accounts":
        before["state"][collection]["third"] = deepcopy(before["state"]["accounts"]["other"])
    elif collection == "learner_erasure":
        before["state"][collection]["third"] = {"epoch": "c" * 32, "status": "complete"}
    else:
        before["state"][collection]["third"] = {"extension": "Retained session"}
    revision = raw.write(before, revision=2)
    with pytest.raises(StateConflict, match="review"):
        store.create_account(revision=revision, account="default", target="third",
                             profile={"display_name": "Third", "email": "", "organization": ""}, created_at="created")
    assert raw.read() == (before, revision)


def test_account_creation_and_metadata_require_owner_namespace_account_and_revision(account_transactions):
    store, raw, original = account_transactions
    calls = [(store, 1, "default"), (store, 2, "other")]
    for namespace, owner in ((store.namespace, "different-owner"), (store.namespace + "-other", store.user_id)):
        other = PostgresLearnerTransactions(store.dsn, namespace, owner)
        with pytest.raises(StateConflict):
            other.read_account_view()
        calls.append((other, 2, "default"))
    for target, revision, account in calls:
        with pytest.raises(StateConflict):
            target.create_account(revision=revision, account=account, target="third",
                                  profile={"display_name": "Third", "email": "", "organization": ""}, created_at="created")
        with pytest.raises(StateConflict):
            target.update_account_metadata(revision=revision, account=account, changes={"tier": "pro"},
                                           action="fixture", updated_at="updated")
    assert raw.read() == (original, 2)


def test_invalid_account_proposals_cannot_write(account_transactions):
    store, raw, original = account_transactions
    creation = {"revision": 2, "account": "default", "target": "third",
                "profile": {"display_name": "Third", "email": "", "organization": ""}, "created_at": "created"}
    for change in (
        {"revision": None}, {"revision": True}, {"revision": 0}, {"revision": 2.0},
        {"target": "Bad/identity"}, {"target": []}, {"profile": None}, {"profile": {}},
        {"profile": {**creation["profile"], "display_name": "  "}},
        {"profile": {**creation["profile"], "email": []}},
        {"profile": {**creation["profile"], "tier": "enterprise"}},
        {"activate": 1}, {"created_at": ""}, {"created_at": None},
    ):
        with pytest.raises(ValueError):
            store.create_account(**{**creation, **change})
    metadata = {"revision": 2, "account": "default", "changes": {"tier": "pro"},
                "action": "fixture", "updated_at": "updated"}
    for change in (
        {"revision": None}, {"revision": True}, {"revision": 0}, {"changes": None}, {"changes": {}},
        {"changes": {"tier": []}}, {"changes": {"tier": "admin"}}, {"changes": {"developer_access": 1}},
        {"changes": {"profile": {}}}, {"changes": {"profile": {**creation["profile"], "email": []}}},
        {"changes": {"profile": {**creation["profile"], "user_id": "victim"}}},
        {"changes": {"user_id": "victim"}}, {"changes": {"account_sessions": {}}},
        {"action": ""}, {"action": None}, {"updated_at": ""}, {"updated_at": 1},
    ):
        with pytest.raises(ValueError):
            store.update_account_metadata(**{**metadata, **change})
    assert raw.read() == (original, 2)


@pytest.mark.parametrize("history", [None, {}, ["corrupt"]])
def test_corrupt_metadata_audit_cannot_be_overwritten(account_transactions, history):
    store, raw, original = account_transactions
    before = deepcopy(original)
    before["state"]["account_metadata_audit"] = history
    revision = raw.write(before, revision=2)
    with pytest.raises(StateUnavailable, match="audit"):
        store.update_account_metadata(revision=revision, account="default", changes={"tier": "pro"},
                                      action="fixture", updated_at="updated")
    assert raw.read() == (before, revision)


def test_metadata_audit_is_bounded_without_exposing_or_changing_retained_entries(account_transactions):
    store, raw, original = account_transactions
    before = deepcopy(original)
    history = [{"extension": index} for index in range(250)]
    before["state"]["account_metadata_audit"] = history
    revision = raw.write(before, revision=2)
    revision = store.update_account_metadata(revision=revision, account="default", changes={"tier": "pro"},
                                             action="fixture", updated_at="updated")
    after, _ = raw.read()
    assert len(after["state"]["account_metadata_audit"]) == 250
    assert after["state"]["account_metadata_audit"][:-1] == history[1:]
    assert "account_metadata_audit" not in store.read_account_view()[0]


@pytest.mark.parametrize("action", ["create", "metadata"])
def test_account_writes_roll_back_state_audit_and_cancellation_on_database_error(account_transactions, action):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    with pytest.raises(StateUnavailable):
        if action == "create":
            store.create_account(revision=2, account="default", target="third",
                                 profile={"display_name": "Third", "email": "", "organization": ""},
                                 created_at="invalid\x00value")
        else:
            store.update_account_metadata(revision=2, account="default", changes={"tier": "pro"},
                                          action="fixture", updated_at="invalid\x00value")
    assert raw.read() == (original, 2)
    assert not PostgresLearningControls(store.dsn, store.namespace, store.user_id).is_cancelled(operation)


def test_result_transaction_matches_local_model_and_commits_caches_together(account_transactions, tmp_path, monkeypatch):
    store, raw, original = account_transactions
    before = deepcopy(original)
    before["models"]["default"]["extension"] = {"retain": True}
    revision = raw.write(before, revision=2)
    operation = store.begin_operation(revision=revision, account="default", route="/fixture")
    monkeypatch.setattr(learner_model, "_now_iso", lambda: "2026-12-14T22:00:00+00:00")
    (tmp_path / "atlas_learner_model.json").write_text(json.dumps(before["models"]["default"]), encoding="utf-8")
    result = {"passed": True, "feedback": "Evidence"}
    lesson = {"title": "Evidence"}
    local = learner_model.update_learner_model(
        "workspace:default", lesson=lesson, result=result, topic="Evidence", storage_path=str(tmp_path))
    revision = store.record_learning_result(
        revision=revision, account="default", operation_id=operation, result=result, lesson=lesson,
        topic="Evidence", changes={"topic": "Evidence", "last_submission": result})
    after, actual_revision = raw.read()
    model = after["models"]["default"]
    assert model == local and revision == actual_revision == 4
    state, session = after["state"], after["state"]["account_sessions"]["default"]
    for field in ("last_submission", "topic", "learner_model", "learner_context", "learner_profile", "learner_storage"):
        assert state[field] == session[field]
    assert state["learner_model"] == model
    assert state["learner_profile"]["attempts"] == model["attempts"]
    assert state["learner_storage"] == learner_model.learner_storage_scope(store.user_id, "workspace:default")
    assert session["extension"] == before["state"]["account_sessions"]["default"]["extension"]
    assert state["account_sessions"]["other"] == before["state"]["account_sessions"]["other"]
    assert after["models"]["other"] == before["models"]["other"] and after["drafts"] == before["drafts"]


def test_adaptation_save_is_model_only_and_preserves_unknown_extensions(account_transactions):
    store, raw, original = account_transactions
    before = deepcopy(original)
    before["models"]["default"]["extension"] = {"retain": True}
    revision = raw.write(before, revision=2)
    operation = store.begin_operation(revision=revision, account="default", route="/fixture")
    model = deepcopy(before["models"]["default"])
    model["mastery"]["evidence"] = 0.8
    revision = store.save_adaptation(revision=revision, account="default", operation_id=operation, model=model)
    after, actual_revision = raw.read()
    assert revision == actual_revision == 4
    assert after["models"]["default"] == model
    assert after["state"] == before["state"] and after["drafts"] == before["drafts"]
    for replacement in ({}, {"retain": False}, {"retain": 1}):
        broken = deepcopy(model)
        if replacement:
            broken["extension"] = replacement
        else:
            broken.pop("extension")
        with pytest.raises(StateConflict):
            store.save_adaptation(revision=revision, account="default", operation_id=operation, model=broken)
    assert raw.read() == (after, revision)


@pytest.mark.parametrize("kind", ["adaptation", "result"])
@pytest.mark.parametrize("change", ["cancelled", "finished", "epoch", "pending", "unfenced"])
def test_model_writes_require_live_current_fenced_operation(account_transactions, kind, change):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    controls = PostgresLearningControls(store.dsn, store.namespace, store.user_id)
    revision = 2
    if change == "cancelled":
        controls.cancel(operation)
    elif change == "finished":
        controls.finish(operation, "finished")
    elif change == "unfenced":
        operation = controls.begin("/legacy-fixture", "default")
    else:
        newer = deepcopy(original)
        if change == "epoch":
            newer["state"]["learning_erasure_epoch"] = "changed"
        else:
            newer["state"]["learner_erasure"]["default"] = {"epoch": "c" * 32, "status": "pending"}
        revision = raw.write(newer, revision=revision)
    before = raw.read()
    with pytest.raises(StateConflict):
        if kind == "adaptation":
            store.save_adaptation(revision=revision, account="default", operation_id=operation,
                                  model=original["models"]["default"])
        else:
            store.record_learning_result(revision=revision, account="default", operation_id=operation,
                                         result={"passed": True}, changes={"topic": "Stale"})
    assert raw.read() == before


@pytest.mark.parametrize("kind", ["adaptation", "result"])
@pytest.mark.parametrize("damaged", [None, {"user_id": "workspace:other"}, {"user_id": "workspace:default", "mastery": []}])
def test_null_or_corrupt_saved_models_are_not_initialized_or_overwritten(account_transactions, kind, damaged):
    store, raw, original = account_transactions
    broken = deepcopy(original)
    broken["models"]["default"] = damaged
    revision = raw.write(broken, revision=2)
    operation = store.begin_operation(revision=revision, account="default", route="/fixture")
    with pytest.raises(StateUnavailable):
        if kind == "adaptation":
            store.save_adaptation(revision=revision, account="default", operation_id=operation,
                                  model=original["models"]["default"])
        else:
            store.record_learning_result(revision=revision, account="default", operation_id=operation,
                                         result={"passed": True}, changes={})
    assert raw.read() == (broken, revision)


def test_result_initializes_only_absent_model_without_touching_local_storage(account_transactions, monkeypatch):
    store, raw, original = account_transactions
    before = deepcopy(original)
    del before["models"]["default"]
    revision = raw.write(before, revision=2)
    operation = store.begin_operation(revision=revision, account="default", route="/fixture")

    def forbidden(*args, **kwargs):
        raise AssertionError("PostgreSQL model transactions must not use local model storage.")

    monkeypatch.setattr(learner_model, "load_learner_model", forbidden)
    monkeypatch.setattr(learner_model, "save_learner_model", forbidden)
    revision = store.record_learning_result(revision=revision, account="default", operation_id=operation,
                                           result={"passed": True}, changes={}, topic="Evidence")
    after, _ = raw.read()
    assert after["models"]["default"]["attempts"] == 1
    assert after["models"]["default"]["user_id"] == "workspace:default"
    assert after["models"]["default"]["mastery"]["evidence"] == pytest.approx(0.62)
    assert after["drafts"] == before["drafts"] and after["models"]["other"] == before["models"]["other"]
    assert revision == 4


def test_coverage_only_result_retains_mastery_confidence_and_pacing(account_transactions):
    store, raw, original = account_transactions
    before = deepcopy(original)
    model = before["models"]["default"]
    model.update(confidence={"evidence": 0.6}, onboarding={
        "experience_level": "advanced", "preferred_pacing": "gentle", "learning_style": "guided"})
    revision = raw.write(before, revision=2)
    operation = store.begin_operation(revision=revision, account="default", route="/fixture")
    store.record_learning_result(revision=revision, account="default", operation_id=operation,
                                 result={"passed": True, "mastery_evidence": False},
                                 changes={"topic": "Evidence"}, topic="Evidence")
    after, _ = raw.read()
    assert after["models"]["default"]["mastery"] == model["mastery"]
    assert after["models"]["default"]["confidence"] == model["confidence"]
    assert after["state"]["learner_context"]["preferred_pacing"] == "gentle"
    assert after["state"]["learner_context"]["starting_level"] == "advanced"
    assert after["state"]["learner_context"]["latest_mastery_delta"] == 0


def test_invalid_proposed_models_and_result_payloads_cannot_write(account_transactions):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    for model in (None, {"user_id": "workspace:other"},
                  {"user_id": "workspace:default", "mastery": {"x": float("inf")}},
                  {**original["models"]["default"], "extension": ("lossy",)}):
        with pytest.raises(ValueError):
            store.save_adaptation(revision=2, account="default", operation_id=operation, model=model)
    for change in (
        {"result": {}}, {"result": {"passed": "true"}}, {"result": {"passed": True, "mastery_evidence": 1}},
        {"changes": {"learner_model": {}}}, {"changes": {"topic": float("nan")}},
        {"metadata": {"error_fingerprint": []}}, {"metadata": []}, {"lesson": []}, {"topic": []},
    ):
        args = {"result": {"passed": True}, "changes": {}, **change}
        with pytest.raises(ValueError):
            store.record_learning_result(revision=2, account="default", operation_id=operation, **args)
    assert raw.read() == (original, 2)


@pytest.mark.parametrize("kind", ["adaptation", "result"])
def test_model_writes_are_owner_namespace_account_and_revision_scoped(account_transactions, kind):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    calls = [(store, 1, "default"), (store, 2, "other")]
    calls.extend((PostgresLearnerTransactions(store.dsn, namespace, owner), 2, "default")
                 for namespace, owner in ((store.namespace, "different-owner"),
                                          (store.namespace + "-other", store.user_id)))
    for target, revision, account in calls:
        with pytest.raises(StateConflict):
            if kind == "adaptation":
                model = {**original["models"]["default"], "user_id": f"workspace:{account}"}
                target.save_adaptation(revision=revision, account=account, operation_id=operation, model=model)
            else:
                target.record_learning_result(revision=revision, account=account, operation_id=operation,
                                              result={"passed": True}, changes={})
    assert raw.read() == (original, 2)


def test_result_database_failure_cannot_partially_save_models_or_caches(account_transactions):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    with pytest.raises(StateUnavailable):
        store.record_learning_result(revision=2, account="default", operation_id=operation,
                                     result={"passed": True}, changes={"topic": "invalid\x00value"})
    assert raw.read() == (original, 2)
    assert not PostgresLearningControls(store.dsn, store.namespace, store.user_id).is_cancelled(operation)


def test_competing_creation_and_metadata_update_have_one_complete_winner(account_transactions):
    store, raw, original = account_transactions

    def update(kind):
        try:
            if kind == "create":
                store.create_account(revision=2, account="default", target="third",
                                     profile={"display_name": "Third", "email": "", "organization": ""}, created_at="created")
            else:
                store.update_account_metadata(revision=2, account="default", changes={"tier": "pro"},
                                              action="fixture", updated_at="updated")
            return kind
        except StateConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(update, ("create", "metadata")))
    assert results.count(None) == 1
    after, revision = raw.read()
    assert revision == 3 and after["models"] == original["models"] and after["drafts"] == original["drafts"]
    if results[0]:
        assert after["state"]["active_account_id"] == "third"
        assert after["state"]["accounts"]["default"]["tier"] == "explorer"
        assert "account_metadata_audit" not in after["state"]
    else:
        assert after["state"]["active_account_id"] == "default"
        assert "third" not in after["state"]["accounts"]
        assert after["state"]["tier"] == after["state"]["accounts"]["default"]["tier"] == "pro"


def test_guarded_onboarding_matches_local_model_and_preserves_private_extensions(account_transactions, tmp_path, monkeypatch):
    store, raw, original = account_transactions
    before = deepcopy(original)
    before["models"]["default"]["extension"] = {"retain": True}
    revision = raw.write(before, revision=2)
    guard, read_revision = store.read_approval_guard(account="default")
    assert read_revision == revision
    monkeypatch.setattr(learner_model, "_now_iso", lambda: "2026-12-15T06:30:00+00:00")
    (tmp_path / "atlas_learner_model.json").write_text(json.dumps(before["models"]["default"]), encoding="utf-8")
    onboarding = {"experience_level": "advanced", "preferred_pacing": "gentle", "goals": ["Compare evidence"]}
    local = learner_model.set_onboarding_profile(
        user_id="workspace:default", onboarding=onboarding, storage_path=str(tmp_path))
    revision = store.update_onboarding(revision=revision, account="default", approval_guard=guard, onboarding=onboarding)
    after, actual_revision = raw.read()
    assert actual_revision == revision == 4 and after["models"]["default"] == local
    state, session = after["state"], after["state"]["account_sessions"]["default"]
    for key in ("learner_model", "learner_context", "learner_profile", "learner_storage"):
        assert state[key] == session[key]
    assert state["learner_context"]["starting_level"] == "advanced"
    assert state["learner_context"]["preferred_pacing"] == "gentle"
    assert after["drafts"] == before["drafts"] and after["models"]["other"] == before["models"]["other"]
    assert state["account_sessions"]["other"] == before["state"]["account_sessions"]["other"]
    assert session["extension"] == before["state"]["account_sessions"]["default"]["extension"]


@pytest.mark.parametrize("session_reset", [False, True])
def test_guarded_reset_commits_model_draft_epochs_and_cancellation(account_transactions, tmp_path, monkeypatch, session_reset):
    import api_server as api

    store, raw, original = account_transactions
    seeded = deepcopy(original)
    seeded["models"]["default"].update(
        onboarding={"experience_level": "advanced", "preferred_pacing": "challenge"},
        extension={"retain": True})
    if not session_reset:
        for key in ("current_exercise", "lesson_id", "workspace_epoch"):
            seeded["state"]["account_sessions"]["default"][key] = seeded["state"].pop(key)
    raw.write(seeded, revision=2)
    workspace, revision = store.read_workspace(account="default")
    saved, revision = write_draft(store, workspace, revision, lesson_response="Private draft")
    before, _ = raw.read()
    operation = store.begin_operation(revision=revision, account="default", route="/fixture")
    guard, _ = store.read_approval_guard(account="default")
    monkeypatch.setattr(learner_model, "_now_iso", lambda: "2026-12-15T06:30:00+00:00")
    (tmp_path / "atlas_learner_model.json").write_text(json.dumps(before["models"]["default"]), encoding="utf-8")
    monkeypatch.setattr(api, "_learner_storage_action", lambda action, *args, **kwargs: action(storage_path=str(tmp_path)))
    local = api._reset_learner_model_state("workspace:default", state={})
    expected_revision = revision + 1
    revision = store.reset_learner(revision=revision, account="default", approval_guard=guard,
                                   session_reset=session_reset, saved_at="reset-time")
    after, actual_revision = raw.read()
    assert revision == actual_revision == expected_revision and after["models"]["default"] == local
    state, session = after["state"], after["state"]["account_sessions"]["default"]
    assert state["learner_model"] == session["learner_model"] == local
    old_epoch = before["state"].get("workspace_epoch", before["state"]["account_sessions"]["default"].get("workspace_epoch"))
    assert state["workspace_epoch"] == session["workspace_epoch"] != old_epoch
    assert state["learning_reset_epoch"]
    assert "lesson_telemetry" not in state and "lesson_telemetry" not in session
    fresh, _ = store.read_workspace(account="default")
    assert fresh["revision"] == saved["revision"] + 1 and fresh["exercise_key"] != saved["exercise_key"]
    assert fresh["values"]["lesson_response"] != "Private draft"
    assert after["models"]["other"] == before["models"]["other"]
    assert state["account_sessions"]["other"] == before["state"]["account_sessions"]["other"]
    assert PostgresLearningControls(store.dsn, store.namespace, store.user_id).is_cancelled(operation)
    if session_reset:
        assert state["status"] == session["status"] == "reset"
    with pytest.raises(StateConflict):
        store.update_onboarding(revision=revision, account="default", approval_guard=guard, onboarding={})
    with pytest.raises(StateConflict):
        store.record_learning_result(revision=revision, account="default", operation_id=operation,
                                     result={"passed": True}, changes={})
    assert raw.read() == (after, revision)


@pytest.mark.parametrize("kind", ["adaptation", "learning"])
def test_confirmed_erasure_is_scoped_atomic_and_fences_old_work(account_transactions, kind):
    store, raw, _ = account_transactions
    workspace, revision = store.read_workspace(account="default")
    _, revision = write_draft(store, workspace, revision, lesson_response="Private draft")
    before, _ = raw.read()
    operation = store.begin_operation(revision=revision, account="default", route="/fixture")
    guard, _ = store.read_approval_guard(account="default")
    preview = getattr(store, f"preview_{kind}_erasure")(account="default")
    assert preview["revision"] == revision and "Private draft" not in repr(preview)
    phrase = "DELETE PRIVATE ADAPTATION" if kind == "adaptation" else "DELETE SAVED LEARNING"
    epoch, revision = getattr(store, f"confirm_{kind}_erasure")(
        revision=revision, account="default", confirmation=phrase, preview_token=preview["preview_token"])
    after, actual_revision = raw.read()
    state = after["state"]
    assert actual_revision == revision == 4 and len(epoch) == 32
    assert state["account_sessions"]["other"] == before["state"]["account_sessions"]["other"]
    assert after["models"]["other"] == before["models"]["other"]
    assert state["extension"] == before["state"]["extension"]
    if kind == "adaptation":
        assert "default" not in after["models"] and after["drafts"] == before["drafts"]
        assert state["learner_erasure"]["default"] == {"epoch": epoch, "status": "complete"}
        for key in ("learner_model", "learner_context", "learner_profile", "learner_storage"):
            assert key not in state and key not in state["account_sessions"]["default"]
        assert state["current_exercise"] == before["state"]["current_exercise"]
    else:
        assert "default" not in after["drafts"] and after["models"] == before["models"]
        assert state["learning_erasure_epoch"] == epoch and state["status"] == "no_session"
        assert "current_exercise" not in state and "current_exercise" not in state["account_sessions"]["default"]
        assert state["lesson_telemetry"] == before["state"]["lesson_telemetry"]
    assert PostgresLearningControls(store.dsn, store.namespace, store.user_id).is_cancelled(operation)
    with pytest.raises(StateConflict):
        store.update_onboarding(revision=revision, account="default", approval_guard=guard, onboarding={})
    with pytest.raises(StateConflict):
        store.record_learning_result(revision=revision, account="default", operation_id=operation,
                                     result={"passed": True}, changes={})
    assert raw.read() == (after, revision)


@pytest.mark.parametrize("change", ["switch", "metadata", "reset", "adaptation", "learning"])
def test_approval_guard_cannot_be_reused_with_new_revision_after_scoped_change(account_transactions, change):
    store, raw, _ = account_transactions
    guard, revision = store.read_approval_guard(account="default")
    if change == "switch":
        revision = store.switch_account(revision=revision, account="default", target="other")
        revision = store.switch_account(revision=revision, account="other", target="default")
    elif change == "metadata":
        revision = store.update_account_metadata(revision=revision, account="default", changes={"tier": "pro"},
                                                 action="fixture", updated_at="updated")
    elif change == "reset":
        revision = store.reset_learner(revision=revision, account="default", approval_guard=guard,
                                       session_reset=False, saved_at="reset")
    else:
        preview = getattr(store, f"preview_{change}_erasure")(account="default")
        phrase = "DELETE PRIVATE ADAPTATION" if change == "adaptation" else "DELETE SAVED LEARNING"
        _, revision = getattr(store, f"confirm_{change}_erasure")(
            revision=revision, account="default", confirmation=phrase, preview_token=preview["preview_token"])
    before = raw.read()
    with pytest.raises(StateConflict, match="approval"):
        store.update_onboarding(revision=revision, account="default", approval_guard=guard, onboarding={})
    with pytest.raises(StateConflict, match="approval"):
        store.reset_learner(revision=revision, account="default", approval_guard=guard, session_reset=True, saved_at="stale")
    assert raw.read() == before


def test_guarded_changes_reject_wrong_scope_and_invalid_proposals_without_writes(account_transactions):
    store, raw, original = account_transactions
    guard, revision = store.read_approval_guard(account="default")
    for bad in (None, {}, {**guard, "owner": "other-owner"}, {**guard, "namespace": "other"},
                {**guard, "account": "other"}):
        with pytest.raises(StateConflict):
            store.update_onboarding(revision=revision, account="default", approval_guard=bad, onboarding={})
        with pytest.raises(StateConflict):
            store.reset_learner(revision=revision, account="default", approval_guard=bad, session_reset=False, saved_at="reset")
    for payload in (None, [], {"experience_level": "unsupported"}, {"preferred_pacing": "advanced"},
                    {"goals": ("lossy",)}, {"extension": float("nan")}):
        with pytest.raises(ValueError):
            store.update_onboarding(revision=revision, account="default", approval_guard=guard, onboarding=payload)
    for options in ({"session_reset": 1, "saved_at": "reset"}, {"session_reset": True, "saved_at": ""}):
        with pytest.raises(ValueError):
            store.reset_learner(revision=revision, account="default", approval_guard=guard, **options)
    for namespace, owner in ((store.namespace, "different-owner"), (store.namespace + "-other", store.user_id)):
        other = PostgresLearnerTransactions(store.dsn, namespace, owner)
        with pytest.raises(StateConflict):
            other.read_approval_guard(account="default")
        with pytest.raises(StateConflict):
            other.update_onboarding(revision=revision, account="default", approval_guard=guard, onboarding={})
    assert raw.read() == (original, revision)


@pytest.mark.parametrize("kind", ["adaptation", "learning"])
def test_erasure_previews_require_exact_confirmation_scope_and_one_winner(account_transactions, kind):
    store, raw, original = account_transactions
    preview = getattr(store, f"preview_{kind}_erasure")(account="default")
    confirm = getattr(store, f"confirm_{kind}_erasure")
    phrase = "DELETE PRIVATE ADAPTATION" if kind == "adaptation" else "DELETE SAVED LEARNING"
    args = {"revision": 2, "account": "default", "confirmation": phrase, "preview_token": preview["preview_token"]}
    for value in ("", "DELETE", phrase + " "):
        with pytest.raises(ValueError):
            confirm(**{**args, "confirmation": value})
    for token in ("", None, "z" * 64):
        with pytest.raises(ValueError):
            confirm(**{**args, "preview_token": token})
    other_kind = "learning" if kind == "adaptation" else "adaptation"
    wrong_preview = getattr(store, f"preview_{other_kind}_erasure")(account="default")
    with pytest.raises(StateConflict):
        confirm(**{**args, "preview_token": wrong_preview["preview_token"]})
    other = PostgresLearnerTransactions(store.dsn, store.namespace, "different-owner")
    other._store.write(original, revision=0)
    other_revision = other._store.write(original, revision=1)
    with pytest.raises(StateConflict):
        getattr(other, f"confirm_{kind}_erasure")(**{**args, "revision": other_revision})
    assert raw.read() == (original, 2)
    changed = deepcopy(original)
    changed["state"]["extension"]["reviewed_change"] = True
    revision = raw.write(changed, revision=2)
    with pytest.raises(StateConflict):
        confirm(**{**args, "revision": revision})
    preview = getattr(store, f"preview_{kind}_erasure")(account="default")
    args.update(revision=revision, preview_token=preview["preview_token"])

    def erase(_):
        try:
            confirm(**args)
            return True
        except StateConflict:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(erase, range(2))) == [False, True]
    assert raw.read()[1] == revision + 1


def test_pending_erasure_extensions_and_corrupt_private_records_fail_closed(account_transactions):
    store, raw, original = account_transactions
    guard, _ = store.read_approval_guard(account="default")
    before = deepcopy(original)
    before["state"]["learner_erasure"]["default"] = {"epoch": "c" * 32, "status": "pending"}
    before["models"]["default"]["extension"] = {"private": "Do not expose"}
    revision = raw.write(before, revision=2)
    with pytest.raises(StateConflict):
        store.read_approval_guard(account="default")
    with pytest.raises(StateConflict):
        store.update_onboarding(revision=revision, account="default", approval_guard=guard, onboarding={})
    with pytest.raises(StateConflict):
        store.reset_learner(revision=revision, account="default", approval_guard=guard, session_reset=False, saved_at="reset")
    preview = store.preview_adaptation_erasure(account="default")
    assert preview["pending_deletion"] and not preview["deletion_available"]
    assert "Do not expose" not in repr(preview)
    with pytest.raises(StateConflict, match="extensions"):
        store.confirm_adaptation_erasure(revision=revision, account="default", confirmation="DELETE PRIVATE ADAPTATION",
                                         preview_token=preview["preview_token"])
    assert raw.read() == (before, revision)
    del before["models"]["default"]["extension"]
    revision = raw.write(before, revision=revision)
    preview = store.preview_adaptation_erasure(account="default")
    _, revision = store.confirm_adaptation_erasure(
        revision=revision, account="default", confirmation="DELETE PRIVATE ADAPTATION", preview_token=preview["preview_token"])
    assert raw.read()[0]["state"]["learner_erasure"]["default"]["status"] == "complete"
    fresh_guard, _ = store.read_approval_guard(account="default")
    fresh_operation = store.begin_operation(revision=revision, account="default", route="/fresh")
    revision = store.record_learning_result(revision=revision, account="default", operation_id=fresh_operation,
                                           result={"passed": True}, changes={})
    assert store.update_onboarding(revision=revision, account="default", approval_guard=fresh_guard, onboarding={}) == revision + 1


@pytest.mark.parametrize("damaged", [None, {"user_id": "workspace:other"}])
def test_guarded_model_changes_do_not_initialize_corrupt_saved_models(account_transactions, damaged):
    store, raw, original = account_transactions
    before = deepcopy(original)
    before["models"]["default"] = damaged
    revision = raw.write(before, revision=2)
    guard, _ = store.read_approval_guard(account="default")
    with pytest.raises(StateUnavailable):
        store.update_onboarding(revision=revision, account="default", approval_guard=guard, onboarding={})
    with pytest.raises(StateUnavailable):
        store.reset_learner(revision=revision, account="default", approval_guard=guard, session_reset=False, saved_at="reset")
    with pytest.raises(StateUnavailable):
        store.preview_adaptation_erasure(account="default")
    assert raw.read() == (before, revision)


@pytest.mark.parametrize("action", ["onboarding", "reset", "adaptation", "learning"])
def test_guarded_lifecycle_database_failure_rolls_back_everything(account_transactions, postgres, action):
    store, raw, original = account_transactions
    operation = store.begin_operation(revision=2, account="default", route="/fixture")
    guard, revision = store.read_approval_guard(account="default")
    preview = getattr(store, f"preview_{action}_erasure")(account="default") if action in ("adaptation", "learning") else None
    postgres("""
CREATE FUNCTION public.reject_lifecycle_write() RETURNS trigger LANGUAGE plpgsql
AS $$ BEGIN RAISE EXCEPTION 'fixture failure'; END $$;
CREATE TRIGGER reject_lifecycle_write BEFORE UPDATE ON public.mammoth_learner_bundles
FOR EACH ROW EXECUTE FUNCTION public.reject_lifecycle_write();
""")
    try:
        with pytest.raises(StateUnavailable):
            if action == "onboarding":
                store.update_onboarding(revision=revision, account="default", approval_guard=guard, onboarding={})
            elif action == "reset":
                store.reset_learner(revision=revision, account="default", approval_guard=guard,
                                    session_reset=True, saved_at="reset")
            else:
                phrase = "DELETE PRIVATE ADAPTATION" if action == "adaptation" else "DELETE SAVED LEARNING"
                getattr(store, f"confirm_{action}_erasure")(
                    revision=revision, account="default", confirmation=phrase, preview_token=preview["preview_token"])
        assert raw.read() == (original, revision)
        assert not PostgresLearningControls(store.dsn, store.namespace, store.user_id).is_cancelled(operation)
    finally:
        postgres("DROP TRIGGER reject_lifecycle_write ON public.mammoth_learner_bundles; "
                 "DROP FUNCTION public.reject_lifecycle_write();")


def test_approval_guard_requires_exact_json_epoch_types(account_transactions):
    store, raw, original = account_transactions
    before = deepcopy(original)
    before["state"]["learning_reset_epoch"] = 0
    revision = raw.write(before, revision=2)
    guard, _ = store.read_approval_guard(account="default")
    guard["fence"]["reset_epoch"] = False
    with pytest.raises(StateConflict):
        store.update_onboarding(revision=revision, account="default", approval_guard=guard, onboarding={})
    assert raw.read() == (before, revision)


@pytest.mark.parametrize("action", ["reset", "learning"])
def test_corrupt_saved_draft_blocks_reset_and_learning_deletion(account_transactions, action):
    store, raw, original = account_transactions
    before = deepcopy(original)
    before["drafts"]["default"] = None
    revision = raw.write(before, revision=2)
    guard, _ = store.read_approval_guard(account="default")
    with pytest.raises(StateUnavailable):
        if action == "reset":
            store.reset_learner(revision=revision, account="default", approval_guard=guard, session_reset=True, saved_at="reset")
        else:
            store.preview_learning_erasure(account="default")
    assert raw.read() == (before, revision)


def test_competing_result_and_draft_have_one_complete_winner(account_transactions):
    store, raw, original = account_transactions
    workspace, revision = store.read_workspace(account="default")
    operation = store.begin_operation(revision=revision, account="default", route="/fixture")

    def update(kind):
        try:
            if kind == "result":
                store.record_learning_result(revision=revision, account="default", operation_id=operation,
                                             result={"passed": True}, changes={"topic": "Completed"})
            else:
                write_draft(store, workspace, revision, lesson_response="Concurrent draft")
            return kind
        except StateConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(update, ("result", "draft")))
    assert results.count(None) == 1
    after, actual_revision = raw.read()
    assert actual_revision == revision + 1
    if results[0]:
        assert after["state"]["learner_model"] == after["models"]["default"]
        assert after["state"]["account_sessions"]["default"]["learner_model"] == after["models"]["default"]
        assert after["drafts"] == original["drafts"]
    else:
        assert after["models"] == original["models"] and after["state"] == original["state"]
