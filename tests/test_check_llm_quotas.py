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
