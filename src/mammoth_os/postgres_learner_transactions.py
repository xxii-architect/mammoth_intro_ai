"""Unwired revision-bound learner draft transactions; never submit or assess work."""

import json
import re

from .learning_workspace import (
    WorkspaceStorageError,
    validate_workspace_record,
    validate_workspace_values,
    workspace_content_key,
    workspace_snapshot,
)
from .postgres_learner_bundle import PostgresLearnerBundle, _validate_bundle
from .shared_state import StateConflict, StateUnavailable


class PostgresLearnerTransactions:
    """Active-account draft operations only, not a runtime storage backend."""

    def __init__(self, dsn, namespace, user_id):
        self._store = PostgresLearnerBundle(dsn, namespace, user_id)
        self.dsn, self.namespace, self.user_id = self._store.dsn, self._store.namespace, self._store.user_id

    def _transaction(self):
        return self._store._transaction()

    def _locked_snapshot(self, connection, account, revision=None):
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
            raise StateUnavailable("Saved learner data is invalid; no draft was changed.") from exc
        state = bundle["state"]
        active = state.get("active_account_id") or state.get("current_account_id") or "default"
        if not isinstance(active, str) or re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", active) is None:
            raise StateUnavailable("Saved learner account identity is invalid; no draft was changed.")
        if not isinstance(account, str) or active != account:
            raise StateConflict("The active learner account changed; reload before retrying.")
        return bundle, row[3]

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
