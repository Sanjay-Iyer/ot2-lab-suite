"""Read-only check of which Google LLM service this laptop uses, which account it
signs in as, what that account may do on the project, and what quotas and recent
usage the project has.

Run from the repo root (any conda env that has google-auth + requests):
    python scripts/maintenance/check_llm_quotas.py
    python scripts/maintenance/check_llm_quotas.py --provider vertexai
    python scripts/maintenance/check_llm_quotas.py --all-quotas
    python scripts/maintenance/check_llm_quotas.py --offline
    python scripts/maintenance/check_llm_quotas.py --json

Safety: never touches the OT-2, never sends a generation prompt, never prints
secrets. The only model calls are Vertex AI countTokens (Vertex path) and the
Gemini models.list (API-key path); neither generates text or is billed.
Exit code is 1 when any summary line is FAIL, else 0.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode, urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import requests

from src.core.config import Config
from scripts.maintenance.vertex_capacity_info import error_evidence, quota_mechanism, fetch_cloud_quotas, fetch_model_metrics, fetch_quota_metrics

SERVICES_TO_CHECK = (
    ("aiplatform.googleapis.com", "Vertex AI API"),
    ("generativelanguage.googleapis.com", "Generative Language API (Gemini API-key service)"),
    ("cloudquotas.googleapis.com", "Cloud Quotas API"),
    ("monitoring.googleapis.com", "Cloud Monitoring API"),
)

# Permission -> what it lets you do (and the role that usually grants it).
PERMISSIONS_TO_CHECK = (
    ("aiplatform.endpoints.predict", "call Gemini through Vertex AI (Vertex AI User)"),
    ("resourcemanager.projects.get", "see the project in the console (Browser / Viewer)"),
    ("serviceusage.services.list", "list enabled APIs (Service Usage Viewer)"),
    ("serviceusage.services.use", "bill API calls to the project (Service Usage Consumer)"),
    ("serviceusage.quotas.get", "view quotas (Quota Viewer / Service Usage Viewer)"),
    ("monitoring.timeSeries.list", "view API request metrics (Monitoring Viewer)"),
    ("serviceusage.services.enable", "enable APIs (Service Usage Admin / Owner)"),
)

QUOTA_KEYWORDS = ("generate_content", "online_prediction", "gemini", "token")

USAGE_WINDOWS = (("last_1h", 60, "Last 1 hour  "), ("last_24h", 1440, "Last 24 hours"), ("last_7d", 10080, "Last 7 days  "))


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def mask_secret(value: str) -> str:
    if not value:
        return "(not set)"
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}***{value[-4:]}"


def redact_proxy_url(value: str) -> str:
    if not value:
        return "(not set)"
    parsed = urlparse(value)
    if parsed.username or parsed.password:
        host = parsed.hostname or ""
        port = f":{parsed.port}" if parsed.port else ""
        return f"{parsed.scheme}://***@{host}{port}"
    return value


def _redact(text: str, *secrets: str) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def vertex_host(location: str) -> str:
    if location.lower() == "global":
        return "aiplatform.googleapis.com"
    return f"{location}-aiplatform.googleapis.com"


def expected_service_info(provider: str, location: str, base_url: str) -> dict[str, str]:
    if provider == "vertexai":
        return {
            "service_id": "aiplatform.googleapis.com",
            "service_name": "Vertex AI API",
            "endpoint": f"https://{vertex_host(location)}",
            "auth_mechanism": "gcloud ADC / OAuth 2.0 Bearer token",
        }
    return {
        "service_id": "generativelanguage.googleapis.com",
        "service_name": "Generative Language API",
        "endpoint": base_url or "https://generativelanguage.googleapis.com",
        "auth_mechanism": "GOOGLE_API_KEY (static API key)",
    }


# ---------------------------------------------------------------------------
# Local (offline) inspection
# ---------------------------------------------------------------------------

def find_adc_path() -> tuple[Path, str]:
    env_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if env_path:
        return Path(env_path), "GOOGLE_APPLICATION_CREDENTIALS"
    if os.name == "nt":
        appdata = os.getenv("APPDATA", "")
        if appdata:
            return Path(appdata) / "gcloud" / "application_default_credentials.json", "default Windows ADC path"
    return Path.home() / ".config" / "gcloud" / "application_default_credentials.json", "default POSIX ADC path"


def inspect_adc_file() -> dict[str, Any]:
    adc_path, source = find_adc_path()
    info: dict[str, Any] = {
        "path": str(adc_path),
        "source": source,
        "exists": adc_path.is_file(),
        "type": None,
        "quota_project_id": None,
        "client_email": None,
        "error": None,
    }
    if not info["exists"]:
        return info
    try:
        data = json.loads(adc_path.read_text(encoding="utf-8"))
        info["type"] = data.get("type")
        info["quota_project_id"] = data.get("quota_project_id")
        # Service account files carry client_email; user authorized_user files do not.
        info["client_email"] = data.get("client_email")
    except Exception as exc:
        info["error"] = f"Could not parse ADC JSON: {exc}"
    return info


def inspect_gcloud_cli(timeout: int = 8) -> dict[str, Any]:
    gcloud_bin = shutil.which("gcloud") or shutil.which("gcloud.cmd")
    result: dict[str, Any] = {
        "installed": bool(gcloud_bin),
        "path": gcloud_bin,
        "account": None,
        "project": None,
        "error": None,
    }
    if not gcloud_bin:
        return result
    try:
        proc = subprocess.run(
            [gcloud_bin, "config", "list", "--format=json"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            result["error"] = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:300]
            return result
        cfg = json.loads(proc.stdout or "{}")
        core = cfg.get("core", {}) if isinstance(cfg, dict) else {}
        result["account"] = core.get("account")
        result["project"] = core.get("project")
    except Exception as exc:
        result["error"] = str(exc)
    return result


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------

def check_dns(hosts: list[str]) -> list[dict[str, Any]]:
    results = []
    for host in hosts:
        start = time.monotonic()
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            addresses = sorted({info[4][0] for info in infos})
            results.append({"host": host, "ok": True, "addresses": addresses[:3], "error": None,
                            "seconds": round(time.monotonic() - start, 2)})
        except OSError as exc:
            results.append({"host": host, "ok": False, "addresses": [], "error": str(exc),
                            "seconds": round(time.monotonic() - start, 2)})
    return results


def hosts_for(provider: str, location: str, base_url: str) -> list[str]:
    if provider == "vertexai":
        hosts = ["oauth2.googleapis.com", vertex_host(location), "serviceusage.googleapis.com"]
    else:
        hosts = [urlparse(base_url).hostname or "generativelanguage.googleapis.com"] if base_url else [
            "generativelanguage.googleapis.com"
        ]
    return list(dict.fromkeys(hosts))


# ---------------------------------------------------------------------------
# Google Cloud REST calls (Vertex / ADC path)
# ---------------------------------------------------------------------------

def get_adc_token() -> tuple[str | None, str | None, str | None]:
    """Return (access_token, detected_project, error_message) without printing secrets."""
    try:
        import google.auth
        from google.auth.transport.requests import Request
    except ImportError:
        return None, None, "google-auth is not installed in this Python environment."

    try:
        creds, detected_project = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        creds.refresh(Request())
        token = getattr(creds, "token", None)
        if not token:
            return None, detected_project, "ADC refresh succeeded but returned no access token."
        return token, detected_project, None
    except Exception as exc:
        return None, None, str(exc)


def get_token_identity(token: str, timeout: int = 10) -> dict[str, Any]:
    """Which Google account the ADC token belongs to (can differ from `gcloud config` account)."""
    try:
        resp = requests.post(
            "https://oauth2.googleapis.com/tokeninfo",
            data={"access_token": token},
            timeout=timeout,
        )
        payload = resp.json()
    except Exception as exc:
        return {"email": None, "error": f"{type(exc).__name__}: {exc}"}
    if resp.status_code >= 400:
        return {"email": None, "error": str(payload.get("error_description") or f"HTTP {resp.status_code}")}
    return {"email": payload.get("email"), "error": None}


def _send(
    method: str,
    url: str,
    headers: dict[str, str],
    params: dict[str, Any] | None,
    json_body: Any,
    timeout: int,
) -> tuple[int, Any, str | None]:
    try:
        resp = requests.request(method, url, headers=headers, params=params, json=json_body, timeout=timeout)
    except Exception as exc:
        return 0, None, f"{type(exc).__name__}: {exc}"
    try:
        payload = resp.json()
    except ValueError:
        payload = resp.text[:400]
    if resp.status_code >= 400:
        err_msg = None
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            err_msg = payload["error"].get("message")
        return resp.status_code, payload, err_msg or f"HTTP {resp.status_code}"
    return resp.status_code, payload, None


def _gcp_request(
    method: str,
    url: str,
    token: str,
    project: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: Any = None,
    timeout: int = 10,
) -> tuple[int, Any, str | None]:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if project:
        headers["x-goog-user-project"] = project
    status, payload, err = _send(method, url, headers, params, json_body, timeout)
    if status == 403 and project and "USER_PROJECT_DENIED" in json.dumps(payload or ""):
        # No serviceusage.services.use on the project: retry without billing the call to it.
        headers.pop("x-goog-user-project", None)
        retry = _send(method, url, headers, params, json_body, timeout)
        if retry[2] is None:
            return retry
    return status, payload, err


def _gcp_get(
    url: str,
    token: str,
    project: str,
    params: dict[str, Any] | None = None,
    timeout: int = 10,
) -> tuple[int, Any, str | None]:
    return _gcp_request("GET", url, token, project, params=params, timeout=timeout)


def get_project_info(project: str, token: str, timeout: int = 10) -> dict[str, Any]:
    url = f"https://cloudresourcemanager.googleapis.com/v1/projects/{quote(project, safe='')}"
    status, payload, err = _gcp_get(url, token, project, timeout=timeout)
    if err or not isinstance(payload, dict):
        return {"http_status": status, "error": err or "unexpected response"}
    return {
        "http_status": status,
        "error": None,
        "project_id": payload.get("projectId"),
        "name": payload.get("name"),
        "project_number": payload.get("projectNumber"),
        "state": payload.get("lifecycleState"),
    }


def check_iam_permissions(project: str, token: str, timeout: int = 10) -> dict[str, Any]:
    """Ask Google which of PERMISSIONS_TO_CHECK the caller holds (needs no admin rights)."""
    url = f"https://cloudresourcemanager.googleapis.com/v1/projects/{quote(project, safe='')}:testIamPermissions"
    wanted = [perm for perm, _ in PERMISSIONS_TO_CHECK]
    status, payload, err = _gcp_request(
        "POST", url, token, project, json_body={"permissions": wanted}, timeout=timeout
    )
    granted: set[str] = set()
    unknown: set[str] = set()
    if err and status == 400:
        # One unsupported permission fails the whole batch; test them one at a time.
        for perm in wanted:
            _, single, single_err = _gcp_request(
                "POST", url, token, project, json_body={"permissions": [perm]}, timeout=timeout
            )
            if single_err:
                unknown.add(perm)
            elif isinstance(single, dict) and perm in (single.get("permissions") or []):
                granted.add(perm)
        if len(unknown) < len(wanted):
            err, status = None, 200
    elif not err and isinstance(payload, dict):
        granted = set(payload.get("permissions") or [])
    if err:
        return {"http_status": status, "error": err, "results": []}
    results = [
        {"permission": perm, "meaning": meaning, "granted": None if perm in unknown else perm in granted}
        for perm, meaning in PERMISSIONS_TO_CHECK
    ]
    return {"http_status": status, "error": None, "results": results}


def check_enabled_services(project: str, token: str, timeout: int = 10) -> list[dict[str, Any]]:
    results = []
    for svc_id, label in SERVICES_TO_CHECK:
        url = f"https://serviceusage.googleapis.com/v1/projects/{quote(project, safe='')}/services/{svc_id}"
        status, payload, err = _gcp_get(url, token, project, timeout=timeout)
        state = payload.get("state") if isinstance(payload, dict) else None
        results.append(
            {
                "service_id": svc_id,
                "label": label,
                "state": state or ("ERROR" if err else "UNKNOWN"),
                "http_status": status,
                "error": err,
                "error_evidence": error_evidence(payload, status) if err else None,
            }
        )
    return results


def _vertex_model_hint(status: int, payload: Any, err: str, location: str) -> str:
    text = f"{err} {json.dumps(payload) if payload else ''}"
    if status == 0:
        return "Could not reach the Vertex endpoint (network / DNS / proxy)."
    if "SERVICE_DISABLED" in text or "has not been used in project" in text:
        return "Vertex AI API is disabled on this project; a project Owner must enable aiplatform.googleapis.com."
    if status == 401:
        return "ADC token rejected. Run: gcloud auth application-default login"
    if status == 403:
        return "This account lacks the Vertex AI User role (aiplatform.endpoints.predict) on this project."
    if status == 404:
        return (
            f"Model not found in location '{location}'. Check GEMINI_MODEL spelling, "
            "or try GOOGLE_CLOUD_LOCATION=global."
        )
    if status == 429:
        return "Quota / shared capacity exhausted right now (HTTP 429). Wait and retry."
    return ""


def check_vertex_model(
    project: str,
    token: str,
    *,
    location: str,
    model: str,
    timeout: int = 15,
) -> dict[str, Any]:
    """countTokens on the configured model: proves access end to end without generating anything."""
    url = (
        f"https://{vertex_host(location)}/v1/projects/{quote(project, safe='')}"
        f"/locations/{quote(location, safe='')}/publishers/google/models/{quote(model, safe='')}:countTokens"
    )
    body = {"contents": [{"role": "user", "parts": [{"text": "ping"}]}]}
    status, payload, err = _gcp_request("POST", url, token, project, json_body=body, timeout=timeout)
    if err:
        return {"ok": False, "http_status": status, "error": err,
                "hint": _vertex_model_hint(status, payload, err, location)}
    total = payload.get("totalTokens") if isinstance(payload, dict) else None
    return {"ok": True, "http_status": status, "error": None, "total_tokens": total}


def _unit_period_label(unit: str) -> str:
    u = (unit or "").lower()
    if "/min" in u:
        return "per minute"
    if "/h" in u or "/hour" in u:
        return "per hour"
    if "/d" in u or "/day" in u:
        return "per day"
    if "/s" in u:
        return "per second"
    return unit or "unknown unit"


def parse_service_usage_quotas(
    metrics: list[dict[str, Any]],
    *,
    location: str,
    model: str,
    all_quotas: bool,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    loc_lower = location.lower()
    model_lower = model.lower()

    for m in metrics:
        metric_name = str(m.get("metric", ""))
        display_name = str(m.get("displayName", ""))
        haystack = f"{metric_name} {display_name}".lower()
        if not all_quotas and not any(kw in haystack for kw in QUOTA_KEYWORDS):
            continue

        for limit in m.get("consumerQuotaLimits", []) or []:
            unit = str(limit.get("unit", ""))
            for bucket in limit.get("quotaBuckets", []) or []:
                dims = bucket.get("dimensions", {}) or {}
                dim_region = str(dims.get("region", "") or dims.get("location", "")).lower()
                dim_model = str(dims.get("base_model", "") or dims.get("model", "")).lower()

                if not all_quotas:
                    if dim_region and loc_lower and dim_region != loc_lower:
                        continue
                    if dim_model and model_lower and model_lower not in dim_model and dim_model not in model_lower:
                        continue

                rows.append(
                    {
                        "metric": metric_name,
                        "display_name": display_name,
                        "period": _unit_period_label(unit),
                        "unit": unit,
                        "effective_limit": bucket.get("effectiveLimit"),
                        "default_limit": bucket.get("defaultLimit"),
                        "dimensions": dims,
                    }
                )
    return rows


def fetch_vertex_quotas(
    project: str,
    token: str,
    *,
    location: str,
    model: str,
    all_quotas: bool = False,
    timeout: int = 10,
) -> dict[str, Any]:
    url = (
        f"https://serviceusage.googleapis.com/v1beta1/projects/"
        f"{quote(project, safe='')}/services/aiplatform.googleapis.com/consumerQuotaMetrics"
    )
    all_metrics: list[dict[str, Any]] = []
    page_token: str | None = None
    for _ in range(5):  # cap pagination for speed
        params: dict[str, Any] = {"pageSize": 200}
        if page_token:
            params["pageToken"] = page_token
        status, payload, err = _gcp_get(url, token, project, params=params, timeout=timeout)
        if err:
            return {"source": "serviceusage.v1beta1", "http_status": status, "error": err, "error_evidence": error_evidence(payload,status), "quotas": []}
        if isinstance(payload, dict):
            all_metrics.extend(payload.get("metrics", []) or [])
            page_token = payload.get("nextPageToken")
        else:
            page_token = None
        if not page_token:
            break

    parsed = parse_service_usage_quotas(
        all_metrics,
        location=location,
        model=model,
        all_quotas=all_quotas,
    )
    return {
        "source": "serviceusage.v1beta1",
        "http_status": 200,
        "error": None,
        "total_metrics_scanned": len(all_metrics),
        "quotas": parsed,
    }


def _monitoring_params(service_id: str, start: dt.datetime, end: dt.datetime, minutes: int, aggregate: bool) -> dict[str, Any]:
    params: dict[str, Any] = {
        "filter": (
            'metric.type="serviceruntime.googleapis.com/api/request_count" '
            'AND resource.type="consumed_api" '
            f'AND resource.labels.service="{service_id}"'
        ),
        "interval.startTime": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "interval.endTime": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if aggregate:
        params.update(
            {
                "aggregation.alignmentPeriod": f"{minutes * 60}s",
                "aggregation.perSeriesAligner": "ALIGN_SUM",
                "aggregation.crossSeriesReducer": "REDUCE_SUM",
                "aggregation.groupByFields": ["metric.label.response_code", "resource.label.method"],
            }
        )
    return params


def _point_count(point: dict[str, Any]) -> int:
    value = point.get("value", {}) or {}
    raw = value.get("int64Value", value.get("doubleValue", 0)) or 0
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return 0


def summarize_time_series(series_list: list[dict[str, Any]]) -> tuple[int, dict[str, int], dict[str, int]]:
    total = 0
    by_status: dict[str, int] = {}
    by_method: dict[str, int] = {}
    for series in series_list:
        code = str((series.get("metric", {}).get("labels", {}) or {}).get("response_code", "unknown"))
        method = str((series.get("resource", {}).get("labels", {}) or {}).get("method", "unknown"))
        method = method.rsplit(".", 1)[-1]  # google.cloud.aiplatform.v1.PredictionService.GenerateContent
        count = sum(_point_count(pt) for pt in series.get("points", []) or [])
        total += count
        by_status[code] = by_status.get(code, 0) + count
        by_method[method] = by_method.get(method, 0) + count
    return total, by_status, by_method


def _sum_monitoring_window(
    project: str,
    token: str,
    service_id: str,
    minutes: int,
    timeout: int = 10,
) -> dict[str, Any]:
    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(minutes=minutes)
    url = f"https://monitoring.googleapis.com/v3/projects/{quote(project, safe='')}/timeSeries"
    status, err = 0, None
    series_list: list[dict[str, Any]] = []
    for aggregate in (True, False):  # fall back to raw points if the aggregation is rejected
        series_list, page_token = [], None
        for _ in range(10):
            params = _monitoring_params(service_id, start, end, minutes, aggregate)
            if page_token:
                params["pageToken"] = page_token
            status, payload, err = _gcp_get(url, token, project, params=params, timeout=timeout)
            if err or not isinstance(payload, dict):
                break
            series_list.extend(payload.get("timeSeries", []) or [])
            page_token = payload.get("nextPageToken")
            if not page_token:
                break
        if not err or status != 400:
            break
    if err:
        return {"window_minutes": minutes, "http_status": status, "error": err,
                "total_requests": None, "by_status": {}, "by_method": {}}
    total, by_status, by_method = summarize_time_series(series_list)
    return {"window_minutes": minutes, "http_status": 200, "error": None,
            "total_requests": total, "by_status": by_status, "by_method": by_method}


def fetch_recent_usage(project: str, token: str, service_id: str, timeout: int = 10) -> dict[str, Any]:
    windows: dict[str, Any] = {}
    for label, minutes, _ in USAGE_WINDOWS:
        windows[label] = _sum_monitoring_window(project, token, service_id, minutes, timeout=timeout)
        if windows[label].get("http_status") in (401, 403):
            break  # same answer for every window
    return windows


# ---------------------------------------------------------------------------
# API-key path
# ---------------------------------------------------------------------------

def check_api_key_models(api_key: str, base_url: str, model: str, timeout: int = 10) -> dict[str, Any]:
    """List the models GOOGLE_API_KEY can see (no generation) and look for GEMINI_MODEL."""
    if not api_key:
        return {"checked": False, "key_valid": None, "error": "GOOGLE_API_KEY is not set."}
    url = f"{(base_url or 'https://generativelanguage.googleapis.com').rstrip('/')}/v1beta/models"
    headers = {"x-goog-api-key": api_key, "Accept": "application/json"}
    models: list[dict[str, Any]] = []
    page_token: str | None = None
    for _ in range(5):
        params: dict[str, Any] = {"pageSize": 1000}
        if page_token:
            params["pageToken"] = page_token
        status, payload, err = _send("GET", url, headers, params, None, timeout)
        if err:
            return {"checked": True, "key_valid": False if status in (400, 401, 403) else None,
                    "http_status": status, "error": _redact(err, api_key)}
        models.extend(payload.get("models", []) if isinstance(payload, dict) else [])
        page_token = payload.get("nextPageToken") if isinstance(payload, dict) else None
        if not page_token:
            break

    def short(name: str) -> str:
        return name.split("/", 1)[1] if name.startswith("models/") else name

    match = next((m for m in models if short(str(m.get("name", ""))) == model), None)
    gemini_names = sorted(short(str(m.get("name", ""))) for m in models if "gemini" in str(m.get("name", "")))
    return {
        "checked": True,
        "key_valid": True,
        "http_status": 200,
        "error": None,
        "model_count": len(models),
        "configured_model_found": match is not None,
        "configured_model": None if match is None else {
            "display_name": match.get("displayName"),
            "input_token_limit": match.get("inputTokenLimit"),
            "output_token_limit": match.get("outputTokenLimit"),
        },
        "gemini_models": gemini_names,
    }


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def console_urls(provider: str, project: str) -> dict[str, str]:
    if provider != "vertexai" or not project:
        return {
            "api_keys_and_their_projects": "https://aistudio.google.com/apikey",
            "gemini_api_rate_limits_doc": "https://ai.google.dev/gemini-api/docs/rate-limits",
        }
    q = urlencode({"project": project})
    return {
        "vertex_api_page": f"https://console.cloud.google.com/apis/library/aiplatform.googleapis.com?{q}",
        "enabled_apis": f"https://console.cloud.google.com/apis/dashboard?{q}",
        "vertex_quotas": f"https://console.cloud.google.com/iam-admin/quotas?{q}&pageState=(%22allQuotasTable%22:(%22f%22:%22%255B%257B_22k_22_3A_22_22_2C_22t_22_3A10_2C_22v_22_3A_22_5C_22aiplatform.googleapis.com_5C_22_22%257D%255D%22))",
        "vertex_api_metrics": f"https://console.cloud.google.com/apis/api/aiplatform.googleapis.com/metrics?{q}",
        "iam_members": f"https://console.cloud.google.com/iam-admin/iam?{q}",
    }


def build_summary(report: dict[str, Any]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []

    def add(level: str, message: str) -> None:
        items.append({"level": level, "message": message})

    cfg = report["config"]
    for entry in report.get("network") or []:
        if not entry["ok"]:
            add("FAIL", f"DNS lookup failed for {entry['host']}: {entry['error']}")

    if cfg["llm_provider"] != "vertexai":
        key = report.get("api_key_check") or {}
        model = cfg["gemini_model"]
        if cfg["google_api_key"] == "(not set)":
            add("FAIL", "GOOGLE_API_KEY is not set in .env.")
        elif key.get("key_valid"):
            if key.get("configured_model_found"):
                add("OK", f"GOOGLE_API_KEY works and can use GEMINI_MODEL={model}.")
            else:
                add("FAIL", f"GOOGLE_API_KEY works but GEMINI_MODEL={model} is not in its model list.")
        elif key.get("error"):
            add("FAIL", f"GOOGLE_API_KEY check failed: {key['error']}")
        add("INFO", "This is the Generative Language API (API key), not Vertex AI. Its RPM/RPD limits and "
                    "free vs paid tier are not exposed by any API: open https://aistudio.google.com/apikey to see "
                    "which Cloud project the key belongs to and its tier.")
        return items

    project = cfg["google_cloud_project"]
    if not project:
        add("FAIL", "GOOGLE_CLOUD_PROJECT is not set in .env.")
        return items
    local = report["local_gcloud_adc"]
    if not local["adc_file"]["exists"]:
        add("FAIL", "No ADC credentials file. Run: gcloud auth application-default login")
    if local["project_mismatch"]:
        add("WARN", f"gcloud default project ({local['gcloud_cli']['project']}) differs from .env "
                    f"GOOGLE_CLOUD_PROJECT ({project}). The lab scripts use the .env one.")

    remote = report["remote_checks"]
    if remote.get("skipped"):
        add("INFO", f"Remote checks skipped: {remote.get('reason')}")
        return items
    if not remote.get("adc_token_ok"):
        add("FAIL", f"Could not get an ADC token ({remote.get('error')}). "
                    "Run: gcloud auth application-default login")
        return items

    email = (remote.get("adc_identity") or {}).get("email")
    if email:
        add("INFO", f"Python calls Google as {email} (the ADC login). That account needs access to {project}.")

    pinfo = remote.get("project_info") or {}
    if pinfo.get("error"):
        add("WARN", f"Cannot read project '{project}' ({pinfo['error']}). Either the ID is wrong or this "
                    "account has no Browser/Viewer role on it.")
    elif pinfo:
        add("OK", f"Project ID '{project}' is named '{pinfo.get('name')}' (number {pinfo.get('project_number')}). "
                  "Pick that name in the console's top-left project picker.")

    services = {s["service_id"]: s for s in remote.get("enabled_services") or []}
    vertex = services.get("aiplatform.googleapis.com")
    if vertex and vertex["state"] == "ENABLED":
        add("OK", "Vertex AI API (aiplatform.googleapis.com) is ENABLED on this project.")
    elif vertex and vertex["state"] == "DISABLED":
        add("FAIL", "Vertex AI API is DISABLED on this project. A project Owner must enable aiplatform.googleapis.com.")
    elif vertex:
        add("WARN", f"Could not read whether Vertex AI API is enabled ({vertex.get('error')}). "
                    "Inspect structured error reasons; a generic 403 does not distinguish disabled APIs from permission or policy restrictions.")

    perm_info = remote.get("permissions") or {}
    perms = {r["permission"]: r["granted"] for r in perm_info.get("results", [])}
    if perms:
        if perms.get("aiplatform.endpoints.predict") is False:
            add("FAIL", "This account lacks aiplatform.endpoints.predict (Vertex AI User role) on the project.")
        missing = [p for p in ("serviceusage.services.list", "serviceusage.quotas.get", "monitoring.timeSeries.list")
                   if perms.get(p) is False]
        if missing:
            add("WARN", f"Missing view permissions ({', '.join(missing)}): the console can hide the Vertex AI API, "
                        "its quotas or its metrics from you even when calls work. Ask the project admin for "
                        "Service Usage Viewer + Monitoring Viewer if you need to see them.")
    elif perm_info.get("error"):
        add("WARN", f"Could not test IAM permissions ({perm_info['error']}).")

    model_check = remote.get("model_check") or {}
    if model_check.get("ok"):
        add("OK", f"Vertex AI answered countTokens for {cfg['gemini_model']} in {cfg['google_cloud_location']}. "
                  "This verifies that operation, not generation throughput or unrestricted permissions.")
    elif model_check:
        add("FAIL", f"Vertex AI model check failed (HTTP {model_check.get('http_status')}): "
                    f"{model_check.get('error')} {model_check.get('hint') or ''}".strip())

    quotas = remote.get("vertex_quotas") or {}
    if quotas.get("error"):
        add("WARN", f"Could not list Vertex AI quotas ({quotas['error']}).")
    elif not quotas.get("quotas"):
        add("INFO", "No fixed quota row matched; this does not establish unlimited capacity or the project's consumption option.")
    mechanism=report.get('quota_mechanism')
    if mechanism:
        add('INFO', f"Documented model eligibility: {mechanism['documented_model_eligibility']}. Project tier/PT purchase remains unverified.")
    for label,entry in (('Service Usage quotas',quotas),('Cloud Quotas',remote.get('cloud_quotas') or {})):
        detail=entry.get('error_evidence') or entry.get('evidence')
        if detail:
            add('WARN',f"{label}: {detail['classification']}; structured reasons={detail['reasons'] or 'not supplied'}. Original error retained.")
        elif entry.get('error'):
            add('WARN',f"{label}: unavailable ({entry['error']}). No quota conclusion inferred.")
    for label,window in (remote.get('recent_usage') or {}).items():
        if window.get('error'):continue
        codes=window.get('by_status') or {}
        add('INFO', f"{label}: {window.get('total_requests')} service-wide requests; HTTP codes {codes}. Includes non-generation methods; not a model-specific quota.")
    for window in remote.get('model_metrics') or []:
        for name,metric in window['metrics'].items():
            add('WARN' if metric.get('error') else 'INFO',f"{window['window_minutes']}m {name}: " + (f"unavailable ({metric['error']})" if metric.get('error') else f"observed total={metric['total']}; groups={metric['groups']}"))
    add('INFO','Access to metadata can be restricted independently of generation. A generic 403 does not establish disabled APIs or administrator intent.')
    return items


def collect_report(*, offline: bool = False, all_quotas: bool = False, timeout: int = 10, extended: bool = False) -> dict[str, Any]:
    provider = Config.get_llm_provider()
    project = Config.get_google_cloud_project()
    location = Config.get_google_cloud_location()
    model = Config.get_gemini_model()
    transport = Config.get_vertex_api_transport()
    api_key = os.getenv("GOOGLE_API_KEY", "")
    base_url = Config.GEMINI_BASE_URL
    service = expected_service_info(provider, location, base_url)
    live_gate_err = Config.live_robot_llm_auth_error()

    adc_info = inspect_adc_file()
    gcloud_info = inspect_gcloud_cli(timeout=min(timeout, 8))

    report: dict[str, Any] = {
        "config": {
            "llm_provider": provider,
            "service_id": service["service_id"],
            "service_name": service["service_name"],
            "endpoint": service["endpoint"],
            "auth_mechanism": service["auth_mechanism"],
            "gemini_model": model,
            "google_cloud_project": project or None,
            "google_cloud_location": location,
            "vertex_api_transport": transport if provider == "vertexai" else None,
            "google_api_key": mask_secret(api_key),
            "http_proxy": redact_proxy_url(os.getenv("HTTP_PROXY", "")),
            "https_proxy": redact_proxy_url(os.getenv("HTTPS_PROXY", "")),
            "live_robot_auth_allowed": not bool(live_gate_err),
            "live_robot_auth_note": live_gate_err or "ALLOWED (Vertex AI + project configured)",
        },
        "local_gcloud_adc": {
            "adc_file": adc_info,
            "gcloud_cli": gcloud_info,
            "project_mismatch": bool(
                project and gcloud_info.get("project") and project != gcloud_info.get("project")
            ),
        },
        "network": None,
        "api_key_check": None,
        "remote_checks": {"skipped": offline, "reason": "Requested --offline" if offline else None},
        "console_urls": console_urls(provider, project),
        "quota_mechanism": quota_mechanism(model) if provider == 'vertexai' else None,
    }

    if offline:
        report["summary"] = build_summary(report)
        return report

    report["network"] = check_dns(hosts_for(provider, location, base_url))

    if provider != "vertexai":
        report["api_key_check"] = check_api_key_models(api_key, base_url, model, timeout=timeout)
        report["remote_checks"] = {
            "skipped": True,
            "reason": "Provider is api-key. Project IAM / quota / usage checks apply to Vertex AI; "
                      "run with --provider vertexai to check a gcloud project.",
        }
    elif not project:
        report["remote_checks"] = {"skipped": True, "reason": "GOOGLE_CLOUD_PROJECT is not set in .env or environment."}
    else:
        token, adc_detected_project, token_err = get_adc_token()
        if token_err or not token:
            report["remote_checks"] = {
                "skipped": False,
                "adc_token_ok": False,
                "adc_detected_project": adc_detected_project,
                "error": token_err or "Unable to obtain ADC access token.",
            }
        else:
            report["remote_checks"] = {
                "skipped": False,
                "adc_token_ok": True,
                "adc_detected_project": adc_detected_project,
                "adc_identity": get_token_identity(token, timeout=timeout),
                "project_info": get_project_info(project, token, timeout=timeout),
                "permissions": check_iam_permissions(project, token, timeout=timeout),
                "enabled_services": check_enabled_services(project, token, timeout=timeout),
                "model_check": check_vertex_model(project, token, location=location, model=model,
                                                  timeout=max(timeout, 15)),
                "vertex_quotas": fetch_vertex_quotas(project, token, location=location, model=model,
                                                     all_quotas=all_quotas, timeout=timeout),
                "recent_usage": fetch_recent_usage(project, token, "aiplatform.googleapis.com", timeout=timeout),
            }
            if extended:
                remote=report['remote_checks']
                remote['cloud_quotas']=fetch_cloud_quotas(project,(remote['project_info'] or {}).get('project_number'),token,_gcp_get,location=location,model=model,timeout=timeout)
                remote['model_metrics']=[fetch_model_metrics(project,token,_gcp_get,location=location,model=model,minutes=m,timeout=timeout) for m in (60,1440)]
                remote['quota_metrics']=fetch_quota_metrics(project,token,_gcp_get,timeout=timeout)

    report["summary"] = build_summary(report)
    return report


def _print_quotas(qinfo: dict[str, Any], cfg: dict[str, Any]) -> None:
    if qinfo.get("error"):
        print(f"   Could not list quotas (HTTP {qinfo.get('http_status')}): {qinfo['error']}")
        return
    rows = qinfo.get("quotas", [])
    if not rows:
        print(f"   No quota rows matched region='{cfg['google_cloud_location']}' and model='{cfg['gemini_model']}' "
              f"(scanned {qinfo.get('total_metrics_scanned', 0)} metrics). Use --all-quotas to list everything.")
        return
    for row in rows[:25]:
        dims = ", ".join(f"{k}={v}" for k, v in (row.get("dimensions") or {}).items())
        limit_val = row.get("effective_limit")
        limit_disp = "unlimited" if str(limit_val) in ("-1", "None") else str(limit_val)
        print(f"   - {row['display_name'] or row['metric']}")
        print(f"     limit {limit_disp} {row['period']}  [{dims or 'project-wide'}]")
    if len(rows) > 25:
        print(f"   ... and {len(rows) - 25} more (use --json to see all).")


def print_report(report: dict[str, Any]) -> None:
    cfg = report["config"]
    vertex = cfg["llm_provider"] == "vertexai"
    print("=" * 72)
    print("OT-2 Lab Suite - LLM service, identity & quota check (read-only)")
    print("=" * 72)

    print("\n1. Configured LLM service (.env)")
    print(f"   LLM_PROVIDER        : {cfg['llm_provider']}")
    print(f"   Google API service  : {cfg['service_name']} ({cfg['service_id']})")
    print(f"   Endpoint            : {cfg['endpoint']}")
    print(f"   Auth                : {cfg['auth_mechanism']}")
    print(f"   GEMINI_MODEL        : {cfg['gemini_model']}")
    print(f"   GOOGLE_CLOUD_PROJECT: {cfg['google_cloud_project'] or '(not set)'}")
    print(f"   GOOGLE_CLOUD_LOCATION: {cfg['google_cloud_location']}")
    if cfg["vertex_api_transport"]:
        print(f"   Vertex transport    : {cfg['vertex_api_transport']}")
    print(f"   GOOGLE_API_KEY      : {cfg['google_api_key']}")
    print(f"   HTTP / HTTPS proxy  : {cfg['http_proxy']} / {cfg['https_proxy']}")
    print(f"   Live OT-2 LLM gate  : {'ALLOWED' if cfg['live_robot_auth_allowed'] else 'REFUSED (simulation only)'}")

    local = report["local_gcloud_adc"]
    adc, cli = local["adc_file"], local["gcloud_cli"]
    print("\n2. Local gcloud & ADC login")
    print(f"   ADC file            : {adc['path']} ({'found' if adc['exists'] else 'missing'})")
    if adc["exists"]:
        print(f"   ADC type            : {adc['type'] or '(unknown)'}")
        print(f"   ADC quota project   : {adc['quota_project_id'] or '(none)'}")
        if adc["client_email"]:
            print(f"   ADC service account : {adc['client_email']}")
        if adc["error"]:
            print(f"   ADC warning         : {adc['error']}")
    print(f"   gcloud CLI          : {cli['path'] or 'not installed'}")
    if cli["installed"]:
        print(f"   gcloud account      : {cli['account'] or '(none logged in)'}")
        print(f"   gcloud project      : {cli['project'] or '(none set)'}")
        if cli["error"]:
            print(f"   gcloud warning      : {cli['error']}")
    remote = report["remote_checks"]
    ident = remote.get("adc_identity") or {}
    if ident.get("email"):
        print(f"   ADC token account   : {ident['email']}")

    if report.get("network"):
        print("\n3. Network (DNS)")
        for entry in report["network"]:
            status = ", ".join(entry["addresses"]) if entry["ok"] else f"FAILED: {entry['error']}"
            print(f"   {entry['host']:<38} {status} ({entry['seconds']}s)")

    key = report.get("api_key_check")
    if key and key.get("checked"):
        print("\n4. GOOGLE_API_KEY check (models.list, nothing generated)")
        if key.get("error"):
            print(f"   FAILED (HTTP {key.get('http_status')}): {key['error']}")
        else:
            print(f"   Key valid           : yes ({key['model_count']} models visible)")
            found = key.get("configured_model")
            if found:
                print(f"   {cfg['gemini_model']:<20}: found - input limit {found['input_token_limit']} tokens, "
                      f"output limit {found['output_token_limit']} tokens")
            else:
                print(f"   {cfg['gemini_model']:<20}: NOT FOUND. Gemini models this key can use:")
                for name in key.get("gemini_models", [])[:20]:
                    print(f"     - {name}")

    if vertex:
        print("\n4. Google Cloud project, permissions, quotas & usage")
        if remote.get("skipped"):
            print(f"   Skipped: {remote.get('reason')}")
        elif not remote.get("adc_token_ok"):
            print(f"   ADC token FAILED: {remote.get('error')}")
        else:
            pinfo = remote.get("project_info") or {}
            if pinfo.get("error"):
                print(f"   Project             : cannot read (HTTP {pinfo.get('http_status')}): {pinfo['error']}")
            else:
                print(f"   Project             : {pinfo.get('project_id')} = '{pinfo.get('name')}' "
                      f"(number {pinfo.get('project_number')}, {pinfo.get('state')})")

            print("\n   4a. Your permissions on the project")
            perm_info = remote.get("permissions") or {}
            if perm_info.get("error"):
                print(f"   Could not test (HTTP {perm_info.get('http_status')}): {perm_info['error']}")
            for row in perm_info.get("results", []):
                mark = {True: "YES", False: "no ", None: " ? "}[row["granted"]]
                print(f"   [{mark}] {row['permission']:<32} {row['meaning']}")

            print("\n   4b. APIs enabled on the project")
            for svc in remote.get("enabled_services", []):
                state = svc["state"] if not svc["error"] else f"{svc['state']} (HTTP {svc['http_status']}: {svc['error']})"
                print(f"   - {svc['service_id']:<36} {state}")

            print("\n   4c. Model access (countTokens, nothing generated)")
            mc = remote.get("model_check") or {}
            if mc.get("ok"):
                print(f"   OK: {cfg['gemini_model']} in {cfg['google_cloud_location']} answered ({mc.get('total_tokens')} tokens)")
            else:
                print(f"   FAILED (HTTP {mc.get('http_status')}): {mc.get('error')}")
                if mc.get("hint"):
                    print(f"   -> {mc['hint']}")

            print("\n   4d. Vertex AI quotas (filtered to the configured region/model)")
            _print_quotas(remote.get("vertex_quotas") or {}, cfg)

            print("\n   4e. Vertex AI requests from this project (Cloud Monitoring, a few minutes behind)")
            usage = remote.get("recent_usage") or {}
            for label, _, friendly in USAGE_WINDOWS:
                entry = usage.get(label)
                if not entry:
                    continue
                if entry.get("error"):
                    print(f"   - {friendly}: unavailable (HTTP {entry.get('http_status')}: {entry['error']})")
                    continue
                codes = ", ".join(f"{k}: {v}" for k, v in sorted(entry["by_status"].items())) or "no traffic"
                print(f"   - {friendly}: {entry['total_requests']} requests (HTTP codes {codes})")
                methods = entry.get("by_method") or {}
                if methods:
                    top = sorted(methods.items(), key=lambda kv: -kv[1])[:4]
                    print("       " + ", ".join(f"{name} {count}" for name, count in top))

    print("\n5. Console links")
    for name, url in report["console_urls"].items():
        print(f"   - {name}: {url}")

    print("\n" + "=" * 72)
    print("SUMMARY")
    print("=" * 72)
    for item in report.get("summary") or []:
        print(f"[{item['level']:<4}] {item['message']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Show which Google LLM service is configured, who it signs in as, permissions, quotas and usage."
    )
    parser.add_argument("--provider", choices=("vertexai", "api-key"),
                        help="Check this provider instead of LLM_PROVIDER from .env.")
    parser.add_argument("--offline", action="store_true",
                        help="Only read .env, the ADC file and gcloud config (no network requests).")
    parser.add_argument("--all-quotas", action="store_true",
                        help="List every Vertex AI quota, not just the configured region/model.")
    parser.add_argument("--json", action="store_true", help="Print the full report as JSON.")
    parser.add_argument("--summary", action="store_true", help="Print only the concise interpreted summary and dashboard links.")
    parser.add_argument("--extended", action="store_true", help="Also query Cloud Quotas and model/region-specific request, token and quota-exceeded metrics (read-only).")
    parser.add_argument("--output", type=Path, help="Save the complete redacted JSON report to this file.")
    parser.add_argument("--timeout", type=int, default=10, help="Per-request HTTP timeout in seconds (default 10).")
    args = parser.parse_args(argv)

    if args.provider:
        os.environ["LLM_PROVIDER"] = args.provider
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    report = collect_report(offline=args.offline, all_quotas=args.all_quotas, timeout=args.timeout, extended=args.extended)
    from src.agents.dye_demo.component_ablation.network_diagnostics import redact
    report=redact(report)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    if args.json:
        print(json.dumps(report, indent=2))
    elif args.summary:
        for item in report.get('summary') or []:print(f"[{item['level']}] {item['message']}")
        for name,url in report['console_urls'].items():print(f'{name}: {url}')
    else:
        print_report(report)
    return 1 if any(item["level"] == "FAIL" for item in report.get("summary") or []) else 0


if __name__ == "__main__":
    raise SystemExit(main())
