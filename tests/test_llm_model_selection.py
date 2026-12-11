"""Offline coverage for model selection and routing through the existing Vertex client."""
import argparse
import sys
import types
from unittest.mock import patch

import pytest

from scripts.launch_agent import launch_arguments
from scripts.maintenance import check_vertex_models as scanner
from src.core.config import Config
from src.core.llm_options import DEMO_MODELS, add_llm_arguments, apply_llm_overrides, vertex_host


@pytest.mark.parametrize("entrypoint", ["scripts.ai_dye_demo", "scripts.ai_dye_demo_gui"])
@pytest.mark.parametrize("preset,model", DEMO_MODELS.items())
def test_both_demo_entrypoints_forward_selected_model(monkeypatch, entrypoint, preset, model):
    import importlib
    launcher = importlib.import_module(entrypoint)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    monkeypatch.setenv("LLM_PROVIDER", "vertexai")
    captured = {}

    def session(settings, config, **kwargs):
        captured.update(settings=settings, **kwargs)
        return types.SimpleNamespace(run=lambda: 0)

    monkeypatch.setattr(launcher, "DemoSession", session)
    monkeypatch.setattr(Config, "get_llm", lambda **kwargs: (Config.get_gemini_model(), Config.get_google_cloud_location()))
    if entrypoint.endswith("_gui"):
        monkeypatch.setattr(launcher, "DemoGuiAdapter", lambda session: types.SimpleNamespace(stop=lambda: None, add_output=lambda line: None))
        monkeypatch.setattr(launcher.app, "on_shutdown", lambda handler: None)
        monkeypatch.setattr(launcher.ui, "run", lambda *args, **kwargs: None)
    assert launcher.main(["--simulate", "--model", preset]) == 0
    assert captured["settings"].simulate is True
    assert f"Gemini model: {model}" in captured["settings"].llm_description
    client = captured["llm"]
    client.connect()
    assert client._llm == (model, "us")


@pytest.mark.parametrize("preset,model", DEMO_MODELS.items())
def test_presets_override_stale_region_without_changing_auth(monkeypatch, preset, model):
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    monkeypatch.setenv("LLM_PROVIDER", "vertexai")
    monkeypatch.setenv("GOOGLE_API_KEY", "unused-simulation-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
    parser = argparse.ArgumentParser()
    add_llm_arguments(parser)
    args = parser.parse_args(["--model", preset])
    apply_llm_overrides(args.model, args.location)
    assert Config.get_gemini_model() == model
    assert Config.get_google_cloud_location() == "us"
    assert Config.get_llm_provider() == "vertexai"
    assert "aiplatform.us.rep.googleapis.com" in Config.describe_llm_auth()
    apply_llm_overrides(model, "us-central1")
    assert Config.get_google_cloud_location() == "us-central1"


def test_launcher_preview_contains_effective_model_and_location():
    profile = dict(interface="terminal", simulate=True, offline=False,
                   workflow_config="experiment.yaml", model="carbon", location="us")
    _, forwarded = launch_arguments(profile)
    assert forwarded[forwarded.index("--model") + 1] == "gemini-4-carbon"
    assert forwarded[forwarded.index("--location") + 1] == "us"


@pytest.mark.parametrize("model", DEMO_MODELS.values())
@pytest.mark.parametrize("location", ["us", "eu"])
def test_model_and_multiregion_use_existing_vertex_client(monkeypatch, model, location):
    fake = types.ModuleType("langchain_google_vertexai")

    class ExistingChatVertexAI:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    fake.ChatVertexAI = ExistingChatVertexAI
    monkeypatch.setenv("LLM_PROVIDER", "vertexai")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "existing-project")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", location)
    monkeypatch.setenv("GEMINI_MODEL", model)
    monkeypatch.setenv("GOOGLE_API_KEY", "unused-simulation-key")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    credentials = object()
    # The model/region change must not import or require the other connector.
    with patch.dict(sys.modules, {"langchain_google_vertexai": fake, "langchain_google_genai": None}):
        llm = Config.get_llm(temperature=0.25, max_retries=2, timeout=12, credentials=credentials)
    assert isinstance(llm, ExistingChatVertexAI)
    assert llm.kwargs["model"] == model
    assert llm.kwargs["project"] == "existing-project"
    assert llm.kwargs["location"] == location
    assert llm.kwargs["api_endpoint"] == vertex_host(location)
    assert llm.kwargs["credentials"] is credentials
    assert llm.kwargs["temperature"] == 0.25
    assert llm.kwargs["max_retries"] == 2
    assert llm.kwargs["request_timeout"] == 12
    assert "google_api_key" not in llm.kwargs
    assert "api_key" not in llm.kwargs


def test_scanner_defaults_include_us_and_never_probe_global_implicitly(monkeypatch):
    monkeypatch.setattr(Config, "get_google_cloud_project", lambda: "test-project")
    monkeypatch.setattr(Config, "get_google_cloud_location", lambda: "us-central1")
    monkeypatch.setattr(scanner, "_get_adc_token", lambda: ("fake-token", None))
    pairs = []

    def probe(project, location, model, token, timeout):
        pairs.append((location, model))
        return dict(publisher="google", location=location, model=model, allowed=True,
                    http_status=200, ms=1, detail="OK")

    monkeypatch.setattr(scanner, "_probe_google_model", probe)
    assert scanner.main(["--models", "neon", "carbon", "hydrogen"]) == 0
    assert {loc for loc, _ in pairs} == {"us", "us-central1"}
    assert {model for _, model in pairs} == set(DEMO_MODELS.values())


def test_scanner_posts_to_real_multiregion_host_and_records_served_model(monkeypatch):
    captured = {}

    def post(url, **kwargs):
        captured.update(url=url, **kwargs)
        return types.SimpleNamespace(status_code=200, json=lambda: {
            "modelVersion": "gemini-4-carbon",
            "candidates": [{"content": {"parts": [{"text": "OK"}]}}],
        })

    monkeypatch.setattr(scanner.requests, "post", post)
    result = scanner._probe_google_model("test-project", "us", "gemini-4-carbon", "fake-token", 60)
    assert captured["url"].startswith("https://aiplatform.us.rep.googleapis.com/")
    assert captured["json"]["generationConfig"]["maxOutputTokens"] >= 1024
    assert result["served_model"] == "gemini-4-carbon"


@pytest.mark.parametrize("location,host", [
    ("us", "aiplatform.us.rep.googleapis.com"), ("eu", "aiplatform.eu.rep.googleapis.com"),
    ("us-central1", "us-central1-aiplatform.googleapis.com"), ("global", "aiplatform.googleapis.com"),
])
def test_diagnostics_share_client_routing(location, host):
    from scripts.maintenance.check_llm_quotas import expected_service_info
    from src.agents.dye_demo.component_ablation.network_diagnostics import diagnostic_targets
    assert vertex_host(location) == host
    assert expected_service_info("vertexai", location, "")["endpoint"] == f"https://{host}"
    assert diagnostic_targets(dict(provider="vertexai", location=location))[-1] == host
