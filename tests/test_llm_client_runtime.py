import asyncio
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from types import ModuleType
import urllib.error

import pytest

import mammoth_os.llm_client as llm_client
import mammoth_os.ollama_adapter as ollama_adapter
from mammoth_os.llm_client import FallbackAdapter, LocalAdapter, get_llm_client
from mammoth_os.ollama_adapter import OllamaAdapter


class BrokenProvider(LocalAdapter):
    async def generate(self, prompt: str, **kwargs) -> str:
        raise RuntimeError("insufficient_quota: billing blocked")


class HealthyFallback(LocalAdapter):
    async def generate(self, prompt: str, **kwargs) -> str:
        return "fallback-response"


class DummyResponse:
    def __init__(self, body: dict):
        self._body = json.dumps(body).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_fallback_adapter_uses_next_provider_for_billing_failure():
    adapter = FallbackAdapter(BrokenProvider(), HealthyFallback())
    result = asyncio.run(adapter.generate("hello"))
    assert result == "fallback-response"


def test_get_llm_client_returns_local_when_all_cloud_providers_are_missing(monkeypatch):
    monkeypatch.delenv("MAMMOTH_LLM_ADAPTER", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(llm_client, "_read_local_env", lambda: {})
    monkeypatch.setattr(llm_client, "check_ollama_running", lambda *_args, **_kwargs: False)
    client = llm_client.get_llm_client()
    assert isinstance(client, LocalAdapter)


def test_get_llm_client_uses_repo_env_for_openai(monkeypatch):
    monkeypatch.delenv("MAMMOTH_LLM_ADAPTER", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(
        llm_client,
        "_read_local_env",
        lambda: {
            "MAMMOTH_LLM_ADAPTER": "openai",
            "OPENAI_API_KEY": "test-key",
            "OPENAI_MODEL": "gpt-4o-mini",
        },
    )
    monkeypatch.setattr(llm_client, "check_ollama_running", lambda *_args, **_kwargs: False)
    client = llm_client.get_llm_client()
    assert isinstance(client, FallbackAdapter)
    assert client.primary.__class__.__name__ == "OpenAIAdapter"
    assert getattr(client.primary, "model", "") == "gpt-4o-mini"


@pytest.mark.parametrize("supabase_key_name", ["SUPABASE_ANON_KEY", "SUPABASE_PUBLISHABLE_KEY"])
def test_legacy_cli_openai_calls_respect_configured_candidate(monkeypatch, supabase_key_name):
    import dotenv
    import openai
    import supabase

    calls = []
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ready"))])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kwargs: calls.append(kwargs) or response,
    )))
    query = SimpleNamespace()
    query.select = lambda *_args: query
    query.limit = lambda *_args: query
    query.execute = lambda: SimpleNamespace(data=[])
    rich = ModuleType("rich")
    rich_console = ModuleType("rich.console")
    rich_text = ModuleType("rich.text")
    rich_console.Console = lambda: SimpleNamespace(print=lambda *_args, **_kwargs: None)
    rich_text.Text = lambda text, **_kwargs: text
    monkeypatch.setitem(sys.modules, "rich", rich)
    monkeypatch.setitem(sys.modules, "rich.console", rich_console)
    monkeypatch.setitem(sys.modules, "rich.text", rich_text)
    monkeypatch.setattr(dotenv, "load_dotenv", lambda: False)
    monkeypatch.setattr(openai, "OpenAI", lambda **_kwargs: client)
    monkeypatch.setattr(supabase, "create_client", lambda *_args: SimpleNamespace(table=lambda *_args: query))
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-6-luna")
    monkeypatch.setenv("SUPABASE_URL", "https://fixture.invalid")
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)
    monkeypatch.setenv(supabase_key_name, "fixture")
    spec = importlib.util.spec_from_file_location("mammoth_legacy_cli_fixture", Path(__file__).parents[1] / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.SUPABASE_KEY == "fixture"
    monkeypatch.setattr(module, "load_agents", lambda: {})
    assert module.health_check()["openai"] == "OK"
    module.warmup_engine("fixture system")
    assert [call["model"] for call in calls] == ["gpt-6-luna", "gpt-6-luna"]


def test_ollama_adapter_falls_back_to_generate_when_chat_404(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=0):
        calls.append(req.full_url)
        if req.full_url.endswith("/api/chat"):
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", hdrs=None, fp=None)
        if req.full_url.endswith("/api/generate"):
            return DummyResponse({"response": "fallback generate response"})
        raise AssertionError(req.full_url)

    monkeypatch.setattr(ollama_adapter.urllib.request, "urlopen", fake_urlopen)
    adapter = OllamaAdapter(config={"base_url": "http://localhost:11434", "model": "hermes3:8b"})
    result = asyncio.run(adapter.generate("hello"))
    assert result == "fallback generate response"
    assert calls == [
        "http://localhost:11434/api/chat",
        "http://localhost:11434/api/generate",
    ]

def test_ollama_completion_reports_usage_and_honors_output_budget(monkeypatch):
    payloads = []

    def fake_urlopen(req, timeout=0):
        payloads.append(json.loads(req.data))
        return DummyResponse({
            "model": "hermes3:8b", "message": {"content": '{"final":"ok"}'},
            "done_reason": "length", "prompt_eval_count": 20, "eval_count": 30,
        })

    monkeypatch.setattr(ollama_adapter.urllib.request, "urlopen", fake_urlopen)
    adapter = OllamaAdapter(config={"base_url": "http://localhost:11434", "model": "hermes3:8b"})
    result = asyncio.run(adapter.generate_completion("JSON", max_tokens=4096, decision_json=True))
    assert result.finish_reason == "length"
    assert result.usage["total_tokens"] == 50
    assert payloads[0]["options"]["num_predict"] == 4096
    assert payloads[0]["format"] == "json"


@pytest.mark.parametrize("chat_missing", [False, True])
@pytest.mark.parametrize("response_format", [{"type": "json_object"}, None])
def test_ollama_json_format_reaches_available_endpoint(monkeypatch, chat_missing, response_format):
    payloads = []

    def fake_urlopen(req, timeout=0):
        payloads.append(json.loads(req.data))
        if chat_missing and req.full_url.endswith("/api/chat"):
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", hdrs=None, fp=None)
        return DummyResponse({"message": {"content": "{}"}, "response": "{}"})

    monkeypatch.setattr(ollama_adapter.urllib.request, "urlopen", fake_urlopen)
    adapter = OllamaAdapter(config={"model": "qwen2.5:latest"})
    assert asyncio.run(adapter.generate("Return an object", response_format=response_format)) == "{}"
    if response_format:
        assert all(payload["format"] == "json" for payload in payloads)
    else:
        assert all("format" not in payload for payload in payloads)
    assert len(payloads) == (2 if chat_missing else 1)


class TransientBrokenProvider(LocalAdapter):
    async def generate(self, prompt: str, **kwargs) -> str:
        raise RuntimeError("network timeout while contacting provider")


def test_fallback_adapter_uses_next_provider_for_network_failure():
    adapter = FallbackAdapter(TransientBrokenProvider(), HealthyFallback(), primary_name="deepseek", fallback_name="local")
    result = asyncio.run(adapter.generate("hello"))
    assert result == "fallback-response"
    assert adapter.last_fallback_used is True
    assert adapter.last_fallback_reason == "network_or_transient"
    assert adapter.last_used_provider == "local"


def test_fallback_uses_next_provider_for_explicit_missing_model():
    class ModelNotFound(Exception):
        code = "model_not_found"

    class UnavailableModel(LocalAdapter):
        async def generate(self, prompt, **kwargs):
            raise ModelNotFound("The requested model is unavailable.")

    adapter = FallbackAdapter(UnavailableModel(), HealthyFallback(), primary_name="openai", fallback_name="local")
    assert asyncio.run(adapter.generate("hello")) == "fallback-response"
    assert adapter.last_used_provider == "local"
    assert adapter.last_fallback_reason == "model_unavailable"


def test_unrelated_not_found_does_not_trigger_model_fallback():
    class UnrelatedNotFound(Exception):
        code = "resource_not_found"

    class Broken(LocalAdapter):
        async def generate(self, prompt, **kwargs):
            raise UnrelatedNotFound("404")

    adapter = FallbackAdapter(Broken(), HealthyFallback())
    with pytest.raises(UnrelatedNotFound):
        asyncio.run(adapter.generate("hello"))
    assert adapter.last_fallback_used is False


def test_fallback_adapter_describe_runtime_state_reports_contract_version():
    adapter = FallbackAdapter(BrokenProvider(), HealthyFallback(), primary_name="deepseek", fallback_name="local")
    state = adapter.describe_runtime_state()
    assert state["contract_version"] == "v2"
    assert state["primary_provider"] == "deepseek"
    assert state["fallback_provider"] == "local"


@pytest.fixture
def cloud_settings(monkeypatch):
    monkeypatch.setattr(llm_client, "_read_local_env", lambda: {})
    monkeypatch.setattr(llm_client, "check_ollama_running", lambda *_a, **_kw: False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-flash")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("MAMMOTH_CODING_LLM_ADAPTER", raising=False)
    monkeypatch.setenv("MAMMOTH_LLM_ADAPTER", "deepseek-cloud")


def test_coding_route_prefers_openai_without_changing_general_route(cloud_settings):
    coding = get_llm_client({"workload": "coding"})
    assert coding.primary_name == "openai"
    assert coding.primary.model == "gpt-4o-mini"
    assert coding.fallback.primary_name == "deepseek"
    assert coding.fallback.primary.model == "deepseek-flash"
    assert isinstance(coding.fallback.fallback, LocalAdapter)
    general = get_llm_client()
    assert general.primary_name == "deepseek"
    assert general.fallback.primary_name == "openai"


def test_deepseek_cloud_key_disambiguates_legacy_ollama_alias(cloud_settings, monkeypatch):
    monkeypatch.setenv("MAMMOTH_LLM_ADAPTER", "deepseek")
    assert get_llm_client().primary_name == "deepseek"
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    assert get_llm_client().primary_name == "ollama"
    assert get_llm_client({"workload": "coding"}).primary_name == "openai"


def test_coding_preference_is_explicit_and_never_changes_general_routing(cloud_settings, monkeypatch):
    monkeypatch.setenv("MAMMOTH_CODING_LLM_ADAPTER", "deepseek")
    client = get_llm_client({"workload": "coding"})
    assert client.primary_name == "deepseek" and client.fallback.primary_name == "openai"
    monkeypatch.setenv("MAMMOTH_CODING_LLM_ADAPTER", "invalid")
    with pytest.raises(ValueError, match="must be openai or deepseek"):
        get_llm_client({"workload": "coding"})
    assert get_llm_client().primary_name == "deepseek"


@pytest.mark.parametrize("missing", ["OPENAI_API_KEY", "DEEPSEEK_API_KEY", "both"])
def test_coding_route_keeps_available_fallbacks(cloud_settings, monkeypatch, missing):
    if missing == "both":
        monkeypatch.delenv("OPENAI_API_KEY")
        monkeypatch.delenv("DEEPSEEK_API_KEY")
    else:
        monkeypatch.delenv(missing)
    client = get_llm_client({"workload": "coding"})
    if missing == "both":
        assert isinstance(client, LocalAdapter)
    else:
        assert client.primary_name == ("deepseek" if missing == "OPENAI_API_KEY" else "openai")


def test_explicit_and_offline_adapter_choices_are_not_overridden(cloud_settings, monkeypatch):
    explicit = get_llm_client({"workload": "coding", "MAMMOTH_LLM_ADAPTER": "deepseek"})
    assert explicit.primary_name == "deepseek"
    monkeypatch.setenv("MAMMOTH_LLM_ADAPTER", "local")
    assert isinstance(get_llm_client({"workload": "coding"}), LocalAdapter)


@pytest.mark.parametrize("error", ["insufficient_quota", "429", "401", "403", "network timeout"])
def test_coding_route_provider_failure_uses_deepseek_with_honest_metadata(cloud_settings, monkeypatch, error):
    class Broken(LocalAdapter):
        async def generate(self, prompt, **kwargs):
            raise RuntimeError(error)
    monkeypatch.setattr(llm_client, "_build_openai_adapter", lambda cfg: Broken())
    monkeypatch.setattr(llm_client, "_build_deepseek_adapter", lambda cfg: HealthyFallback())
    client = get_llm_client({"workload": "coding"})
    assert asyncio.run(client.generate("fixture only")) == "fallback-response"
    assert client.last_used_provider == "deepseek"
    assert client.last_fallback_used is True
    assert client.last_fallback_reason in {"quota_or_billing", "auth_or_access", "network_or_transient"}


def test_coding_route_both_cloud_failures_reach_local_without_cycles(cloud_settings, monkeypatch):
    monkeypatch.setattr(llm_client, "_build_openai_adapter", lambda cfg: BrokenProvider())
    monkeypatch.setattr(llm_client, "_build_deepseek_adapter", lambda cfg: BrokenProvider())
    client = get_llm_client({"workload": "coding"})
    assert asyncio.run(client.generate("fixture only")).startswith("[LOCAL_ADAPTER]")
    assert client.last_used_provider == "local"
    assert client.last_fallback_used is True
