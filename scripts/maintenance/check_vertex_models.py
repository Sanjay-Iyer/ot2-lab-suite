"""Fast, parallel Vertex AI model-access checker using your existing gcloud ADC token.

Avoids importing either LangChain client; probes have bounded per-request timeouts.
Probes Google Gemini models (and optionally Vertex Model Garden partner models like Claude)
with a short REST request and prints a clean copy-pasteable summary table.

Run on WORK (`conda activate llm`):
    python scripts/maintenance/check_vertex_models.py
    python scripts/maintenance/check_vertex_models.py --locations us us-central1
    python scripts/maintenance/check_vertex_models.py --locations us --models gemini-4-carbon gemini-4-neon gemini-4-hydrogen
    python scripts/maintenance/check_vertex_models.py --include-partners

Never touches the OT-2 robot and never prints secrets or OAuth tokens.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import requests

from src.core.config import Config
from src.core.llm_options import DEMO_MODELS, model_name, vertex_host

GOOGLE_CANDIDATES = (
    *DEMO_MODELS.values(),
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    # Gemini 2.5 family
    "gemini-2.5-pro",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
)

ANTHROPIC_CANDIDATES = (
    "claude-sonnet-4-5@20250929",
    "claude-sonnet-4@20250514",
    "claude-3-7-sonnet@20250219",
    "claude-3-5-sonnet-v2@20241022",
    "claude-3-5-haiku@20241022",
)


def _endpoint_host(location: str) -> str:
    return vertex_host(location)


def _get_adc_token() -> tuple[str | None, str | None]:
    try:
        import google.auth
        from google.auth.transport.requests import Request
    except ImportError:
        return None, "google-auth is not installed in this environment."
    try:
        creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        creds.refresh(Request())
        token = getattr(creds, "token", None)
        return (token, None) if token else (None, "ADC refresh returned no token.")
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _probe_google_model(
    project: str, location: str, model: str, token: str, timeout: float
) -> dict[str, Any]:
    host = _endpoint_host(location)
    url = (
        f"https://{host}/v1/projects/{quote(project, safe='')}"
        f"/locations/{quote(location, safe='')}/publishers/google/models/{quote(model, safe='')}:generateContent"
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "x-goog-user-project": project,
        "Content-Type": "application/json",
    }
    body = {
        "contents": [{"role": "user", "parts": [{"text": "Reply OK"}]}],
        "generationConfig": {"maxOutputTokens": 8, "temperature": 0},
    }
    if model.startswith("gemini-4-"):
        # Thinking consumes output tokens too; an 8-token cap can hide a valid reply.
        body["generationConfig"].update(maxOutputTokens=32768, thinkingConfig={"thinkingLevel": "LOW"})
    t0 = time.perf_counter()
    try:
        resp = requests.post(url, headers=headers, json=body, timeout=timeout)
        ms = round((time.perf_counter() - t0) * 1000, 1)
    except Exception as exc:
        return {
            "publisher": "google",
            "model": model,
            "location": location,
            "allowed": False,
            "http_status": 0,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "detail": f"{type(exc).__name__}: {str(exc)[:120]}",
        }

    try:
        data = resp.json()
    except ValueError:
        data = {}

    if resp.status_code == 200:
        text = ""
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts).strip().replace("\n", " ")[:30]
        except Exception:
            text = "OK"
        return {
            "publisher": "google",
            "model": model,
            "location": location,
            "allowed": True,
            "http_status": 200,
            "ms": ms,
            "detail": text or "OK",
            "served_model": data.get("modelVersion", ""),
        }

    err = (data.get("error") or {}) if isinstance(data, dict) else {}
    status_str = err.get("status") or f"HTTP_{resp.status_code}"
    msg = str(err.get("message") or resp.text or "").strip().replace("\n", " ")[:110]
    return {
        "publisher": "google",
        "model": model,
        "location": location,
        "allowed": False,
        "http_status": resp.status_code,
        "ms": ms,
        "detail": f"{status_str}: {msg}",
    }


def _probe_anthropic_model(
    project: str, location: str, model: str, token: str, timeout: float
) -> dict[str, Any]:
    host = _endpoint_host(location)
    url = (
        f"https://{host}/v1/projects/{quote(project, safe='')}"
        f"/locations/{quote(location, safe='')}/publishers/anthropic/models/{quote(model, safe='@.-')}:rawPredict"
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "x-goog-user-project": project,
        "Content-Type": "application/json",
    }
    body = {
        "anthropic_version": "vertex-2023-10-16",
        "messages": [{"role": "user", "content": "Reply OK"}],
        "max_tokens": 8,
    }
    t0 = time.perf_counter()
    try:
        resp = requests.post(url, headers=headers, json=body, timeout=timeout)
        ms = round((time.perf_counter() - t0) * 1000, 1)
    except Exception as exc:
        return {
            "publisher": "anthropic",
            "model": model,
            "location": location,
            "allowed": False,
            "http_status": 0,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "detail": f"{type(exc).__name__}: {str(exc)[:120]}",
        }
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code == 200:
        return {
            "publisher": "anthropic",
            "model": model,
            "location": location,
            "allowed": True,
            "http_status": 200,
            "ms": ms,
            "detail": "OK",
        }
    err = (data.get("error") or {}) if isinstance(data, dict) else {}
    msg = str(err.get("message") or resp.text or "").strip().replace("\n", " ")[:110]
    return {
        "publisher": "anthropic",
        "model": model,
        "location": location,
        "allowed": False,
        "http_status": resp.status_code,
        "ms": ms,
        "detail": f"{err.get('status') or resp.status_code}: {msg}",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check which Vertex AI models your work project/account can call.")
    parser.add_argument(
        "--locations",
        nargs="+",
        default=None,
        help="Locations to probe (default: us + configured location + us-central1). Global is opt-in.",
    )
    parser.add_argument(
        "--include-partners",
        action="store_true",
        help="Also probe Anthropic Claude models on Vertex Model Garden (us-east5 + configured locations).",
    )
    parser.add_argument("--models", nargs="+", type=model_name, default=None,
                        help="Probe only these Google model names or presets (neon, carbon, hydrogen).")
    parser.add_argument("--timeout", type=float, default=60.0, help="Per-model HTTP timeout in seconds (default: 60).")
    parser.add_argument("--workers", type=int, default=6, help="Parallel probe workers (default: 6).")
    args = parser.parse_args(argv)

    project = Config.get_google_cloud_project()
    default_loc = Config.get_google_cloud_location()
    locations = list(dict.fromkeys(args.locations or ["us", default_loc, "us-central1"]))

    print("=" * 78)
    print("Vertex AI Model Access Checker (ADC REST Probes)")
    print("=" * 78)
    print(f"Project   : {project or '(missing)'}")
    print(f"Locations : {', '.join(locations)}")
    print(f"Configured: {Config.get_gemini_model()} ({default_loc})")
    if not project:
        print("ERROR: GOOGLE_CLOUD_PROJECT is not set in .env.")
        return 1

    t_tok = time.perf_counter()
    token, err = _get_adc_token()
    if err or not token:
        print(f"ERROR: ADC token refresh failed: {err}")
        print("Hint: run `gcloud auth application-default login`")
        return 1
    print(f"ADC token : OK ({round((time.perf_counter() - t_tok) * 1000, 1)} ms)")

    jobs: list[tuple[str, str, str]] = []
    for loc in locations:
        for m in args.models or GOOGLE_CANDIDATES:
            jobs.append(("google", loc, m))
    if args.include_partners:
        partner_locs = list(dict.fromkeys([*locations, "us-east5"]))
        for loc in partner_locs:
            for m in ANTHROPIC_CANDIDATES:
                jobs.append(("anthropic", loc, m))

    print(f"Probing {len(jobs)} (model, location) pairs with {args.workers} workers...\n", flush=True)
    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [
            pool.submit(
                _probe_google_model if pub == "google" else _probe_anthropic_model,
                project, loc, model, token, args.timeout,
            )
            for pub, loc, model in jobs
        ]
        for fut in concurrent.futures.as_completed(futs):
            results.append(fut.result())

    results.sort(key=lambda r: (not r["allowed"], r["publisher"], r["location"], r["model"]))
    allowed = [r for r in results if r["allowed"]]
    denied = [r for r in results if not r["allowed"]]

    print(f"ALLOWED MODELS ({len(allowed)}):")
    print(f"  {'Publisher':<10} {'Location':<14} {'Model':<38} {'Latency':>8}  Reply")
    print(f"  {'-'*10} {'-'*14} {'-'*38} {'-'*8}  {'-'*12}")
    if not allowed:
        print("  (none)")
    for r in allowed:
        print(f"  {r['publisher']:<10} {r['location']:<14} {r['model']:<38} {r['ms']:6.0f}ms  {r['detail']}")
        if r.get("served_model"):
            print(f"    Served model: {r['served_model']}")

    print(f"\nUNAVAILABLE / DENIED ({len(denied)}):")
    print(f"  {'Location':<14} {'Model':<38} {'HTTP':>4}  Reason")
    print(f"  {'-'*14} {'-'*38} {'-'*4}  {'-'*36}")
    for r in denied:
        print(f"  {r['location']:<14} {r['model']:<38} {r['http_status']:>4}  {r['detail'][:70]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
