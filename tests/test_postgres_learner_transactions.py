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
