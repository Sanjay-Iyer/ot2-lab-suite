import json
from unittest.mock import patch

from scripts.maintenance import check_llm_quotas as q


def test_mask_secret_and_proxy_redaction():
    assert q.mask_secret("") == "(not set)"
    assert q.mask_secret("short") == "***"
    assert q.mask_secret("AIzaSy1234567890abcd") == "AIza***abcd"
    assert q.redact_proxy_url("http://user:pass@proxy.corp.local:8080") == "http://***@proxy.corp.local:8080"
    assert q.redact_proxy_url("http://proxy.corp.local:8080") == "http://proxy.corp.local:8080"


def test_expected_service_info_vertex_and_apikey():
    v = q.expected_service_info("vertexai", "us-central1", "")
    assert v["service_id"] == "aiplatform.googleapis.com"
    assert v["endpoint"] == "https://us-central1-aiplatform.googleapis.com"

    v_global = q.expected_service_info("vertexai", "global", "")
    assert v_global["endpoint"] == "https://aiplatform.googleapis.com"

    k = q.expected_service_info("api-key", "us-central1", "")
    assert k["service_id"] == "generativelanguage.googleapis.com"
    assert k["endpoint"] == "https://generativelanguage.googleapis.com"


def test_parse_service_usage_quotas_filters_region_and_model():
    sample_metrics = [
        {
            "metric": "aiplatform.googleapis.com/generate_content_requests_per_minute_per_project_per_base_model",
            "displayName": "Generate content requests per minute per project per base model",
            "consumerQuotaLimits": [
                {
                    "unit": "1/min/{project}/{region}/{base_model}",
                    "quotaBuckets": [
                        {
                            "effectiveLimit": "60",
                            "defaultLimit": "60",
                            "dimensions": {"region": "us-central1", "base_model": "gemini-2.5-flash"},
                        },
                        {
                            "effectiveLimit": "10",
                            "defaultLimit": "10",
                            "dimensions": {"region": "europe-west4", "base_model": "gemini-2.5-flash"},
                        },
                        {
                            "effectiveLimit": "30",
                            "defaultLimit": "30",
                            "dimensions": {"region": "us-central1", "base_model": "gemini-1.5-pro"},
                        },
                    ],
                }
            ],
        },
        {
            "metric": "aiplatform.googleapis.com/custom_training_cpus",
            "displayName": "Custom training CPUs",
            "consumerQuotaLimits": [
                {"unit": "1/{project}/{region}", "quotaBuckets": [{"effectiveLimit": "20"}]}
            ],
        },
    ]

    filtered = q.parse_service_usage_quotas(
        sample_metrics,
        location="us-central1",
        model="gemini-2.5-flash",
        all_quotas=False,
    )
    assert len(filtered) == 1
    assert filtered[0]["effective_limit"] == "60"
    assert filtered[0]["period"] == "per minute"

    unfiltered = q.parse_service_usage_quotas(
        sample_metrics,
        location="us-central1",
        model="gemini-2.5-flash",
        all_quotas=True,
    )
    assert len(unfiltered) == 4


def test_collect_report_vertex_mocked_remote(tmp_path):
    adc_file = tmp_path / "application_default_credentials.json"
    adc_file.write_text(
        json.dumps({"type": "authorized_user", "quota_project_id": "work-proj-123", "refresh_token": "SECRET"}),
        encoding="utf-8",
    )

    env = {
        "LLM_PROVIDER": "vertexai",
        "GOOGLE_CLOUD_PROJECT": "work-proj-123",
        "GOOGLE_CLOUD_LOCATION": "us-central1",
        "GEMINI_MODEL": "gemini-2.5-flash",
        "GOOGLE_APPLICATION_CREDENTIALS": str(adc_file),
    }

    with (
        patch.dict("os.environ", env, clear=True),
        patch.object(q, "inspect_gcloud_cli", return_value={"installed": True, "path": "gcloud", "account": "me@work.org", "project": "work-proj-123", "error": None}),
        patch.object(q, "get_adc_token", return_value=("fake-token", "work-proj-123", None)),
        patch.object(q, "check_dns", return_value=[{"host": "oauth2.googleapis.com", "ok": True, "addresses": ["1.2.3.4"], "error": None, "seconds": 0.01}]),
        patch.object(q, "get_token_identity", return_value={"email": "me@work.org", "error": None}),
        patch.object(q, "get_project_info", return_value={"http_status": 200, "error": None, "project_id": "work-proj-123", "name": "Work Lab", "project_number": "42", "state": "ACTIVE"}),
        patch.object(q, "check_iam_permissions", return_value={"http_status": 200, "error": None, "results": [{"permission": "aiplatform.endpoints.predict", "meaning": "x", "granted": True}, {"permission": "serviceusage.quotas.get", "meaning": "y", "granted": False}]}),
        patch.object(q, "check_vertex_model", return_value={"ok": True, "http_status": 200, "error": None, "total_tokens": 1}),
        patch.object(q, "check_enabled_services", return_value=[{"service_id": "aiplatform.googleapis.com", "label": "Vertex AI API", "state": "ENABLED", "http_status": 200, "error": None}]),
        patch.object(q, "fetch_vertex_quotas", return_value={"source": "serviceusage.v1beta1", "http_status": 200, "error": None, "total_metrics_scanned": 1, "quotas": [{"metric": "generate_content", "display_name": "Generate content RPM", "period": "per minute", "unit": "1/min", "effective_limit": "60", "default_limit": "60", "dimensions": {"region": "us-central1"}}]}),
        patch.object(q, "fetch_recent_usage", return_value={"last_1m": {"window_minutes": 1, "http_status": 200, "error": None, "total_requests": 2, "by_status": {"200": 2}}}),
    ):
        report = q.collect_report(offline=False)

    serialized = json.dumps(report)
    assert "SECRET" not in serialized
    assert "fake-token" not in serialized
    assert report["config"]["service_id"] == "aiplatform.googleapis.com"
    assert report["config"]["live_robot_auth_allowed"] is True
    assert report["local_gcloud_adc"]["adc_file"]["type"] == "authorized_user"
    assert report["remote_checks"]["adc_token_ok"] is True
    assert report["remote_checks"]["recent_usage"]["last_1m"]["total_requests"] == 2
    levels = {item["level"] for item in report["summary"]}
    assert "FAIL" not in levels
    messages = " ".join(item["message"] for item in report["summary"])
    assert "Work Lab" in messages
    assert "serviceusage.quotas.get" in messages


def test_summarize_time_series_groups_by_status_and_method():
    series = [
        {
            "metric": {"labels": {"response_code": "200"}},
            "resource": {"labels": {"method": "google.cloud.aiplatform.v1.PredictionService.GenerateContent"}},
            "points": [{"value": {"int64Value": "7"}}, {"value": {"int64Value": "3"}}],
        },
        {
            "metric": {"labels": {"response_code": "429"}},
            "resource": {"labels": {"method": "google.cloud.aiplatform.v1.PredictionService.GenerateContent"}},
            "points": [{"value": {"int64Value": "2"}}],
        },
    ]
    total, by_status, by_method = q.summarize_time_series(series)
    assert total == 12
    assert by_status == {"200": 10, "429": 2}
    assert by_method == {"GenerateContent": 12}


def test_check_api_key_models_finds_model_and_never_leaks_key():
    payload = {"models": [{"name": "models/gemini-2.5-flash", "inputTokenLimit": 1048576, "outputTokenLimit": 65536}]}
    with patch.object(q, "_send", return_value=(200, payload, None)) as send:
        ok = q.check_api_key_models("AIzaSECRETKEY123", "", "gemini-2.5-flash")
    assert ok["key_valid"] is True and ok["configured_model_found"] is True
    assert ok["configured_model"]["input_token_limit"] == 1048576
    url = send.call_args.args[1]
    assert "AIzaSECRETKEY123" not in url  # key goes in a header, not the URL

    with patch.object(q, "_send", return_value=(400, {}, "API key not valid: AIzaSECRETKEY123")):
        bad = q.check_api_key_models("AIzaSECRETKEY123", "", "gemini-2.5-flash")
    assert bad["key_valid"] is False
    assert "AIzaSECRETKEY123" not in bad["error"]


def test_iam_permissions_falls_back_to_one_at_a_time_on_400():
    def fake_request(method, url, token, project, *, json_body=None, **_):
        perms = json_body["permissions"]
        if len(perms) > 1:
            return 400, {}, "Permission X is not valid for this resource."
        if perms[0] == "serviceusage.services.enable":
            return 400, {}, "not valid"
        if perms[0] == "aiplatform.endpoints.predict":
            return 200, {"permissions": perms}, None
        return 200, {}, None

    with patch.object(q, "_gcp_request", side_effect=fake_request):
        result = q.check_iam_permissions("work-proj-123", "fake-token")
    granted = {r["permission"]: r["granted"] for r in result["results"]}
    assert result["error"] is None
    assert granted["aiplatform.endpoints.predict"] is True
    assert granted["serviceusage.quotas.get"] is False
    assert granted["serviceusage.services.enable"] is None


def test_api_key_summary_reports_missing_model():
    report = {
        "config": {"llm_provider": "api-key", "gemini_model": "gemini-9", "google_api_key": "AIza***abcd"},
        "network": [],
        "api_key_check": {"checked": True, "key_valid": True, "configured_model_found": False},
    }
    summary = q.build_summary(report)
    assert summary[0]["level"] == "FAIL"
    assert "gemini-9" in summary[0]["message"]
