import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

import pytest
from test_postgres_run_store import postgres as postgres_fixture
from test_postgres_run_store import stores as run_stores_fixture

from mammoth_os.postgres import database
from mammoth_os.postgres_learner_bundle import PostgresLearnerBundle, migration_lock
from mammoth_os.shared_state import StateConflict, StateUnavailable

postgres = postgres_fixture
stores = run_stores_fixture
SCHEMA = Path(__file__).resolve().parents[1] / ".mammoth" / "supabase_learner_bundles.sql"


@pytest.fixture
def bundle_store(stores, postgres):
    base, _ = stores
    postgres(SCHEMA.read_text(encoding="utf-8"))
    return PostgresLearnerBundle(base.dsn, base.namespace, "Owner+Exact")


def sample_bundle():
    return {
        "state": {"active_account_id": "default",
                  "learner_erasure": {"other": {"status": "pending", "epoch": "retained"}},
                  "extension": {"preserve": True}},
        "drafts": {"default": {"revision": 3, "text": "Private draft", "extension": [1, 2]}},
        "models": {"default": {"user_id": "workspace:default", "mastery": {"x": 0.5},
                               "extension": {"preserve": True}}},
    }


def test_snapshot_is_atomic_exact_owner_scoped_and_revision_checked(bundle_store):
    bundle = sample_bundle()
    assert bundle_store.read() == ({"state": {}, "drafts": {}, "models": {}}, 0)
    assert bundle_store.write(bundle, revision=0) == 1
    assert bundle_store.read() == (bundle, 1)
    for owner in ("owner+exact", "owner-exact", "Other"):
        other = PostgresLearnerBundle(bundle_store.dsn, bundle_store.namespace, owner)
        assert other.read()[1] == 0
        with pytest.raises(StateConflict):
            other.write(bundle, revision=1)
    other_namespace = PostgresLearnerBundle(
        bundle_store.dsn, bundle_store.namespace + "-other", bundle_store.user_id)
    assert other_namespace.read()[1] == 0
    with pytest.raises(StateConflict):
        other_namespace.write(bundle, revision=1)
    stale, revision = bundle_store.read()
    erased = deepcopy(stale)
    erased["state"]["learning_erasure_epoch"] = "new"
    erased["drafts"] = {}
    erased["models"] = {}
    assert bundle_store.write(erased, revision=revision) == 2
    with pytest.raises(StateConflict):
        bundle_store.write(stale, revision=revision)
    with pytest.raises(StateConflict):
        bundle_store.write(stale, revision=0)
    assert bundle_store.read() == (erased, 2)


def test_competing_creates_and_updates_have_one_complete_winner(bundle_store):
    def attempt(revision, index):
        bundle = sample_bundle()
        for part in bundle.values():
            part["fixture_writer"] = index
        try:
            return bundle_store.write(bundle, revision=revision)
        except StateConflict:
            return None

    for revision in (0, 1):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda index, revision=revision: attempt(revision, index), range(12)))
        assert results.count(revision + 1) == 1
        assert results.count(None) == 11
        saved, actual_revision = bundle_store.read()
        assert actual_revision == revision + 1
        assert len({part["fixture_writer"] for part in saved.values()}) == 1


@pytest.mark.parametrize("invalid", [
    {}, {"state": [], "drafts": {}, "models": {}},
    {"state": {}, "drafts": {}, "models": {}, "extra": {}},
    {"state": {"nan": float("nan")}, "drafts": {}, "models": {}},
    {"state": {"infinity": float("inf")}, "drafts": {}, "models": {}},
    {"state": {1: "not a JSON key"}, "drafts": {}, "models": {}},
    {"state": {"tuple": (1, 2)}, "drafts": {}, "models": {}},
])
def test_invalid_bundles_never_replace_existing_snapshot(bundle_store, invalid):
    original = sample_bundle()
    bundle_store.write(original, revision=0)
    with pytest.raises(ValueError):
        bundle_store.write(invalid, revision=1)
    assert bundle_store.read() == (original, 1)


@pytest.mark.parametrize("owner", ["", " ", "anonymous", "local", "bad\x00owner", "a" * 257, None])
def test_owner_is_explicit_and_never_implicit(bundle_store, owner):
    with pytest.raises(ValueError):
        PostgresLearnerBundle(bundle_store.dsn, bundle_store.namespace, owner)


@pytest.mark.parametrize("revision", [True, -1, 1.5, "0"])
def test_invalid_revision_is_rejected(bundle_store, revision):
    with pytest.raises(ValueError):
        bundle_store.write(sample_bundle(), revision=revision)


def test_private_permissions_and_idempotent_schema(postgres, bundle_store):
    from psycopg.conninfo import make_conninfo

    bundle_store.write(sample_bundle(), revision=0)
    postgres(SCHEMA.read_text(encoding="utf-8"))
    assert bundle_store.read() == (sample_bundle(), 1)
    for role in ("anon", "authenticated"):
        for statement in (
            "SELECT * FROM public.mammoth_learner_bundles",
            "UPDATE public.mammoth_learner_bundles SET revision=revision+1",
        ):
            result = postgres(f"SET ROLE {role}; {statement}", check=False)
            assert result.returncode != 0 and "permission denied" in result.stderr
    service = PostgresLearnerBundle(
        make_conninfo(bundle_store.dsn, options="-c role=service_role"), bundle_store.namespace, "role-owner")
    assert service.write(sample_bundle(), revision=0) == 1
    assert service.write(sample_bundle(), revision=1) == 2
    assert service.read() == (sample_bundle(), 2)
    result = postgres("SET ROLE service_role; DELETE FROM public.mammoth_learner_bundles", check=False)
    assert result.returncode != 0 and "permission denied" in result.stderr


def test_database_failure_never_falls_back_to_an_empty_or_local_snapshot(bundle_store):
    from psycopg.conninfo import make_conninfo

    broken = PostgresLearnerBundle(
        make_conninfo(bundle_store.dsn, dbname="missing_" + uuid.uuid4().hex),
        bundle_store.namespace, bundle_store.user_id)
    with pytest.raises(StateUnavailable):
        broken.read()
    with pytest.raises(StateUnavailable):
        broken.write(sample_bundle(), revision=0)
    assert bundle_store.read()[1] == 0


def test_failed_database_write_preserves_previous_snapshot(bundle_store):
    original = sample_bundle()
    bundle_store.write(original, revision=0)
    invalid = deepcopy(original)
    invalid["state"]["value"] = "PostgreSQL does not accept a null \x00 character"
    with pytest.raises(StateUnavailable):
        bundle_store.write(invalid, revision=1)
    assert bundle_store.read() == (original, 1)


def test_unrepresentable_database_json_is_not_reset(postgres, bundle_store):
    bundle_store.write(sample_bundle(), revision=0)
    encoded = '{"value":' + "9" * 400 + ".1}"
    postgres(f"UPDATE public.mammoth_learner_bundles SET state='{encoded}'::jsonb "
             f"WHERE namespace='{bundle_store.namespace}'")
    with pytest.raises(StateUnavailable, match="invalid bundle"):
        bundle_store.read()
    assert postgres(f"SELECT revision FROM public.mammoth_learner_bundles "
                    f"WHERE namespace='{bundle_store.namespace}'") == "1"


@pytest.mark.parametrize("kind", ["bundle", "controls"])
def test_exclusive_namespace_lock_blocks_participating_writes(bundle_store, kind):
    from psycopg.conninfo import make_conninfo

    from mammoth_os.postgres_learning_controls import PostgresLearningControls

    application = "learner_fixture_" + uuid.uuid4().hex
    writer = PostgresLearnerBundle(
        make_conninfo(bundle_store.dsn, application_name=application),
        bundle_store.namespace, bundle_store.user_id)
    controls = PostgresLearningControls(writer.dsn, writer.namespace, writer.user_id)
    with database(bundle_store.dsn) as connection:
        connection.execute("BEGIN")
        connection.execute("SELECT pg_advisory_xact_lock(%s)", (migration_lock(bundle_store.namespace),))
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = (pool.submit(writer.write, sample_bundle(), revision=0) if kind == "bundle"
                      else pool.submit(controls.begin, "/fixture", "default"))
            try:
                deadline = time.monotonic() + 4
                waiting = False
                while time.monotonic() < deadline:
                    connection.execute("SELECT pg_stat_clear_snapshot()")
                    waiting = connection.execute(
                        "SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE application_name=%s "
                        "AND wait_event='advisory')", (application,),
                    ).fetchone()[0]
                    if waiting:
                        break
                    time.sleep(0.05)
                assert waiting and not future.done()
            finally:
                connection.execute("COMMIT")
            result = future.result(timeout=10)
            if kind == "bundle":
                assert result == 1
            else:
                assert controls.snapshot()["admitted_requests"] == 1
    assert bundle_store.read() == ((sample_bundle(), 1) if kind == "bundle"
                                   else ({"state": {}, "drafts": {}, "models": {}}, 0))
