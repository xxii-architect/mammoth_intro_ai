"""Unwired revision-bound learner drafts, accounts, results and approvals."""

import hashlib
import hmac
import json
import re
import uuid
from copy import deepcopy

from . import learner_model
from .learning_workspace import (
    ACCOUNT_SESSION_FIELDS,
    ERASABLE_LEARNING_FIELDS,
    LEARNER_CACHE_FIELDS,
    LEARNER_ERASURE_EXCLUDES,
    LEARNING_ERASURE_EXCLUDES,
    WorkspaceStorageError,
    validate_learner_erasure_records,
    validate_workspace_record,
    validate_workspace_values,
    workspace_content_key,
    workspace_snapshot,
)
from .postgres_learner_bundle import PostgresLearnerBundle, _validate_bundle
from .postgres_learning_controls import PostgresLearningControls
from .shared_state import StateConflict, StateUnavailable

_LEARNING_SESSION_FIELDS = frozenset(ERASABLE_LEARNING_FIELDS) - {"learner_profile"} | {
    "lesson_telemetry", "status",
}
_PROFILE_FIELDS = ("display_name", "email", "organization")
_CONFIRMATIONS = {"adaptation": "DELETE PRIVATE ADAPTATION", "learning": "DELETE SAVED LEARNING"}
_LEARNER_APPROVAL_TARGETS = {
    "atlas_onboard_update": "atlas/onboarding",
    "atlas_learner_reset": "atlas/learner",
    "atlas_session_reset": "atlas/session",
}
_LEARNER_APPROVAL_LIMIT = 400


def _erasure_records(state):
    try:
        return validate_learner_erasure_records(state)
    except WorkspaceStorageError as exc:
        raise StateUnavailable("Saved learner erasure fences are invalid; no operation change was confirmed.") from exc


def _operation_fence(state, account):
    erasure = _erasure_records(state).get(account)
    if erasure and erasure["status"] == "pending":
        raise StateConflict("Private adaptation deletion is pending; no learning operation change was confirmed.")
    return {
        "account_epoch": state.get("learning_account_epoch"),
        "account_collections_epoch": state.get("account_collections_epoch"),
        "learning_erasure_epoch": state.get("learning_erasure_epoch"),
        "adaptation_erasure": erasure,
        "reset_epoch": state.get("learning_reset_epoch"),
    }


def _valid_account_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value) is not None


def _valid_profile(value):
    return (isinstance(value, dict) and set(value) == set(_PROFILE_FIELDS)
            and all(isinstance(item, str) for item in value.values()))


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
    """Scoped draft, account and learning operations; not a runtime storage backend."""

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
                           for key in _PROFILE_FIELDS)
                    or not isinstance(value.get("tier"), str)
                    or value["tier"] not in {"explorer", "pro", "enterprise"}
                    or type(value.get("developer_access")) is not bool
                    or any(value.get(key) is not None and not isinstance(value[key], str)
                           for key in ("created_at", "updated_at", "profile_updated_at",
                                       "tier_updated_at", "developer_access_updated_at"))):
                raise StateUnavailable("Saved account profile is invalid; no change was confirmed.")
        return accounts, sessions

    def read_active_account(self):
        """Return only the current workspace account ID and owner revision."""
        with self._transaction() as connection:
            bundle, revision = self._locked_owner_snapshot(connection)
            account = _active_account(bundle["state"])
            self._account_collections(bundle["state"], account)
            return account, revision

    def _account_view(self, state):
        account = _active_account(state)
        accounts, _ = self._account_collections(state, account)
        visible = {}
        for identity, value in accounts.items():
            visible[identity] = {
                "profile": {key: value["profile"].get(key, "") for key in _PROFILE_FIELDS},
                "tier": value["tier"], "developer_access": value["developer_access"],
                **{key: value.get(key) for key in
                   ("created_at", "updated_at", "profile_updated_at",
                    "tier_updated_at", "developer_access_updated_at")},
            }
        return {"active_account_id": account, "accounts": visible, "account_sessions": {}}

    def read_account_view(self):
        """Return allowlisted workspace metadata, never learner sessions or models."""
        with self._transaction() as connection:
            bundle, revision = self._locked_owner_snapshot(connection)
            return self._account_view(bundle["state"]), revision

    def update_account_metadata(self, *, revision, account, changes, action, updated_at):
        if (not isinstance(changes, dict) or not changes
                or not set(changes).issubset({"profile", "tier", "developer_access"})
                or "profile" in changes and not _valid_profile(changes["profile"])
                or "tier" in changes and (not isinstance(changes["tier"], str)
                                          or changes["tier"] not in {"explorer", "pro", "enterprise"})
                or "developer_access" in changes and type(changes["developer_access"]) is not bool
                or not isinstance(action, str) or not action.strip()
                or not isinstance(updated_at, str) or not updated_at):
            raise ValueError("Supported account metadata, an audit action and a timestamp are required.")
        with self._transaction() as connection:
            state = self._locked_account_state(connection, account, revision)
            accounts, _ = self._account_collections(state, account)
            current = accounts[account]
            audit = state.setdefault("account_metadata_audit", [])
            if not isinstance(audit, list) or any(not isinstance(item, dict) for item in audit):
                raise StateUnavailable("Saved account metadata audit is invalid; no change was confirmed.")
            for key, value in changes.items():
                if key == "profile":
                    value = {**current["profile"], **value}
                current[key] = deepcopy(value)
                current[key + "_updated_at"] = updated_at
                root_key = "account_profile" if key == "profile" else key
                state[root_key] = deepcopy(value)
                state[root_key + "_updated_at"] = updated_at
            current["updated_at"] = state["updated_at"] = updated_at
            audit.append({"account_id": account, "action": action,
                          "fields": sorted(changes), "timestamp": updated_at})
            state["account_metadata_audit"] = audit[-250:]
            state["account_collections_epoch"] = uuid.uuid4().hex
            return self._save_account_state_locked(connection, state, revision)

    def create_account(self, *, revision, account, target, profile, created_at, activate=True):
        if not _valid_account_id(target):
            raise ValueError("A canonical target account ID is required.")
        if (type(revision) is not int or revision < 1
                or not _valid_profile(profile) or not profile["display_name"].strip()
                or not isinstance(created_at, str) or not created_at or type(activate) is not bool):
            raise ValueError("A positive revision, complete profile, timestamp and boolean activation are required.")
        with self._transaction() as connection:
            bundle, _ = self._locked_snapshot(connection, account, revision)
            state = bundle["state"]
            accounts, sessions = self._account_collections(state, account)
            try:
                erasures = validate_learner_erasure_records(state)
            except WorkspaceStorageError as exc:
                raise StateUnavailable("Saved learner erasure fences are invalid; no account was created.") from exc
            if any(target in collection for collection in
                   (accounts, sessions, bundle["drafts"], bundle["models"], erasures)):
                raise StateConflict("This account identity already exists or retains private data; review before reuse.")
            accounts[target] = {
                "profile": deepcopy(profile), "tier": "explorer", "developer_access": False,
                "created_at": created_at, "updated_at": created_at, "profile_updated_at": created_at,
            }
            sessions[target] = {"status": "no_session", "updated_at": created_at}
            if activate:
                self._switch_account_state(state, account, target)
                self._cancel_account(connection, account)
            state["updated_at"] = created_at
            state["account_collections_epoch"] = uuid.uuid4().hex
            return self._save_account_state_locked(connection, state, revision)

    def _locked_bundle(self, connection, account, revision):
        if type(revision) is not int or revision < 1:
            raise ValueError("A positive learner bundle revision is required.")
        bundle, _ = self._locked_snapshot(connection, account, revision)
        return bundle

    def _locked_account_state(self, connection, account, revision):
        return self._locked_bundle(connection, account, revision)["state"]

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
            self._cancel_account(connection, account)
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
            self._cancel_account(connection, target)
            del accounts[target]
            sessions.pop(target, None)
            state["updated_at"] = deleted_at
            state["account_collections_epoch"] = uuid.uuid4().hex
            return self._save_account_state_locked(connection, state, revision)

    def _cancel_account(self, connection, account):
        connection.execute(
            "UPDATE public.mammoth_learning_operations SET status='cancellation_requested' "
            "WHERE namespace=%s AND user_id=%s AND account_id=%s AND status='running'",
            (self.namespace, self.user_id, account),
        )

    def begin_operation(self, *, revision, account, route):
        if not isinstance(route, str) or not route:
            raise ValueError("A learning operation route is required.")
        with self._transaction() as connection:
            state = self._locked_account_state(connection, account, revision)
            self._session_fields(state, account)
            fence = _operation_fence(state, account)
            controls = PostgresLearningControls(self.dsn, self.namespace, self.user_id)
            identity = controls._begin_in_transaction(connection, route, account)
            connection.execute(
                "INSERT INTO public.mammoth_learner_operation_fences(namespace,user_id,operation_id,fence) "
                "VALUES(%s,%s,%s,%s::jsonb)",
                (self.namespace, self.user_id, identity, json.dumps(fence, ensure_ascii=True, allow_nan=False)),
            )
            return identity

    def _require_live_operation(self, connection, state, account, operation_id):
        if not isinstance(operation_id, str) or not operation_id:
            raise ValueError("A tracked learner operation is required.")
        fence = _operation_fence(state, account)
        operation = connection.execute(
            "SELECT o.status,o.account_id,o.finished_at,f.fence FROM public.mammoth_learning_operations o "
            "LEFT JOIN public.mammoth_learner_operation_fences f "
            "ON f.namespace=o.namespace AND f.user_id=o.user_id AND f.operation_id=o.id "
            "WHERE o.namespace=%s AND o.user_id=%s AND o.id=%s FOR UPDATE OF o",
            (self.namespace, self.user_id, operation_id),
        ).fetchone()
        if (operation is None or operation[0] != "running" or operation[1] != account
                or operation[2] is not None or operation[3] != fence):
            raise StateConflict("The learner operation is missing, cancelled, finished, stale or belongs to another account.")

    def _session_fields(self, state, account):
        sessions = state.get("account_sessions", {})
        if (not isinstance(sessions, dict)
                or any(not _valid_account_id(key) or not isinstance(value, dict) for key, value in sessions.items())):
            raise StateUnavailable("Saved account sessions are invalid; no learning state change was confirmed.")
        session = sessions.get(account, {})
        return {key: state.get(key, session.get(key))
                for key in _LEARNING_SESSION_FIELDS if key in state or key in session}

    def read_learning_session(self, *, account, revision=None):
        with self._transaction() as connection:
            bundle, revision = self._locked_snapshot(connection, account, revision)
            return self._session_fields(bundle["state"], account), revision

    def update_learning_session(self, *, revision, account, operation_id, changes, remove=()):
        if (not isinstance(changes, dict) or not isinstance(remove, (list, tuple))
                or any(not isinstance(key, str) for key in changes)
                or any(not isinstance(key, str) for key in remove)
                or len(set(remove)) != len(remove)
                or not set(changes).issubset(_LEARNING_SESSION_FIELDS)
                or not set(remove).issubset(_LEARNING_SESSION_FIELDS)
                or set(changes).intersection(remove) or not changes and not remove):
            raise ValueError("Only supported, non-overlapping learning session fields may be changed.")
        changes = json.loads(_validate_bundle({"state": changes, "drafts": {}, "models": {}}))["state"]
        with self._transaction() as connection:
            state = self._locked_account_state(connection, account, revision)
            self._session_fields(state, account)
            self._require_live_operation(connection, state, account, operation_id)
            session = state.setdefault("account_sessions", {}).setdefault(account, {})
            for key in remove:
                state.pop(key, None)
                session.pop(key, None)
            for key, value in changes.items():
                state[key] = value
                session[key] = value
            new_revision = self._save_account_state_locked(connection, state, revision)
            return self._session_fields(state, account), new_revision

    def _saved_model(self, bundle, account):
        if account not in bundle["models"]:
            return None
        previous = bundle["models"][account]
        try:
            learner_model.validate_saved_learner_model(previous, f"workspace:{account}")
        except learner_model.LearnerStorageError as exc:
            raise StateUnavailable("Saved private adaptation is invalid; no model was overwritten.") from exc
        return previous

    def save_adaptation(self, *, revision, account, operation_id, model):
        try:
            learner_model.validate_saved_learner_model(model, f"workspace:{account}")
        except learner_model.LearnerStorageError as exc:
            raise ValueError("The proposed private adaptation is invalid.") from exc
        model = json.loads(_validate_bundle({"state": {}, "drafts": {}, "models": {account: model}}))["models"][account]
        with self._transaction() as connection:
            bundle = self._locked_bundle(connection, account, revision)
            self._require_live_operation(connection, bundle["state"], account, operation_id)
            previous = self._saved_model(bundle, account)
            if previous is not None:
                extensions = set(previous) - set(learner_model.DEFAULT_LEARNER_MODEL)
                if any(
                    key not in model
                    or json.dumps(model[key], sort_keys=True, allow_nan=False)
                    != json.dumps(previous[key], sort_keys=True, allow_nan=False)
                    for key in extensions
                ):
                    raise StateConflict("Unknown model extensions require review before modification.")
            bundle["models"][account] = model
            row = connection.execute(
                "UPDATE public.mammoth_learner_bundles SET models=%s::jsonb,revision=revision+1 "
                "WHERE namespace=%s AND user_id=%s AND revision=%s RETURNING revision",
                (json.dumps(bundle["models"], ensure_ascii=True, allow_nan=False),
                 self.namespace, self.user_id, revision),
            ).fetchone()
            if row is None:
                raise StateConflict("Saved learner data changed; no adaptation update was confirmed.")
            return row[0]

    def _store_model_caches(self, bundle, account, model, topic):
        state = bundle["state"]
        session = state.setdefault("account_sessions", {}).setdefault(account, {})
        context = learner_model.build_learner_context(model, topic=topic)
        caches = {
            "learner_model": model, "learner_context": context,
            "learner_storage": learner_model.learner_storage_scope(self.user_id, f"workspace:{account}"),
            "learner_profile": {
                "streak": context["streak"], "attempts": context["attempts"],
                "recommended_difficulty": context["recommended_difficulty"],
                "preferred_pacing": context["preferred_pacing"],
            },
        }
        for key, value in caches.items():
            state[key] = deepcopy(value)
            session[key] = deepcopy(value)
        bundle["models"][account] = model

    def record_learning_result(self, *, revision, account, operation_id, result,
                               changes, lesson=None, exercise=None, topic=None, metadata=None):
        if (not isinstance(result, dict) or type(result.get("passed")) is not bool
                or "mastery_evidence" in result and type(result["mastery_evidence"]) is not bool
                or not isinstance(changes, dict) or not set(changes).issubset(_LEARNING_SESSION_FIELDS)
                or any(value is not None and not isinstance(value, dict) for value in (lesson, exercise, metadata))
                or topic is not None and not isinstance(topic, str)
                or metadata is not None and metadata.get("error_fingerprint") is not None
                and not isinstance(metadata["error_fingerprint"], str)):
            raise ValueError("An assessed boolean outcome and supported learning session changes are required.")
        payload = {"result": result, "changes": changes, "lesson": lesson, "exercise": exercise,
                   "topic": topic, "metadata": metadata}
        payload = json.loads(_validate_bundle({"state": payload, "drafts": {}, "models": {}}))["state"]
        with self._transaction() as connection:
            bundle = self._locked_bundle(connection, account, revision)
            state = bundle["state"]
            self._session_fields(state, account)
            self._require_live_operation(connection, state, account, operation_id)
            model = learner_model._ensure_model_shape(deepcopy(self._saved_model(bundle, account)), f"workspace:{account}")
            learner_model._apply_learning_result(
                model, lesson=payload["lesson"], exercise=payload["exercise"],
                result=payload["result"], topic=payload["topic"], metadata=payload["metadata"])
            model["last_updated"] = learner_model._now_iso()
            learner_model.validate_saved_learner_model(model, f"workspace:{account}")
            session = state.setdefault("account_sessions", {}).setdefault(account, {})
            for key, value in payload["changes"].items():
                state[key] = deepcopy(value)
                session[key] = deepcopy(value)
            self._store_model_caches(bundle, account, model, payload["topic"] or state.get("topic"))
            _validate_bundle(bundle)
            row = connection.execute(
                "UPDATE public.mammoth_learner_bundles SET state=%s::jsonb,models=%s::jsonb,revision=revision+1 "
                "WHERE namespace=%s AND user_id=%s AND revision=%s RETURNING revision",
                (json.dumps(state, ensure_ascii=True, allow_nan=False),
                 json.dumps(bundle["models"], ensure_ascii=True, allow_nan=False),
                 self.namespace, self.user_id, revision),
            ).fetchone()
            if row is None:
                raise StateConflict("Saved learner data changed; no learning result was confirmed.")
            return row[0]

    def _save_domain_bundle(self, connection, bundle, revision, columns):
        if (not columns or len(set(columns)) != len(columns)
                or not set(columns).issubset({"state", "drafts", "models"})):
            raise ValueError("Supported learner bundle columns are required.")
        _validate_bundle(bundle)
        assignments = ",".join(f"{key}=%s::jsonb" for key in columns)
        values = [json.dumps(bundle[key], ensure_ascii=True, allow_nan=False) for key in columns]
        row = connection.execute(
            f"UPDATE public.mammoth_learner_bundles SET {assignments},revision=revision+1 "
            "WHERE namespace=%s AND user_id=%s AND revision=%s RETURNING revision",
            (*values, self.namespace, self.user_id, revision),
        ).fetchone()
        if row is None:
            raise StateConflict("Saved learner data changed; no learner change was confirmed.")
        return row[0]

    def _approval_guard(self, state, account):
        return {"contract": "mammoth.learner-approval-fence.v1", "namespace": self.namespace,
                "owner": self.user_id, "account": account, "fence": _operation_fence(state, account)}

    def _require_approval_guard(self, state, account, guard):
        guard = json.loads(_validate_bundle({"state": {"guard": guard}, "drafts": {}, "models": {}}))["state"]["guard"]
        expected = self._approval_guard(state, account)
        if json.dumps(guard, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True, allow_nan=False):
            raise StateConflict("Learner approval is unbound or stale; request a new approval.")

    def read_approval_guard(self, *, account):
        with self._transaction() as connection:
            bundle, revision = self._locked_snapshot(connection, account)
            return self._approval_guard(bundle["state"], account), revision

    def _valid_learner_approval(self, record):
        if not isinstance(record, dict):
            return False
        operation, payload = record.get("operation"), record.get("payload")
        if not isinstance(operation, str) or operation not in _LEARNER_APPROVAL_TARGETS:
            return False
        if (not isinstance(payload, dict)
                or operation == "atlas_onboard_update"
                and (set(payload) != {"onboarding"} or not isinstance(payload["onboarding"], dict))
                or operation != "atlas_onboard_update" and payload):
            return False
        account, guard = record.get("account_id"), record.get("learner_write_guard")
        if (not _valid_account_id(account) or not isinstance(guard, dict)
                or set(guard) != {"contract", "namespace", "owner", "account", "fence"}
                or guard["contract"] != "mammoth.learner-approval-fence.v1"
                or guard["namespace"] != self.namespace or guard["owner"] != self.user_id
                or guard["account"] != account or not isinstance(guard["fence"], dict)
                or set(guard["fence"]) != {"account_epoch", "account_collections_epoch",
                                         "learning_erasure_epoch", "adaptation_erasure", "reset_epoch"}):
            return False
        if (any(not isinstance(record.get(key), str) or not record[key]
                for key in ("id", "task_id", "created_at"))
                or record.get("agent_id") != "tutor_agent"
                or record.get("requested_by") != self.user_id
                or record.get("target") != _LEARNER_APPROVAL_TARGETS[operation]
                or not isinstance(record.get("preview"), dict)
                or not isinstance(record.get("trace_id"), str)):
            return False
        status = record.get("status")
        approved = {"approved_by", "approved_at", "completed_at", "last_result"}
        deleted = {"deleted_by", "deleted_at", "delete_reason"}
        present = set(record) & (approved | deleted)
        if status == "pending":
            return not present
        if status == "approved":
            result = record.get("last_result")
            return (present == approved and record["approved_by"] == self.user_id
                    and all(isinstance(record[key], str) and record[key] for key in ("approved_at", "completed_at"))
                    and isinstance(result, dict) and result.get("status") == "ok"
                    and isinstance(result.get("message"), str) and bool(result["message"]))
        if status == "deleted":
            return (present == deleted and record["deleted_by"] == self.user_id
                    and all(isinstance(record[key], str) and record[key] for key in ("deleted_at", "delete_reason")))
        return False

    def _approval_collections(self, state):
        approvals = state.setdefault("learner_approvals", [])
        audit = state.setdefault("learner_approval_audit", [])
        if (not isinstance(approvals, list) or len(approvals) > _LEARNER_APPROVAL_LIMIT
                or any(not self._valid_learner_approval(item) for item in approvals)
                or len({item["id"] for item in approvals}) != len(approvals)):
            raise StateUnavailable("Saved learner approvals are invalid; no approval action was confirmed.")
        if (not isinstance(audit, list) or len(audit) > _LEARNER_APPROVAL_LIMIT
                or any(not isinstance(item, dict)
                       or any(not isinstance(item.get(key), str) or not item[key]
                              for key in ("approval_id", "operation", "account_id", "action", "actor", "created_at"))
                       or item["operation"] not in _LEARNER_APPROVAL_TARGETS
                       or not _valid_account_id(item["account_id"]) or item["actor"] != self.user_id
                       or item["action"] not in ("requested", "approved", "deleted") for item in audit)):
            raise StateUnavailable("Saved learner approval audit is invalid; no approval action was confirmed.")
        return approvals, audit

    def _append_approval_audit(self, state, record, action):
        state["learner_approval_audit"] = [*state["learner_approval_audit"], {
            "approval_id": record["id"], "operation": record["operation"],
            "account_id": record["account_id"], "action": action,
            "actor": self.user_id, "created_at": learner_model._now_iso(),
        }][-_LEARNER_APPROVAL_LIMIT:]

    def create_learner_approval(self, *, revision, account, approval_guard, record):
        if (not isinstance(record, dict)
                or set(record) != {"id", "task_id", "agent_id", "operation", "target", "payload",
                                   "preview", "requested_by", "trace_id", "created_at", "learner_write_guard"}):
            raise ValueError("A supported learner approval request is required.")
        stored = json.loads(_validate_bundle({"state": record, "drafts": {}, "models": {}}))["state"]
        stored.update(account_id=account, status="pending")
        if not self._valid_learner_approval(stored):
            raise ValueError("A supported owner-bound learner approval request is required.")
        with self._transaction() as connection:
            bundle = self._locked_bundle(connection, account, revision)
            state = bundle["state"]
            self._require_approval_guard(state, account, approval_guard)
            self._require_approval_guard(state, account, stored["learner_write_guard"])
            approvals, _ = self._approval_collections(state)
            if any(item["id"] == stored["id"] for item in approvals):
                raise StateConflict("Learner approval identifier already exists.")
            if len(approvals) == _LEARNER_APPROVAL_LIMIT:
                completed = next((item for item in approvals if item["status"] != "pending"), None)
                if completed is None:
                    raise StateConflict("Learner approval queue is full; resolve pending requests first.")
                approvals.remove(completed)
            approvals.append(stored)
            self._append_approval_audit(state, stored, "requested")
            self._save_domain_bundle(connection, bundle, revision, ("state",))
            return deepcopy(stored)

    def read_learner_approvals(self):
        with self._transaction() as connection:
            bundle, _ = self._locked_owner_snapshot(connection)
            approvals, _ = self._approval_collections(bundle["state"])
            return deepcopy(approvals)

    def _approval_for_action(self, state, record_id, actor):
        if not isinstance(record_id, str) or not record_id or not isinstance(actor, str) or actor != self.user_id:
            raise ValueError("A learner approval ID and matching authenticated owner are required.")
        approvals, _ = self._approval_collections(state)
        record = next((item for item in approvals if item["id"] == record_id), None)
        if record is None:
            raise StateConflict("Learner approval not found in this owner scope; reload without replaying work.")
        return record

    def approve_learner_approval(self, *, record_id, actor):
        with self._transaction() as connection:
            bundle, revision = self._locked_owner_snapshot(connection)
            state = bundle["state"]
            record = self._approval_for_action(state, record_id, actor)
            if record["status"] == "approved":
                return {"status": "ok", "approval": deepcopy(record), "result": deepcopy(record["last_result"])}
            if record["status"] != "pending":
                raise StateConflict("Learner approval is no longer pending; no action was replayed.")
            account = record["account_id"]
            if _active_account(state) != account:
                raise StateConflict("The active learner account changed; request a new approval.")
            self._require_approval_guard(state, account, record["learner_write_guard"])
            if record["operation"] == "atlas_onboard_update":
                self._apply_onboarding_to_bundle(bundle, account, record["payload"]["onboarding"])
                columns, message = ("state", "models"), "Onboarding update approved and applied."
            else:
                self._apply_reset_to_bundle(
                    connection, bundle, account,
                    session_reset=record["operation"] == "atlas_session_reset", saved_at=learner_model._now_iso())
                columns, message = ("state", "drafts", "models"), "Learner reset approved and applied."
            result = {"status": "ok", "message": message}
            now = learner_model._now_iso()
            record.update(status="approved", approved_by=self.user_id, approved_at=now,
                          completed_at=now, last_result=result)
            self._append_approval_audit(state, record, "approved")
            self._save_domain_bundle(connection, bundle, revision, columns)
            return {"status": "ok", "approval": deepcopy(record), "result": deepcopy(result)}

    def delete_learner_approval(self, *, record_id, actor, reason="deleted_by_user"):
        if not isinstance(reason, str) or not reason:
            raise ValueError("A learner approval deletion reason is required.")
        with self._transaction() as connection:
            bundle, revision = self._locked_owner_snapshot(connection)
            state = bundle["state"]
            record = self._approval_for_action(state, record_id, actor)
            if record["status"] != "pending":
                raise StateConflict("Only pending learner approvals can be discarded.")
            record.update(status="deleted", deleted_by=self.user_id,
                          deleted_at=learner_model._now_iso(), delete_reason=reason)
            self._append_approval_audit(state, record, "deleted")
            self._save_domain_bundle(connection, bundle, revision, ("state",))
            return {"status": "ok", "approval": deepcopy(record)}

    def _apply_onboarding_to_bundle(self, bundle, account, onboarding):
        self._session_fields(bundle["state"], account)
        model = learner_model._ensure_model_shape(deepcopy(self._saved_model(bundle, account)), f"workspace:{account}")
        learner_model._apply_onboarding_profile(model, onboarding)
        model["last_updated"] = learner_model._now_iso()
        learner_model.validate_saved_learner_model(model, f"workspace:{account}")
        self._store_model_caches(bundle, account, model, bundle["state"].get("topic"))

    def update_onboarding(self, *, revision, account, approval_guard, onboarding):
        if not isinstance(onboarding, dict) or any(not isinstance(key, str) for key in onboarding):
            raise ValueError("An onboarding profile object is required.")
        onboarding = json.loads(_validate_bundle({"state": onboarding, "drafts": {}, "models": {}}))["state"]
        with self._transaction() as connection:
            bundle = self._locked_bundle(connection, account, revision)
            self._require_approval_guard(bundle["state"], account, approval_guard)
            self._apply_onboarding_to_bundle(bundle, account, onboarding)
            return self._save_domain_bundle(connection, bundle, revision, ("state", "models"))

    def _apply_reset_to_bundle(self, connection, bundle, account, *, session_reset, saved_at):
        state = bundle["state"]
        self._session_fields(state, account)
        previous = self._workspace_snapshot(bundle, account)
        model = learner_model._ensure_model_shape(deepcopy(self._saved_model(bundle, account)), f"workspace:{account}")
        learner_model._reset_model_progress(model)
        model["last_updated"] = learner_model._now_iso()
        session = state.setdefault("account_sessions", {}).setdefault(account, {})
        state["workspace_epoch"] = session["workspace_epoch"] = uuid.uuid4().hex
        state["learning_reset_epoch"] = uuid.uuid4().hex
        if session_reset:
            state["status"] = session["status"] = "reset"
        state.pop("lesson_telemetry", None)
        session.pop("lesson_telemetry", None)
        self._store_model_caches(bundle, account, model, None)
        profile = {"streak": 0, "attempts": 0, "recommended_difficulty": "beginner", "preferred_pacing": "gentle"}
        state["learner_profile"], session["learner_profile"] = deepcopy(profile), deepcopy(profile)
        fresh = self._workspace_snapshot({**bundle, "drafts": {}}, account)
        bundle["drafts"][account] = {
            "exercise_key": fresh["exercise_key"], "revision": previous["revision"] + 1,
            "values": fresh["values"], "saved_at": saved_at,
        }
        self._cancel_account(connection, account)

    def reset_learner(self, *, revision, account, approval_guard, session_reset, saved_at):
        if type(session_reset) is not bool or not isinstance(saved_at, str) or not saved_at:
            raise ValueError("A boolean reset type and saved timestamp are required.")
        with self._transaction() as connection:
            bundle = self._locked_bundle(connection, account, revision)
            self._require_approval_guard(bundle["state"], account, approval_guard)
            self._apply_reset_to_bundle(connection, bundle, account, session_reset=session_reset, saved_at=saved_at)
            return self._save_domain_bundle(connection, bundle, revision, ("state", "drafts", "models"))

    def _preview_token(self, kind, account, revision, bundle):
        identity = [kind, self.namespace, self.user_id, account, revision, bundle]
        encoded = json.dumps(identity, sort_keys=True, ensure_ascii=True, allow_nan=False).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def _check_confirmation(self, kind, account, revision, bundle, confirmation, preview_token):
        if (confirmation != _CONFIRMATIONS[kind] or not isinstance(preview_token, str)
                or re.fullmatch(r"[a-f0-9]{64}", preview_token) is None):
            raise ValueError("Review deletion and provide the exact confirmation and preview token.")
        if not hmac.compare_digest(preview_token, self._preview_token(kind, account, revision, bundle)):
            raise StateConflict("The deletion preview is stale or scoped elsewhere; review a new preview.")

    def preview_adaptation_erasure(self, *, account):
        with self._transaction() as connection:
            bundle, revision = self._locked_snapshot(connection, account)
            state = bundle["state"]
            self._session_fields(state, account)
            records = _erasure_records(state)
            model = self._saved_model(bundle, account)
            unsupported = model is not None and bool(set(model) - set(learner_model.DEFAULT_LEARNER_MODEL))
            session = state.get("account_sessions", {}).get(account, {})
            return {
                "contract": "mammoth.learner-erasure.v1", "account_id": account, "revision": revision,
                "preview_token": self._preview_token("adaptation", account, revision, bundle),
                "scope": "active_account_private_model_and_adaptation_caches",
                "model_status": "not_saved" if model is None else "saved",
                "pending_deletion": (records.get(account) or {}).get("status") == "pending",
                "deletion_available": not unsupported,
                "deletion_blockers": ["unknown_model_extensions_require_review"] if unsupported else [],
                "cached_fields": sorted(key for key in LEARNER_CACHE_FIELDS if key in state or key in session),
                "erases": ["private_model_onboarding_mastery_confidence_errors_outcomes_and_memory_graph",
                           "active_account_adaptation_caches"],
                "excludes": [*LEARNER_ERASURE_EXCLUDES, "learner_approval_history", "unknown_state_and_session_extensions"],
                "cancels_tracked_account_requests": True, "provider_work_may_continue": True,
                "fresh_activity_can_create_new_adaptation": True,
            }

    def preview_learning_erasure(self, *, account):
        with self._transaction() as connection:
            bundle, revision = self._locked_snapshot(connection, account)
            self._session_fields(bundle["state"], account)
            _erasure_records(bundle["state"])
            self._workspace_snapshot(bundle, account)
            return {
                "contract": "mammoth.learning-erasure.v1", "account_id": account, "revision": revision,
                "preview_token": self._preview_token("learning", account, revision, bundle),
                "scope": "active_account_saved_lesson_session_and_recovery",
                "excludes": [*LEARNING_ERASURE_EXCLUDES, "learner_approval_history", "unknown_state_and_session_extensions"],
            }

    def confirm_adaptation_erasure(self, *, revision, account, confirmation, preview_token):
        with self._transaction() as connection:
            bundle = self._locked_bundle(connection, account, revision)
            self._check_confirmation("adaptation", account, revision, bundle, confirmation, preview_token)
            state = bundle["state"]
            self._session_fields(state, account)
            records = _erasure_records(state)
            model = self._saved_model(bundle, account)
            if model is not None and set(model) - set(learner_model.DEFAULT_LEARNER_MODEL):
                raise StateConflict("Unknown model extensions require review before deletion.")
            session = state.get("account_sessions", {}).get(account, {})
            for key in LEARNER_CACHE_FIELDS:
                state.pop(key, None)
                session.pop(key, None)
            epoch = uuid.uuid4().hex
            state["learner_erasure"] = {**records, account: {"epoch": epoch, "status": "complete"}}
            bundle["models"].pop(account, None)
            self._cancel_account(connection, account)
            return epoch, self._save_domain_bundle(connection, bundle, revision, ("state", "models"))

    def confirm_learning_erasure(self, *, revision, account, confirmation, preview_token):
        with self._transaction() as connection:
            bundle = self._locked_bundle(connection, account, revision)
            self._check_confirmation("learning", account, revision, bundle, confirmation, preview_token)
            state = bundle["state"]
            self._session_fields(state, account)
            _erasure_records(state)
            self._workspace_snapshot(bundle, account)
            session = state.setdefault("account_sessions", {}).setdefault(account, {})
            for key in ERASABLE_LEARNING_FIELDS:
                state.pop(key, None)
                session.pop(key, None)
            epoch = uuid.uuid4().hex
            state["workspace_epoch"] = session["workspace_epoch"] = uuid.uuid4().hex
            state["learning_erasure_epoch"] = epoch
            state["status"] = session["status"] = "no_session"
            bundle["drafts"].pop(account, None)
            self._cancel_account(connection, account)
            return epoch, self._save_domain_bundle(connection, bundle, revision, ("state", "drafts"))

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
