"""Unwired revision-bound learner drafts and workspace account transitions."""

import json
import re
import uuid
from copy import deepcopy

from .learning_workspace import (
    ACCOUNT_SESSION_FIELDS,
    LEARNER_CACHE_FIELDS,
    WorkspaceStorageError,
    validate_workspace_record,
    validate_workspace_values,
    workspace_content_key,
    workspace_snapshot,
)
from .postgres_learner_bundle import PostgresLearnerBundle, _validate_bundle
from .shared_state import StateConflict, StateUnavailable


def _valid_account_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value) is not None


def _active_account(state):
    active = state.get("active_account_id")
    if active is None:
        active = state.get("current_account_id")
    if active is None:
        active = "default"
    if not _valid_account_id(active):
        raise StateUnavailable("Saved learner account identity is invalid; no change was confirmed.")
    return active


class PostgresLearnerTransactions:
    """Scoped draft and account operations, not a runtime storage backend."""

    def __init__(self, dsn, namespace, user_id):
        self._store = PostgresLearnerBundle(dsn, namespace, user_id)
        self.dsn, self.namespace, self.user_id = self._store.dsn, self._store.namespace, self._store.user_id

    def _transaction(self):
        return self._store._transaction()

    def _locked_owner_snapshot(self, connection, revision=None):
        if revision is not None and (type(revision) is not int or revision < 1):
            raise ValueError("A positive learner bundle revision is required.")
        row = connection.execute(
            "SELECT state,drafts,models,revision FROM public.mammoth_learner_bundles "
            "WHERE namespace=%s AND user_id=%s FOR UPDATE",
            (self.namespace, self.user_id),
        ).fetchone()
        if row is None or revision is not None and row[3] != revision:
            raise StateConflict("Saved learner data changed; reload without replaying work.")
        bundle = {"state": row[0], "drafts": row[1], "models": row[2]}
        try:
            _validate_bundle(bundle)
        except ValueError as exc:
            raise StateUnavailable("Saved learner data is invalid; no change was confirmed.") from exc
        return bundle, row[3]

    def _locked_snapshot(self, connection, account, revision=None):
        bundle, revision = self._locked_owner_snapshot(connection, revision)
        active = _active_account(bundle["state"])
        if not isinstance(account, str) or active != account:
            raise StateConflict("The active learner account changed; reload before retrying.")
        return bundle, revision

    def _account_collections(self, state, account):
        accounts, sessions = state.get("accounts"), state.get("account_sessions")
        if (not isinstance(accounts, dict) or not isinstance(sessions, dict)
                or any(not _valid_account_id(key) for key in (*accounts, *sessions))
                or any(not isinstance(value, dict) for value in (*accounts.values(), *sessions.values()))
                or account not in accounts):
            raise StateUnavailable("Saved account collections are invalid; no change was confirmed.")
        for value in accounts.values():
            profile = value.get("profile")
            if (not isinstance(profile, dict)
                    or any(key in profile and not isinstance(profile[key], str)
                           for key in ("display_name", "email", "organization"))
                    or not isinstance(value.get("tier"), str)
                    or value["tier"] not in {"explorer", "pro", "enterprise"}
                    or type(value.get("developer_access")) is not bool
                    or any(value.get(key) is not None and not isinstance(value[key], str)
                           for key in ("profile_updated_at", "tier_updated_at", "developer_access_updated_at"))):
                raise StateUnavailable("Saved account profile is invalid; no change was confirmed.")
        return accounts, sessions

    def read_active_account(self):
        """Return only the current workspace account ID and owner revision."""
        with self._transaction() as connection:
            bundle, revision = self._locked_owner_snapshot(connection)
            account = _active_account(bundle["state"])
            self._account_collections(bundle["state"], account)
            return account, revision

    def _locked_account_state(self, connection, account, revision):
        if type(revision) is not int or revision < 1:
            raise ValueError("A positive learner bundle revision is required.")
        bundle, _ = self._locked_snapshot(connection, account, revision)
        return bundle["state"]

    def _save_account_state_locked(self, connection, state, revision):
        row = connection.execute(
            "UPDATE public.mammoth_learner_bundles SET state=%s::jsonb,revision=revision+1 "
            "WHERE namespace=%s AND user_id=%s AND revision=%s RETURNING revision",
            (json.dumps(state, ensure_ascii=True, allow_nan=False),
             self.namespace, self.user_id, revision),
        ).fetchone()
        if row is None:
            raise StateConflict("Saved learner data changed; no account change was confirmed.")
        return row[0]

    def _switch_account_state(self, state, account, target, *, preserve_departing=True):
        accounts, sessions = self._account_collections(state, account)
        if target not in accounts:
            raise StateConflict("The requested account is unavailable; reload before switching.")
        if target == account:
            return False
        fields = (*ACCOUNT_SESSION_FIELDS, "lesson_telemetry", "curriculum_library")
        if preserve_departing:
            previous = sessions.setdefault(account, {})
            for key in fields:
                if key in state:
                    previous[key] = deepcopy(state[key])
        for key in fields:
            state.pop(key, None)
        for key, value in sessions.get(target, {}).items():
            if key in fields and key not in LEARNER_CACHE_FIELDS:
                state[key] = deepcopy(value)
        destination = accounts[target]
        state["active_account_id"] = target
        state["user_id"] = f"workspace:{target}"
        state["account_profile"] = deepcopy(destination["profile"])
        state["tier"] = destination["tier"]
        state["developer_access"] = destination["developer_access"]
        for field in ("profile_updated_at", "tier_updated_at", "developer_access_updated_at"):
            name = "account_profile_updated_at" if field == "profile_updated_at" else field
            state[name] = destination.get(field)
        state["learning_account_epoch"] = uuid.uuid4().hex
        return True

    def switch_account(self, *, revision, account, target):
        if not _valid_account_id(target):
            raise ValueError("A canonical target account ID is required.")
        with self._transaction() as connection:
            state = self._locked_account_state(connection, account, revision)
            if not self._switch_account_state(state, account, target):
                return revision
            state["account_collections_epoch"] = uuid.uuid4().hex
            return self._save_account_state_locked(connection, state, revision)

    def delete_account(self, *, revision, account, target, deleted_at):
        """Remove account metadata/session only; retain private drafts, models and fences."""
        if not _valid_account_id(target):
            raise ValueError("A canonical target account ID is required.")
        if not isinstance(deleted_at, str) or not deleted_at:
            raise ValueError("A deletion timestamp is required.")
        with self._transaction() as connection:
            state = self._locked_account_state(connection, account, revision)
            accounts, sessions = self._account_collections(state, account)
            if target not in accounts:
                raise StateConflict("The requested account is unavailable; reload before deleting.")
            if len(accounts) <= 1:
                raise StateConflict("At least one workspace account must remain.")
            if target == account:
                replacement = min(key for key in accounts if key != target)
                self._switch_account_state(state, account, replacement, preserve_departing=False)
            del accounts[target]
            sessions.pop(target, None)
            state["updated_at"] = deleted_at
            state["account_collections_epoch"] = uuid.uuid4().hex
            return self._save_account_state_locked(connection, state, revision)

    def _active_workspace_state(self, bundle, account):
        state = bundle["state"]
        sessions = state.get("account_sessions", {})
        if not isinstance(sessions, dict) or not isinstance(sessions.get(account, {}), dict):
            raise StateUnavailable("Saved account sessions are invalid; no draft was changed.")
        session = sessions.get(account, {})
        state = {**state, "active_account_id": account}
        for key in ("workspace_epoch", "lesson_id", "current_exercise"):
            if key not in state and key in session:
                state[key] = session[key]
        return state

    def _workspace_snapshot(self, bundle, account):
        saved = bundle["drafts"].get(account)
        try:
            if account in bundle["drafts"]:
                validate_workspace_record(saved)
        except WorkspaceStorageError as exc:
            raise StateUnavailable("Saved workspace is invalid; no draft was changed.") from exc
        state = self._active_workspace_state(bundle, account)
        try:
            if state.get("current_exercise") is not None and not isinstance(state["current_exercise"], dict):
                raise ValueError("Invalid exercise.")
            snapshot = workspace_snapshot(state, saved)
            validate_workspace_values(snapshot["values"])
        except (TypeError, AttributeError, ValueError) as exc:
            raise StateUnavailable("Saved exercise is invalid; no draft was changed.") from exc
        return snapshot

    def read_workspace(self, *, account, revision=None):
        with self._transaction() as connection:
            bundle, revision = self._locked_snapshot(connection, account, revision)
            return self._workspace_snapshot(bundle, account), revision

    def _save_draft_locked(self, connection, bundle, revision):
        row = connection.execute(
            "UPDATE public.mammoth_learner_bundles SET drafts=%s::jsonb,revision=revision+1 "
            "WHERE namespace=%s AND user_id=%s AND revision=%s RETURNING revision",
            (json.dumps(bundle["drafts"], ensure_ascii=True, allow_nan=False),
             self.namespace, self.user_id, revision),
        ).fetchone()
        if row is None:
            raise StateConflict("Saved learner data changed; no draft update was confirmed.")
        return row[0]

    def save_draft(self, *, revision, account, exercise_key, draft_revision, values, saved_at):
        validate_workspace_values(values)
        return self._write_draft(revision=revision, account=account, exercise_key=exercise_key,
                                 draft_revision=draft_revision, values=values, saved_at=saved_at)

    def clear_draft(self, *, revision, account, exercise_key, draft_revision, saved_at):
        return self._write_draft(revision=revision, account=account, exercise_key=exercise_key,
                                 draft_revision=draft_revision, values=None, saved_at=saved_at)

    def _write_draft(self, *, revision, account, exercise_key, draft_revision, values, saved_at):
        if type(revision) is not int or revision < 1:
            raise ValueError("A positive learner bundle revision is required.")
        if type(draft_revision) is not int or draft_revision < 0:
            raise ValueError("A nonnegative draft revision is required.")
        if not isinstance(saved_at, str) or not saved_at:
            raise ValueError("A saved timestamp is required.")
        with self._transaction() as connection:
            bundle, _ = self._locked_snapshot(connection, account, revision)
            current = self._workspace_snapshot(bundle, account)
            if exercise_key != current["exercise_key"] or draft_revision != current["revision"]:
                raise StateConflict("The exercise or draft changed; reload before changing the draft.")
            state = self._active_workspace_state(bundle, account)
            previous = bundle["drafts"].get(account, {})
            if values is None:
                previous = {}
                values = self._workspace_snapshot({**bundle, "drafts": {}}, account)["values"]
            record = {**previous, "exercise_key": workspace_content_key(state),
                      "revision": current["revision"] + 1, "values": values, "saved_at": saved_at}
            bundle["drafts"][account] = record
            new_revision = self._save_draft_locked(connection, bundle, revision)
        return workspace_snapshot(state, record), new_revision
