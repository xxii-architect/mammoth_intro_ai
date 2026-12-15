from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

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

from mammoth_os.learning_workspace import workspace_snapshot
from mammoth_os.postgres_learner_transactions import PostgresLearnerTransactions
from mammoth_os.shared_state import StateConflict, StateUnavailable

bundle_store = bundle_store_fixture
postgres = postgres_fixture
stores = run_stores_fixture


@pytest.fixture
def transactions(bundle_store):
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
])
def test_corrupt_account_state_is_not_normalized_or_partially_changed(account_transactions, changes):
    store, raw, original = account_transactions
    broken = deepcopy(original)
    broken["state"].update(changes)
    revision = raw.write(broken, revision=2)
    for action in (
        store.read_active_account,
        lambda: store.switch_account(revision=revision, account=broken["state"]["active_account_id"], target="other"),
        lambda: store.delete_account(revision=revision, account=broken["state"]["active_account_id"],
                                     target="other", deleted_at="deleted"),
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
