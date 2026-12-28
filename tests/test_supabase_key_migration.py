import importlib.util
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

import api_server
import cli.atlas as atlas_cli
import mammoth_os.supabase_client as supabase_client
from mammoth_os.agents.coding_agent import CodingAgent
from mammoth_os.agents.curriculum_agent import CurriculumAgent
from mammoth_os.shared_state import StateUnavailable, service_rpc


@pytest.fixture
def clean_supabase_keys(monkeypatch):
    for name in (
        "SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_KEY",
        "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_ANON_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(supabase_client, "_supabase", None)


def test_new_keys_take_precedence_without_changing_legacy_fallback(monkeypatch, clean_supabase_keys):
    monkeypatch.setenv("SUPABASE_ANON_KEY", "legacy-public")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "legacy-service")
    assert supabase_client.get_supabase_key() == "legacy-service"
    assert supabase_client.get_supabase_rest_key() == "legacy-public"

    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_fixture")
    assert supabase_client.get_supabase_key() == "sb_secret_fixture"
    assert supabase_client.get_supabase_rest_key() == "sb_publishable_fixture"
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "  ")
    assert supabase_client.get_supabase_rest_key() == "legacy-public"


@pytest.mark.parametrize("anonymity,expected", [(False, 200), (True, 403), (None, 503)])
def test_new_publishable_key_with_real_sdk_auth_guard(monkeypatch, tmp_path, clean_supabase_keys, anonymity, expected):
    import supabase
    from supabase.lib.client_options import SyncClientOptions

    requests = []

    def handle(request):
        requests.append(request)
        user = {
            "id": "fixture-user", "aud": "authenticated", "app_metadata": {}, "user_metadata": {},
            "created_at": "2026-01-01T00:00:00Z", "email": "fixture@example.test",
        }
        if anonymity is not None:
            user["is_anonymous"] = anonymity
        return httpx.Response(200, json=user)

    create_client = supabase.create_client
    spec = importlib.util.spec_from_file_location("supabase_key_migration_fixture", supabase_client.__file__)
    implementation = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(implementation)
    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        monkeypatch.setattr(supabase, "create_client", lambda url, key: create_client(
            url, key, options=SyncClientOptions(
                httpx_client=http, auto_refresh_token=False, persist_session=False,
            ),
        ))
        monkeypatch.setenv("SUPABASE_URL", "https://fixture.invalid")
        monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture")
        monkeypatch.setattr(api_server, "_AUTH_REQUIRED", True)
        monkeypatch.setattr(api_server, "MAMMOTH_DIR", tmp_path)
        monkeypatch.setattr(api_server, "get_supabase", implementation.get_supabase)
        monkeypatch.setattr(api_server, "_load_atlas_state", lambda: {"tier": "explorer"})
        response = TestClient(api_server.app).get(
            "/api/entitlements", headers={"Authorization": "Bearer user-fixture"},
        )

    assert response.status_code == expected
    assert requests[0].url.path.endswith("/auth/v1/user")
    assert requests[0].headers["apikey"] == "sb_publishable_fixture"
    assert requests[0].headers["authorization"] == "Bearer user-fixture"


def test_shared_rpc_requires_an_explicit_service_key(monkeypatch, clean_supabase_keys):
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture")
    monkeypatch.setenv("SUPABASE_KEY", "sb_secret_generic_fixture")
    with pytest.raises(StateUnavailable, match="secret or service-role"):
        service_rpc("fixture", {})

    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_publishable_misconfigured")
    with pytest.raises(StateUnavailable, match="secret or service-role"):
        service_rpc("fixture", {})

    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_fixture")
    client = SimpleNamespace(rpc=lambda name, params: SimpleNamespace(
        execute=lambda: SimpleNamespace(data={"saved": True}),
    ))
    monkeypatch.setattr(supabase_client, "get_supabase", lambda: client)
    assert service_rpc("fixture", {}) == {"saved": True}


def test_new_secret_key_real_sdk_keeps_user_auth_separate_from_service_rpc(monkeypatch, clean_supabase_keys):
    import supabase
    from supabase.lib.client_options import SyncClientOptions

    requests = []

    def handle(request):
        requests.append(request)
        if request.url.path.endswith("/auth/v1/user"):
            return httpx.Response(200, json={
                "id": "fixture-user", "aud": "authenticated", "app_metadata": {}, "user_metadata": {},
                "created_at": "2026-01-01T00:00:00Z", "is_anonymous": False,
            })
        return httpx.Response(200, json={"saved": True})

    create_client = supabase.create_client
    spec = importlib.util.spec_from_file_location("supabase_secret_migration_fixture", supabase_client.__file__)
    implementation = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(implementation)
    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        monkeypatch.setattr(supabase, "create_client", lambda url, key: create_client(
            url, key, options=SyncClientOptions(
                httpx_client=http, auto_refresh_token=False, persist_session=False,
            ),
        ))
        monkeypatch.setenv("SUPABASE_URL", "https://fixture.invalid")
        monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_fixture")
        monkeypatch.setattr(supabase_client, "get_supabase", implementation.get_supabase)
        client = implementation.get_supabase()
        assert client.auth.get_user("user-fixture").user.is_anonymous is False
        assert service_rpc("fixture", {}) == {"saved": True}

    assert len(requests) == 2
    assert all(request.headers["apikey"] == "sb_secret_fixture" for request in requests)
    assert requests[0].headers["authorization"] == "Bearer user-fixture"
    assert requests[1].url.path.endswith("/rest/v1/rpc/fixture")
    assert requests[1].headers["authorization"] != "Bearer user-fixture"


@pytest.mark.parametrize("name,key,authorization", [
    ("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture", None),
    ("SUPABASE_SECRET_KEY", "sb_secret_fixture", None),
    ("SUPABASE_ANON_KEY", "legacy-fixture", "Bearer legacy-fixture"),
])
def test_agent_rest_paths_use_correct_key_headers(monkeypatch, clean_supabase_keys, name, key, authorization):
    requests = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps([]).encode()

    def open_request(request, timeout):
        requests.append(request)
        return Response()

    monkeypatch.setenv("SUPABASE_URL", "https://fixture.invalid")
    monkeypatch.setenv(name, key)
    monkeypatch.setattr("urllib.request.urlopen", open_request)
    CurriculumAgent(router=None)._load_from_mammoth_supabase("Fixture", "curriculum", "2026-01-01")
    CodingAgent()._write_ai_session("fixture", "fixture", {}, True)

    assert len(requests) == 3
    assert [request.full_url.split("/rest/v1/", 1)[1].split("?", 1)[0] for request in requests] == [
        "modules", "lessons", "ai_sessions",
    ]
    for request in requests:
        assert request.get_header("Apikey") == key
        assert request.get_header("Authorization") == authorization


@pytest.mark.parametrize("name,key,authorization", [
    ("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture", None),
    ("SUPABASE_SECRET_KEY", "sb_secret_fixture", None),
    ("SUPABASE_ANON_KEY", "legacy-fixture", "Bearer legacy-fixture"),
])
def test_atlas_cli_rest_paths_use_correct_key_headers(monkeypatch, clean_supabase_keys, name, key, authorization):
    requests = []
    monkeypatch.setenv("ATLAS_USER_ID", "fixture")

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps([{"id": "11111111-1111-1111-1111-111111111111"}]).encode()

    def open_request(request, timeout):
        requests.append(request)
        return Response()

    monkeypatch.setenv("SUPABASE_URL", "https://fixture.invalid")
    monkeypatch.setenv(name, key)
    monkeypatch.setattr("urllib.request.urlopen", open_request)
    assert atlas_cli._resolve_user_id_from_supabase() == "11111111-1111-1111-1111-111111111111"
    assert atlas_cli._fetch_latest_ai_session()["id"] == "11111111-1111-1111-1111-111111111111"
    for request in requests:
        assert request.get_header("Apikey") == key
        assert request.get_header("Authorization") == authorization


def test_atlas_cli_preserves_public_and_service_first_paths(monkeypatch, clean_supabase_keys):
    requests = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b"[]"

    def open_request(request, timeout):
        requests.append(request)
        return Response()

    monkeypatch.setenv("SUPABASE_URL", "https://fixture.invalid")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_fixture")
    monkeypatch.setattr("urllib.request.urlopen", open_request)
    atlas_cli._resolve_user_id_from_supabase()
    atlas_cli._fetch_latest_ai_session()
    assert [request.get_header("Apikey") for request in requests] == [
        "sb_publishable_fixture", "sb_secret_fixture",
    ]
