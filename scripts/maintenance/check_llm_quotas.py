"""Read-only diagnostic script to inspect active LLM service, gcloud/ADC identity,
enabled Google Cloud APIs, Vertex AI quotas, and recent API request counts.

Run from the repo root:
    python scripts/maintenance/check_llm_quotas.py
    python scripts/maintenance/check_llm_quotas.py --offline
    python scripts/maintenance/check_llm_quotas.py --all-quotas
    python scripts/maintenance/check_llm_quotas.py --json

Never touches the OT-2 robot, never sends LLM generation prompts, and never prints secrets.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode, urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import requests

from src.core.config import Config

SERVICES_TO_CHECK = (
    ("aiplatform.googleapis.com", "Vertex AI API"),
    ("generativelanguage.googleapis.com", "Generative Language API (Gemini API-key service)"),
    ("cloudquotas.googleapis.com", "Cloud Quotas API"),
    ("monitoring.googleapis.com", "Cloud Monitoring API"),
)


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


def expected_service_info(provider: str, location: str, base_url: str) -> dict[str, str]:
    if provider == "vertexai":
        if location.lower() == "global":
            endpoint = "https://aiplatform.googleapis.com"
        else:
            endpoint = f"https://{location}-aiplatform.googleapis.com"
        return {
            "service_id": "aiplatform.googleapis.com",
            "service_name": "Vertex AI API",
            "endpoint": endpoint,
            "auth_mechanism": "gcloud ADC / OAuth 2.0 Bearer token",
        }
    return {
        "service_id": "generativelanguage.googleapis.com",
        "service_name": "Generative Language API",
        "endpoint": base_url or "https://generativelanguage.googleapis.com",
        "auth_mechanism": "GOOGLE_API_KEY (static API key)",
    }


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


def _gcp_get(
    url: str,
    token: str,
    project: str,
    params: dict[str, Any] | None = None,
    timeout: int = 10,
) -> tuple[int, Any, str | None]:
    headers = {
        "Authorization": f"Bearer {token}",
        "x-goog-user-project": project,
        "Accept": "application/json",
    }
    try:
        resp = requests.get(url, headers=headers, params=params, timeout=timeout)
    except Exception as exc:
        return 0, None, str(exc)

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
            }
        )
    return results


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
        if not all_quotas and not any(
            kw in haystack for kw in ("generate_content", "online_prediction", "gemini", "token")
        ):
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
            return {"source": "serviceusage.v1beta1", "http_status": status, "error": err, "quotas": []}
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


def _sum_monitoring_window(
    project: str,
    token: str,
    service_id: str,
    minutes: int,
    timeout: int = 10,
) -> dict[str, Any]:
    now = dt.datetime.now(dt.timezone.utc)
    start = now - dt.timedelta(minutes=minutes)
    url = f"https://monitoring.googleapis.com/v3/projects/{quote(project, safe='')}/timeSeries"
    params = {
        "filter": (
            'metric.type="serviceruntime.googleapis.com/api/request_count" '
            f'AND resource.labels.service="{service_id}"'
        ),
        "interval.startTime": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "interval.endTime": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    status, payload, err = _gcp_get(url, token, project, params=params, timeout=timeout)
    if err:
        return {"window_minutes": minutes, "http_status": status, "error": err, "total_requests": None, "by_status": {}}

    total = 0
    by_status: dict[str, int] = {}
    series_list = payload.get("timeSeries", []) if isinstance(payload, dict) else []
    for series in series_list:
        code = str((series.get("metric", {}).get("labels", {}) or {}).get("response_code", "unknown"))
        for pt in series.get("points", []) or []:
            val = pt.get("value", {}) or {}
            count = int(val.get("int64Value", 0) or 0)
            total += count
            by_status[code] = by_status.get(code, 0) + count

    return {
        "window_minutes": minutes,
        "http_status": 200,
        "error": None,
        "total_requests": total,
        "by_status": by_status,
    }


def fetch_recent_usage(project: str, token: str, service_id: str, timeout: int = 10) -> dict[str, Any]:
    windows = {}
    for label, mins in (("last_1m", 1), ("last_1h", 60), ("last_24h", 1440)):
        windows[label] = _sum_monitoring_window(project, token, service_id, mins, timeout=timeout)
        if windows[label].get("http_status") in (401, 403):
            # Avoid repeating forbidden calls
            break
    return windows


def console_urls(provider: str, project: str) -> dict[str, str]:
    if provider != "vertexai" or not project:
        return {
            "google_ai_studio_rate_limits": "https://aistudio.google.com/",
            "gcp_quotas_console": "https://console.cloud.google.com/iam-admin/quotas",
        }
    q = urlencode({"project": project})
    return {
        "vertex_quotas": f"https://console.cloud.google.com/iam-admin/quotas?{q}&pageState=(%22allQuotasTable%22:(%22f%22:%22%255B%257B_22k_22_3A_22_22_2C_22t_22_3A10_2C_22v_22_3A_22_5C_22aiplatform.googleapis.com_5C_22_22%257D%255D%22))",
        "enabled_apis": f"https://console.cloud.google.com/apis/dashboard?{q}",
        "vertex_api_metrics": f"https://console.cloud.google.com/apis/api/aiplatform.googleapis.com/metrics?{q}",
    }


def collect_report(*, offline: bool = False, all_quotas: bool = False, timeout: int = 10) -> dict[str, Any]:
    provider = Config.get_llm_provider()
    project = Config.get_google_cloud_project()
    location = Config.get_google_cloud_location()
    model = Config.get_gemini_model()
    transport = Config.get_vertex_api_transport()
    api_key = os.getenv("GOOGLE_API_KEY", "")
    service = expected_service_info(provider, location, Config.GEMINI_BASE_URL)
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
        "remote_checks": {"skipped": offline, "reason": "Requested --offline" if offline else None},
        "console_urls": console_urls(provider, project),
    }

    if offline:
        return report

    if provider != "vertexai":
        report["remote_checks"] = {
            "skipped": True,
            "reason": (
                "Active provider is 'api-key' (Generative Language API). "
                "Google Cloud IAM Quotas / Monitoring checks apply to 'vertexai' (gcloud ADC) projects; "
                "view API-key RPM/TPM/RPD limits in Google AI Studio."
            ),
        }
        return report

    if not project:
        report["remote_checks"] = {
            "skipped": True,
            "reason": "GOOGLE_CLOUD_PROJECT is not set in .env or environment.",
        }
        return report

    token, adc_detected_project, token_err = get_adc_token()
    if token_err or not token:
        report["remote_checks"] = {
            "skipped": False,
            "adc_token_ok": False,
            "adc_detected_project": adc_detected_project,
            "error": token_err or "Unable to obtain ADC access token.",
            "hint": "Run: gcloud auth application-default login",
        }
        return report

    services = check_enabled_services(project, token, timeout=timeout)
    quotas = fetch_vertex_quotas(
        project,
        token,
        location=location,
        model=model,
        all_quotas=all_quotas,
        timeout=timeout,
    )
    usage = fetch_recent_usage(project, token, "aiplatform.googleapis.com", timeout=timeout)

    report["remote_checks"] = {
        "skipped": False,
        "adc_token_ok": True,
        "adc_detected_project": adc_detected_project,
        "enabled_services": services,
        "vertex_quotas": quotas,
        "recent_usage": usage,
    }
    return report


def print_report(report: dict[str, Any]) -> None:
    cfg = report["config"]
    print("=" * 68)
    print("OT-2 Lab Suite — LLM Service, gcloud ADC & Quota Diagnostic")
    print("=" * 68)

    print("\n1. Active LLM Service & Configuration")
    print(f"   LLM provider        : {cfg['llm_provider']}")
    print(f"   Google API service  : {cfg['service_name']} ({cfg['service_id']})")
    print(f"   API endpoint        : {cfg['endpoint']}")
    print(f"   Auth mechanism      : {cfg['auth_mechanism']}")
    print(f"   Gemini model        : {cfg['gemini_model']}")
    print(f"   Google Cloud project: {cfg['google_cloud_project'] or '(not set)'}")
    print(f"   Google Cloud region : {cfg['google_cloud_location']}")
    if cfg["vertex_api_transport"]:
        print(f"   Vertex transport    : {cfg['vertex_api_transport']}")
    print(f"   GOOGLE_API_KEY      : {cfg['google_api_key']}")
    print(f"   HTTP / HTTPS proxy  : {cfg['http_proxy']} / {cfg['https_proxy']}")
    print(f"   Live robot gate     : {'ALLOWED' if cfg['live_robot_auth_allowed'] else 'REFUSED'}")
    if not cfg["live_robot_auth_allowed"]:
        print(f"     -> {cfg['live_robot_auth_note']}")

    loc = report["local_gcloud_adc"]
    adc = loc["adc_file"]
    cli = loc["gcloud_cli"]
    print("\n2. Local gcloud & ADC Identity (read-only)")
    print(f"   ADC file ({adc['source']}): {adc['path']}")
    print(f"   ADC exists          : {adc['exists']}")
    if adc["exists"]:
        print(f"   ADC type            : {adc['type'] or '(unknown)'}")
        if adc["quota_project_id"]:
            print(f"   ADC quota_project_id: {adc['quota_project_id']}")
        if adc["client_email"]:
            print(f"   ADC client_email    : {adc['client_email']}")
        if adc["error"]:
            print(f"   ADC warning         : {adc['error']}")
    print(f"   gcloud CLI installed: {cli['installed']}")
    if cli["installed"]:
        print(f"   gcloud account      : {cli['account'] or '(none logged in)'}")
        print(f"   gcloud project      : {cli['project'] or '(none set)'}")
        if cli["error"]:
            print(f"   gcloud warning      : {cli['error']}")
    if loc["project_mismatch"]:
        print(
            f"   WARNING: .env GOOGLE_CLOUD_PROJECT ({cfg['google_cloud_project']}) "
            f"differs from gcloud default project ({cli['project']})."
        )

    remote = report["remote_checks"]
    print("\n3. Remote Google Cloud Checks (Services, Quotas & Recent Usage)")
    if remote.get("skipped"):
        print(f"   Skipped: {remote.get('reason')}")
    elif not remote.get("adc_token_ok"):
        print(f"   ADC token refresh FAILED: {remote.get('error')}")
        if remote.get("hint"):
            print(f"   Hint: {remote['hint']}")
    else:
        print("   ADC token refresh   : OK (valid OAuth access token obtained)")
        print("\n   3a. Enabled APIs on Project")
        for svc in remote.get("enabled_services", []):
            status_str = svc["state"]
            if svc["error"]:
                status_str = f"{status_str} (HTTP {svc['http_status']}: {svc['error']})"
            print(f"       - {svc['service_id']:<34} {status_str}")

        print("\n   3b. Vertex AI Quotas (filtered to configured region/model)")
        qinfo = remote.get("vertex_quotas", {})
        if qinfo.get("error"):
            print(f"       Could not list quotas (HTTP {qinfo.get('http_status')}): {qinfo['error']}")
            print("       (If HTTP 403, your account may have Vertex AI User without Quota Viewer permission.)")
        else:
            qlist = qinfo.get("quotas", [])
            if not qlist:
                print(
                    f"       No fixed static quota entries matched region='{cfg['google_cloud_location']}' "
                    f"and model='{cfg['gemini_model']}' (scanned {qinfo.get('total_metrics_scanned', 0)} metrics)."
                )
                print(
                    "       Note: Newer Gemini models on Vertex AI often use Dynamic Shared Quota (DSQ)\n"
                    "       with no fixed per-minute/per-day number. Re-run with --all-quotas to see all entries."
                )
            else:
                for row in qlist[:25]:
                    dims = ", ".join(f"{k}={v}" for k, v in (row.get("dimensions") or {}).items())
                    limit_val = row.get("effective_limit")
                    limit_disp = "Unlimited / DSQ" if str(limit_val) in ("-1", "None") else str(limit_val)
                    print(f"       - {row['display_name'] or row['metric']}")
                    print(f"         Limit: {limit_disp} ({row['period']})  [{dims or 'project-wide'}]")
                if len(qlist) > 25:
                    print(f"       ... and {len(qlist) - 25} more (use --json to inspect all).")

        print("\n   3c. Recent Vertex AI Request Counts (Cloud Monitoring)")
        usage = remote.get("recent_usage", {})
        for label, friendly in (("last_1m", "Last 1 minute "), ("last_1h", "Last 1 hour   "), ("last_24h", "Last 24 hours ")):
            entry = usage.get(label)
            if not entry:
                continue
            if entry.get("error"):
                print(f"       - {friendly}: unavailable (HTTP {entry.get('http_status')}: {entry['error']})")
            else:
                codes = entry.get("by_status") or {}
                code_str = ", ".join(f"HTTP {k}: {v}" for k, v in sorted(codes.items())) if codes else "no traffic"
                print(f"       - {friendly}: {entry['total_requests']} requests ({code_str})")

    print("\n4. Direct Console Links")
    for name, url in report["console_urls"].items():
        print(f"   - {name}: {url}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect active LLM service, gcloud ADC identity, Vertex AI quotas, and recent API usage."
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Inspect local .env, ADC file, and gcloud CLI config only (no network requests).",
    )
    parser.add_argument(
        "--all-quotas",
        action="store_true",
        help="Show all Vertex AI quota entries instead of filtering to the configured region/model.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output the full diagnostic report as JSON.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=10,
        help="Per-request HTTP timeout in seconds (default: 10).",
    )
    args = parser.parse_args(argv)

    report = collect_report(offline=args.offline, all_quotas=args.all_quotas, timeout=args.timeout)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
