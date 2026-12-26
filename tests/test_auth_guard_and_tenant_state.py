from fastapi.testclient import TestClient
from datetime import datetime, timezone
from types import SimpleNamespace
import pytest
from starlette.websockets import WebSocketDisconnect

import api_server


def test_auth_guard_blocks_unauthenticated_requests(monkeypatch):
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: None)

    client = TestClient(api_server.app)
    response = client.get("/api/entitlements")

    assert response.status_code == 401
    payload = response.json()
    assert payload["status"] == "error"


def test_guest_sessions_are_paused_even_when_supabase_signup_is_enabled(monkeypatch, tmp_path):
    class Auth:
        @staticmethod
        def get_user(token):
            user = SimpleNamespace(id=token, email="owner@example.com", is_anonymous=token == "guest")
            return SimpleNamespace(user=user)

    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "MAMMOTH_DIR", tmp_path)
    monkeypatch.setattr(api_server, "get_supabase", lambda: SimpleNamespace(auth=Auth()))
    monkeypatch.setattr(api_server, "_current_admin_config", lambda: {"user_ids": set(), "emails": {"owner@example.com"}})
    client = TestClient(api_server.app)

    for path in ("/api/entitlements", "/api/health"):
        response = client.get(path, headers={"Authorization": "Bearer guest"})
        assert response.status_code == 403
        assert response.json()["code"] == "guest_access_paused"
    response = client.post("/api/atlas/chat", headers={"Authorization": "Bearer guest"}, json={"message": "Hello"})
    assert response.status_code == 403
    assert response.json()["code"] == "guest_access_paused"
    assert client.get("/api/entitlements", headers={"Authorization": "Bearer permanent"}).status_code == 200
    assert client.get("/api/entitlements").status_code == 401
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/terminal?access_token=guest"):
            pass
    with client.websocket_connect("/ws/terminal?access_token=permanent") as websocket:
        assert "Terminal ready" in websocket.receive_json()["line"]


@pytest.mark.parametrize("anonymity", [None, "invalid"])
def test_missing_or_invalid_supabase_anonymity_status_fails_closed(monkeypatch, anonymity):
    from supabase_auth.types import User

    # The SDK defaults the field to False even if the server omitted it.
    fields = {"id": "user-id", "email": "test@example.com"}
    if anonymity is not None:
        fields["is_anonymous"] = anonymity
    user = User.model_construct(**fields)
    if anonymity is None:
        assert user.is_anonymous is False
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "get_supabase", lambda: SimpleNamespace(
        auth=SimpleNamespace(get_user=lambda token: SimpleNamespace(user=user)),
    ))
    response = TestClient(api_server.app).get("/api/entitlements", headers={"Authorization": "Bearer valid"})
    assert response.status_code == 503
    assert response.json()["code"] == "identity_unavailable"


@pytest.mark.parametrize("anonymity,expected", [(False, 200), (True, 403), (None, 503)])
def test_guest_guard_with_real_supabase_sdk_response_parsing(monkeypatch, tmp_path, anonymity, expected):
    import httpx
    from supabase_auth import SyncGoTrueClient

    requests = []
    user = {
        "id": "fixture-user", "aud": "authenticated", "app_metadata": {}, "user_metadata": {},
        "created_at": "2026-01-01T00:00:00Z", "email": "fixture@example.test",
    }
    if anonymity is not None:
        user["is_anonymous"] = anonymity

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json=user)

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        auth = SyncGoTrueClient(url="https://fixture.invalid/auth/v1", http_client=http,
                                auto_refresh_token=False, persist_session=False)
        monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
        monkeypatch.setattr(api_server, "MAMMOTH_DIR", tmp_path)
        monkeypatch.setattr(api_server, "get_supabase", lambda: SimpleNamespace(auth=auth))
        monkeypatch.setattr(api_server, "_load_atlas_state", lambda: {"tier": "explorer"})
        response = TestClient(api_server.app).get("/api/entitlements", headers={"Authorization": "Bearer fixture"})
    assert response.status_code == expected
    assert requests and requests[0].url.path.endswith("/user")


def test_free_agent_surfaces_enforced_without_blocking_atlas(monkeypatch, tmp_path):
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "MAMMOTH_DIR", tmp_path)
    monkeypatch.setattr(api_server, "ATLAS_STATE_DIR", tmp_path)
    monkeypatch.setenv("MAMMOTH_BETA_TESTER_USER_IDS", "beta")
    monkeypatch.setenv("MAMMOTH_FREE_DAILY_TOKEN_LIMIT", "50000")
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: {
        "id": token, "email": f"{token}@example.com", "is_admin": token == "admin",
    })
    monkeypatch.setattr(api_server, "_load_atlas_state", lambda: {
        "tier": "pro" if api_server._current_request_user_id() == "pro" else "explorer",
    })
    client = TestClient(api_server.app)

    def headers(user):
        return {"Authorization": f"Bearer {user}"}

    for path in ("/api/run", "/api/plan", "/api/plan-execute", "/api/mammoth/chat", "/api/mammoth/chat/stream", "/api/mammoth/runs",
                 "/api/mammoth/runs/example/approval", "/api/mammoth/runs/example/continue"):
        response = client.post(path, headers=headers("free"), json={"surface": "agent_workspace"})
        assert response.status_code == 403
        assert response.json()["code"] == "tier_required"
    assert client.post("/api/mammoth/runs", headers=headers("pro"), json={}).status_code == 400
    assert client.post("/api/mammoth/runs", headers=headers("beta"), json={}).status_code == 400
    assert client.post("/api/mammoth/runs", headers=headers("admin"), json={}).status_code == 400
    assert client.get("/api/entitlements", headers=headers("beta")).json()["beta_tester_access"] is True
    assert client.get("/api/entitlements", headers=headers("free")).json()["beta_tester_access"] is False
    for user in ("free", "beta", "guest-id"):
        assert client.get("/api/runtime/usage", headers=headers(user)).json()["plan_daily_token_limit"] == 50000
    for user in ("pro", "admin"):
        assert client.get("/api/runtime/usage", headers=headers(user)).json()["plan_daily_token_limit"] is None
    assert client.post("/api/atlas/chat", headers=headers("free"), json={}).json()["error"] == "message is required"


def test_free_usage_policy_cannot_remove_plan_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "MAMMOTH_DIR", tmp_path)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: {
        "id": token, "email": "", "is_admin": False,
    })
    monkeypatch.setattr(api_server, "_load_atlas_state", lambda: {"tier": "explorer"})
    monkeypatch.setenv("MAMMOTH_FREE_DAILY_TOKEN_LIMIT", "12345")
    client = TestClient(api_server.app)
    headers = {"Authorization": "Bearer free"}
    response = client.put("/api/runtime/usage/policy", headers=headers, json={"daily_token_limit": None})
    assert response.status_code == 200
    assert response.json()["plan_daily_token_limit"] == 12345
    assert response.json()["effective_daily_token_limit"] == 12345
    monkeypatch.setenv("MAMMOTH_FREE_DAILY_TOKEN_LIMIT", "invalid")
    assert client.get("/api/runtime/usage", headers=headers).status_code == 503
    assert client.get("/api/entitlements", headers=headers).status_code == 200


def test_streamed_beta_run_obeys_free_plan_ceiling(monkeypatch, tmp_path):
    from mammoth_os.agent_loop import AgentRunner, RunStore, ToolRegistry

    class Model:
        calls = 0

        async def generate(self, prompt, **kwargs):
            self.calls += 1
            return '{"final":"unexpected"}'

    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "MAMMOTH_DIR", tmp_path)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: {
        "id": token, "email": "", "is_admin": False,
    })
    monkeypatch.setattr(api_server, "_load_atlas_state", lambda: {"tier": "explorer"})
    monkeypatch.setenv("MAMMOTH_BETA_TESTER_USER_IDS", "beta")
    monkeypatch.setenv("MAMMOTH_FREE_DAILY_TOKEN_LIMIT", "0")
    model = Model()
    store = RunStore(tmp_path / "runs")
    monkeypatch.setattr(api_server, "_AGENT_RUNS", store)
    monkeypatch.setattr(api_server, "_AGENT_RUNNER", AgentRunner(ToolRegistry(), lambda: model, store))
    response = TestClient(api_server.app).post(
        "/api/mammoth/runs", headers={"Authorization": "Bearer beta"}, json={"message": "Hello"},
    )
    assert response.status_code == 200
    assert "run.failed" in response.text
    assert model.calls == 0


def test_auth_guard_scopes_workspace_state_per_user(monkeypatch, tmp_path):
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "ATLAS_FILE", tmp_path / "atlas_cli_session.json")
    monkeypatch.setattr(api_server, "ATLAS_STATE_DIR", tmp_path / "atlas_state")
    api_server.ATLAS_STATE_DIR.mkdir(exist_ok=True)

    def _fake_user(token: str):
        mapping = {
            "token-alpha": {"id": "user-alpha", "email": "alpha@example.com", "is_admin": False},
            "token-beta": {"id": "user-beta", "email": "beta@example.com", "is_admin": True},
        }
        return mapping.get(token)

    monkeypatch.setattr(api_server, "_resolve_supabase_user", _fake_user)

    client = TestClient(api_server.app)

    alpha_headers = {"Authorization": "Bearer token-alpha"}
    beta_headers = {"Authorization": "Bearer token-beta"}

    alpha_entitlements = client.get("/api/entitlements", headers=alpha_headers)
    assert alpha_entitlements.status_code == 200
    alpha_payload = alpha_entitlements.json()
    assert alpha_payload["admin_controls_enabled"] is False
    assert alpha_payload["session_scope"] == "workspace_multi_account"

    denied_tier = client.post("/api/entitlements/tier", headers=alpha_headers, json={"tier": "pro"})
    assert denied_tier.status_code == 200
    assert denied_tier.json()["status"] == "error"

    beta_entitlements = client.get("/api/entitlements", headers=beta_headers)
    assert beta_entitlements.status_code == 200
    assert beta_entitlements.json()["admin_controls_enabled"] is True

    assert client.post(
        "/api/account/profile",
        headers=alpha_headers,
        json={"display_name": "Alpha User", "email": "alpha@example.com", "organization": "Alpha Org"},
    ).status_code == 200
    assert client.post(
        "/api/account/profile",
        headers=beta_headers,
        json={"display_name": "Beta User", "email": "beta@example.com", "organization": "Beta Org"},
    ).status_code == 200

    alpha_profile = client.get("/api/account/profile", headers=alpha_headers).json()
    beta_profile = client.get("/api/account/profile", headers=beta_headers).json()

    assert alpha_profile["profile"]["display_name"] == "Alpha User"
    assert beta_profile["profile"]["display_name"] == "Beta User"


def test_optional_admin_routes_do_not_leak_to_anonymous_users(monkeypatch):
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "_resolve_supabase_user", lambda token: None)

    client = TestClient(api_server.app)
    response = client.get("/api/modules")

    assert response.status_code == 403
    assert response.json()["error"] == "Admin privileges required."

    approvals_response = client.get("/api/approvals")
    assert approvals_response.status_code == 401
    assert approvals_response.json()["error"] == "Authentication required"

    atlas_apply_response = client.post(
        "/api/atlas/apply",
        json={"operation": "write_file", "file_path": "README.md", "content": "x"},
    )
    assert atlas_apply_response.status_code == 401
    assert atlas_apply_response.json()["error"] == "Authentication required"


def test_supabase_admin_resolution_reads_policy_file(monkeypatch, tmp_path):
    policy_file = tmp_path / "auth_admin_policy.json"
    policy_file.write_text(
        '{"admin_user_ids":["c5b0576d-728d-48d8-bfa9-2689d57dddcb"],"admin_emails":["truexxiisupply@gmail.com"]}',
        encoding="utf-8",
    )

    class _FakeAuth:
        @staticmethod
        def get_user(_token):
            return SimpleNamespace(user=SimpleNamespace(
                id="c5b0576d-728d-48d8-bfa9-2689d57dddcb",
                email="truexxiisupply@gmail.com",
                is_anonymous=False,
            ))

    monkeypatch.setattr(api_server, "AUTH_ADMIN_POLICY_FILE", policy_file)
    monkeypatch.setattr(api_server, "get_supabase", lambda: SimpleNamespace(auth=_FakeAuth()))

    resolved = api_server._resolve_supabase_user("token-owner")

    assert resolved == {
        "id": "c5b0576d-728d-48d8-bfa9-2689d57dddcb",
        "email": "truexxiisupply@gmail.com",
        "is_admin": True,
        "is_anonymous": False,
    }


def test_optional_admin_routes_still_honor_admin_tokens(monkeypatch):
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)

    def _fake_user(token: str):
        if token == "token-admin":
            return {"id": "user-admin", "email": "admin@example.com", "is_admin": True}
        return None

    monkeypatch.setattr(api_server, "_resolve_supabase_user", _fake_user)

    client = TestClient(api_server.app)
    response = client.get("/api/modules", headers={"Authorization": "Bearer token-admin"})

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_operator_health_requires_admin_when_auth_enabled(monkeypatch, tmp_path):
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "OPERATOR_HEALTH_FILE", tmp_path / "operator_health.json")

    def _fake_user(token: str):
        mapping = {
            "token-member": {"id": "user-member", "email": "member@example.com", "is_admin": False},
            "token-admin": {"id": "user-admin", "email": "admin@example.com", "is_admin": True},
        }
        return mapping.get(token)

    monkeypatch.setattr(api_server, "_resolve_supabase_user", _fake_user)

    client = TestClient(api_server.app)

    denied = client.get("/api/operator/health", headers={"Authorization": "Bearer token-member"})
    assert denied.status_code == 403

    updated = client.post("/api/operator/health", headers={"Authorization": "Bearer token-admin"}, json={"energy": 61})
    assert updated.status_code == 200
    assert updated.json()["status"] == "ok"

    loaded = client.get("/api/operator/health", headers={"Authorization": "Bearer token-admin"})
    assert loaded.status_code == 200
    assert loaded.json()["data"]["energy"] == 61


def test_billing_usage_is_scoped_per_authenticated_user(monkeypatch, tmp_path):
    monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
    monkeypatch.setattr(api_server, "ATLAS_STATE_DIR", tmp_path / "atlas_state")
    api_server.ATLAS_STATE_DIR.mkdir(exist_ok=True)

    def _fake_user(token: str):
        mapping = {
            "token-alpha": {"id": "user-alpha", "email": "alpha@example.com", "is_admin": False},
            "token-beta": {"id": "user-beta", "email": "beta@example.com", "is_admin": False},
        }
        return mapping.get(token)

    monkeypatch.setattr(api_server, "_resolve_supabase_user", _fake_user)

    alpha_file = api_server.ATLAS_STATE_DIR / "atlas_state_user-alpha.json"
    beta_file = api_server.ATLAS_STATE_DIR / "atlas_state_user-beta.json"
    now = datetime.now(timezone.utc)
    alpha_day_one = now.replace(day=3, hour=0, minute=0, second=0, microsecond=0).isoformat()
    alpha_day_two = now.replace(day=4, hour=0, minute=0, second=0, microsecond=0).isoformat()
    beta_day_one = now.replace(day=2, hour=0, minute=0, second=0, microsecond=0).isoformat()
    alpha_file.write_text(
        f"""{{
  "tier": "pro",
  "active_account_id": "default",
  "fab_usage_events": [
    {{"created_at": "{alpha_day_one}", "request_units": 2, "tokens_in": 100, "tokens_out": 60}},
    {{"created_at": "{alpha_day_two}", "request_units": 1, "tokens_in": 40, "tokens_out": 10}}
  ]
}}""",
        encoding="utf-8",
    )
    beta_file.write_text(
        f"""{{
  "tier": "explorer",
  "active_account_id": "default",
  "fab_usage_events": [
    {{"created_at": "{beta_day_one}", "request_units": 1, "tokens_in": 10, "tokens_out": 5}}
  ]
}}""",
        encoding="utf-8",
    )

    client = TestClient(api_server.app)

    alpha = client.get("/api/billing/usage/current", headers={"Authorization": "Bearer token-alpha"})
    beta = client.get("/api/billing/usage/current", headers={"Authorization": "Bearer token-beta"})

    assert alpha.status_code == 200
    assert beta.status_code == 200
    assert alpha.json()["usage"]["requests"] == 3
    assert alpha.json()["usage"]["tokens"] == 210
    assert alpha.json()["plan"] == "pro"
    assert alpha.json()["metering_mode"] == "workspace_state_preview"
    assert "warning_message" in alpha.json()
    assert "forecast" in alpha.json()
    assert "recommended_action" in alpha.json()
    assert beta.json()["usage"]["requests"] == 1
    assert beta.json()["usage"]["tokens"] == 15
    assert beta.json()["plan"] == "explorer"
