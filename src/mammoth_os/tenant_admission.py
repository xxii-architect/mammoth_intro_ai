"""Membership-checked shared completion admission; estimates are not invoices."""

import json
import uuid
from datetime import datetime

from .runtime_ledger import RuntimeLimitReached
from .shared_state import StateUnavailable, service_rpc


class TenantPolicyUpdateUnavailable(StateUnavailable):
    def __init__(self, outcome):
        self.outcome = outcome
        if outcome == "saved":
            message = "Tenant policy was saved, but its latest usage could not be read. Reload before making another change."
        else:
            message = "Tenant policy update could not be confirmed and may have been saved. Reload before making another change."
        super().__init__(message)


def memberships(user_id, rpc=None):
    rpc = rpc or service_rpc
    return rpc("mammoth_runtime_memberships", {"p_user": str(uuid.UUID(user_id))})


def tenant_audit(user_id, tenant_id, limit=50, *, rpc=None):
    user_id = str(uuid.UUID(user_id))
    tenant_id = str(uuid.UUID(tenant_id))
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Audit limit must be a whole number between 1 and 100.")
    result = (rpc or service_rpc)("mammoth_tenant_audit", {
        "p_user": user_id, "p_tenant": tenant_id, "p_limit": limit,
    })
    if not isinstance(result, dict):
        raise StateUnavailable("Tenant audit returned an invalid response.")
    if result.get("error") == "tenant_admin_required":
        raise PermissionError("Active tenant owner or admin membership is required.")
    fields = {"id", "actor_user_id", "action", "resource_type", "resource_id", "metadata", "created_at"}
    if (set(result) != {"contract", "tenant_id", "coverage", "events"}
            or result.get("contract") != "mammoth.tenant-audit.v1" or result.get("tenant_id") != tenant_id
            or result.get("coverage") != "recorded_tenant_events_only_not_all_platform_actions"
            or not isinstance(result.get("events"), list) or len(result["events"]) > limit
            or any(not isinstance(event, dict) or set(event) != fields
                   or any(not isinstance(event[key], str) or not event[key]
                          for key in ("id", "action", "resource_type", "created_at"))
                   or event["actor_user_id"] is not None and not isinstance(event["actor_user_id"], str)
                   or event["resource_id"] is not None and not isinstance(event["resource_id"], str)
                   for event in result["events"])):
        raise StateUnavailable("Tenant audit returned an invalid response.")
    try:
        seen = set()
        for event in result["events"]:
            identity = uuid.UUID(event["id"])
            if identity in seen:
                raise ValueError("Duplicate audit identity.")
            seen.add(identity)
            if event["actor_user_id"] is not None:
                uuid.UUID(event["actor_user_id"])
            if datetime.fromisoformat(event["created_at"].replace("Z", "+00:00")).utcoffset() is None:
                raise ValueError("Audit timestamp must include a timezone.")
        json.dumps(result, allow_nan=False)
    except (ValueError, TypeError, AttributeError) as exc:
        raise StateUnavailable("Tenant audit returned an invalid response.") from exc
    return result


class TenantLedger:
    def __init__(self, user_id, tenant_id=None, *, rpc=None):
        self.user_id = str(uuid.UUID(user_id))
        self.tenant_id = str(uuid.UUID(tenant_id)) if tenant_id else None
        self.rpc = rpc or service_rpc

    def _tenant(self):
        if self.tenant_id is None:
            tenants = memberships(self.user_id, self.rpc).get("tenants", [])
            if len(tenants) != 1:
                raise StateUnavailable("Select an active tenant explicitly; no unique tenant is available.")
            self.tenant_id = str(uuid.UUID(tenants[0]["tenant_id"]))
        return self.tenant_id

    def _call(self, name, **params):
        result = self.rpc(name, {"p_user": self.user_id, "p_tenant": self._tenant(), **params})
        if result.get("error"):
            raise RuntimeLimitReached(f"Tenant admission refused: {result['error']}. No automatic retry was made.")
        return result

    def reserve(self, provider, model, tokens, *, input_tokens=None, output_tokens=None):
        if input_tokens is None or output_tokens is None or input_tokens + output_tokens != tokens:
            raise ValueError("Tenant admission requires separate input and output allowances.")
        identity = str(uuid.uuid4())
        result = self._call("mammoth_runtime_reserve", p_id=identity, p_provider=provider, p_model=model,
                            p_input=input_tokens, p_output=output_tokens)
        if result.get("admitted") is not True:
            raise StateUnavailable("Tenant reservation was not confirmed; no provider call was started.")
        return identity

    def finish(self, identity, *, usage=None, failed=False):
        result = self._call("mammoth_runtime_finish", p_id=identity, p_usage=usage or {}, p_failed=failed)
        if result.get("saved") is not True:
            raise StateUnavailable("Tenant settlement was not confirmed; the reservation remains retained.")

    def snapshot(self):
        return self._call("mammoth_runtime_usage")

    def set_limits(self, tokens, usd_micros):
        for value, maximum in ((tokens, 1_000_000_000), (usd_micros, 1_000_000_000_000)):
            if value is not None and (type(value) is not int or not 0 <= value <= maximum):
                raise ValueError("Limits must be null or bounded non-negative whole numbers.")
        try:
            result = self._call("mammoth_runtime_policy", p_tokens=tokens, p_usd_micros=usd_micros)
        except StateUnavailable as exc:
            raise TenantPolicyUpdateUnavailable("unknown") from exc
        if result.get("saved") is not True:
            raise TenantPolicyUpdateUnavailable("unknown")
        try:
            return self.snapshot()
        except (StateUnavailable, RuntimeLimitReached) as exc:
            raise TenantPolicyUpdateUnavailable("saved") from exc


class CombinedLedger:
    """Keep the per-login ceiling additive to the shared tenant ceiling."""

    def __init__(self, private, tenant):
        self.private, self.tenant = private, tenant

    def reserve(self, provider, model, tokens, **allowances):
        private_id = self.private.reserve(provider, model, tokens, **allowances)
        try:
            tenant_id = self.tenant.reserve(provider, model, tokens, **allowances)
        except RuntimeLimitReached:
            # Definitive rejection before any provider call; not an unknown paid outcome.
            self.private.abandon_unstarted(private_id)
            raise
        return private_id, tenant_id

    def finish(self, identity, **result):
        self.private.finish(identity[0], **result)
        self.tenant.finish(identity[1], **result)
