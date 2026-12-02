import json
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from scripts.maintenance import test_vertex_llm_burst as burst


class _FakeLLM:
    def __init__(self, mode="ok"):
        self.mode = mode
        self.calls = 0

    def invoke(self, payload):
        self.calls += 1
        if self.mode == "timeout":
            time.sleep(2.0)
        if self.mode == "fail_once" and self.calls == 2:
            raise ConnectionError("NameResolutionError: Failed to resolve us-central1-aiplatform.googleapis.com")
        return SimpleNamespace(
            content='{"call": 1, "status": "OK"}',
            usage_metadata={"input_tokens": 25, "output_tokens": 12},
            response_metadata={"finish_reason": "STOP"},
        )


def test_invoke_with_timeout_succeeds_and_times_out():
    ok_llm = _FakeLLM(mode="ok")
    resp = burst.invoke_with_timeout(ok_llm, "hi", timeout_seconds=5.0)
    assert "OK" in resp.content

    slow_llm = _FakeLLM(mode="timeout")
    with pytest.raises(TimeoutError, match="hard deadline"):
        burst.invoke_with_timeout(slow_llm, "hi", timeout_seconds=0.1)


def test_run_burst_dry_run_creates_logs(tmp_path):
    args = burst.parse_args(["--calls", "3", "--interval", "0", "--dry-run", "--output", str(tmp_path)])
    rc = burst.run_burst(args)
    assert rc == 0
    assert (tmp_path / "run.log").is_file()
    assert (tmp_path / "summary.txt").is_file()
    assert (tmp_path / "events.jsonl").is_file()
    lines = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    call_events = [e for e in lines if e.get("event") == "call_result"]
    assert len(call_events) == 3


def test_run_burst_mocked_failure_triggers_diagnostics(tmp_path):
    fake_llm = _FakeLLM(mode="fail_once")
    args = burst.parse_args(["--calls", "3", "--interval", "0", "--timeout", "5", "--output", str(tmp_path)])
    with (
        patch.dict("os.environ", {"LLM_PROVIDER": "vertexai", "GOOGLE_CLOUD_PROJECT": "proj-1", "GOOGLE_CLOUD_LOCATION": "us-central1"}, clear=True),
        patch.object(burst, "quick_dns_probe", return_value=[{"host": "us-central1-aiplatform.googleapis.com", "ok": True, "ms": 4.2, "ips": ["142.250.0.1"], "error": None}]),
        patch.object(burst, "quick_tcp_tls_probe", return_value=[{"host": "us-central1-aiplatform.googleapis.com", "ok": True, "tcp_ms": 12.0, "tls_ms": 20.0, "cipher": "TLS_AES_256_GCM_SHA384", "error": None}]),
        patch.object(burst, "quick_adc_probe", return_value={"ok": True, "ms": 30.0, "detected_project": "proj-1", "expiry_utc": "2026-12-02T16:00:00", "error": None}),
        patch.object(burst.Config, "get_llm", return_value=fake_llm),
        patch.object(burst.NetworkDiagnostics, "inspect", return_value={"classification": {"category": "dns_resolution_failure"}, "connectivity": "still_failing", "process_scope": "both"}) as mock_inspect,
    ):
        rc = burst.run_burst(args)

    assert rc == 1
    assert mock_inspect.call_count == 1
    summary = (tmp_path / "summary.txt").read_text(encoding="utf-8")
    assert "Succeeded        : 2" in summary
    assert "Failed / Timeout : 1" in summary
    assert "dns_resolution_failure: 1" in summary
