"""Fast, heavily-logged Vertex AI / gcloud LLM burst & network diagnostic script.

Purpose:
    Isolate LLM call failures, hangs, DNS hiccups, keep-alive drops, or rate limits
    on the WORK laptop WITHOUT running full Opentrons ablation experiments or waiting
    25-60s between calls.

Examples (run from repo root in `conda activate llm` on WORK):
    # Quick 12-call test, 1 second apart, medium prompt:
    python scripts/maintenance/test_vertex_llm_burst.py

    # Faster back-to-back burst (20 calls, 0s delay):
    python scripts/maintenance/test_vertex_llm_burst.py --calls 20 --interval 0

    # Test with larger ablation-like prompts and multi-turn history:
    python scripts/maintenance/test_vertex_llm_burst.py --calls 15 --interval 2 --payload-size large --multi-turn

    # Test whether creating a fresh ChatVertexAI client per call avoids stalls:
    python scripts/maintenance/test_vertex_llm_burst.py --calls 12 --interval 1 --fresh-client

    # Offline / dry-run smoke test (no network or LLM calls):
    python scripts/maintenance/test_vertex_llm_burst.py --dry-run

Never touches the OT-2 robot and never prints secrets or tokens.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import socket
import ssl
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agents.dye_demo.component_ablation.network_diagnostics import (
    NetworkDiagnostics,
    classify_failure,
    diagnostic_targets,
    exception_evidence,
    redact,
    timestamp,
)
from src.core.config import Config


class _NullEvents:
    """Minimal event sink for NetworkDiagnostics."""

    def __init__(self, jsonl_path: Path):
        self.jsonl_path = jsonl_path

    def emit(self, event_type: str, **payload: Any) -> None:
        record = redact({"timestamp": timestamp(), "event": event_type, **payload})
        with self.jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")


class _TeeLogger:
    """Writes every line to stdout (flushed immediately) and to run.log."""

    def __init__(self, log_path: Path):
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, message: str) -> None:
        safe = redact(message)
        line = f"[{timestamp()}] {safe}"
        print(line, flush=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def _build_prompt(call_index: int, payload_size: str) -> str:
    if payload_size == "short":
        return f"Call #{call_index}. Reply with JSON: {{\"call\": {call_index}, \"status\": \"OK\"}}"
    if payload_size == "large":
        padding = (
            "Experimental context: 96-well plate slot 2, 20mL vial rack slot 4, "
            "paper substrate slot 5, P300 left mount, P20 right mount. "
            "Dilutions: 5x, 10x, 20x from A11 stock into B11, C11, D11 with 150 uL total volume. "
        ) * 20
        return (
            f"Call #{call_index}. {padding}\n"
            f"Summarize in one short JSON object: {{\"call\": {call_index}, \"status\": \"OK\", \"wells\": [\"B11\", \"C11\", \"D11\"]}}"
        )
    # medium (default)
    padding = (
        "Deck state: slot 2 Corning 96-well plate, slot 5 paper substrate, P300 + P20 pipettes. "
        "Validate 3 independent dilutions (5x, 10x, 20x) at 150 uL total volume. "
    ) * 4
    return (
        f"Call #{call_index}. {padding}\n"
        f"Reply concisely with JSON: {{\"call\": {call_index}, \"status\": \"OK\"}}"
    )


def _extract_response_info(response: Any) -> dict[str, Any]:
    content = getattr(response, "content", response)
    if isinstance(content, list):
        text = "".join(
            item.get("text", "") for item in content if isinstance(item, dict)
        )
    else:
        text = str(content)

    usage = getattr(response, "usage_metadata", None) or {}
    if not isinstance(usage, dict):
        usage = {}
    resp_meta = getattr(response, "response_metadata", None) or {}
    if not isinstance(resp_meta, dict):
        resp_meta = {}

    return {
        "reply_preview": text.strip().replace("\n", " ")[:120],
        "reply_chars": len(text),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "finish_reason": resp_meta.get("finish_reason"),
    }


def quick_dns_probe(hosts: list[str]) -> list[dict[str, Any]]:
    """Fast in-process Python DNS timing check for each Google host."""
    results = []
    for host in hosts:
        t0 = time.perf_counter()
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            ips = sorted({item[4][0] for item in infos})
            results.append(
                {
                    "host": host,
                    "ok": True,
                    "ms": round((time.perf_counter() - t0) * 1000, 1),
                    "ips": ips[:4],
                    "error": None,
                }
            )
        except Exception as exc:
            results.append(
                {
                    "host": host,
                    "ok": False,
                    "ms": round((time.perf_counter() - t0) * 1000, 1),
                    "ips": [],
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    return results


def quick_tcp_tls_probe(hosts: list[str], timeout: float = 5.0) -> list[dict[str, Any]]:
    """Fast TCP 443 + TLS handshake timing check."""
    results = []
    ctx = ssl.create_default_context()
    for host in hosts:
        t0 = time.perf_counter()
        try:
            with socket.create_connection((host, 443), timeout=timeout) as raw:
                tcp_ms = round((time.perf_counter() - t0) * 1000, 1)
                t_tls = time.perf_counter()
                with ctx.wrap_socket(raw, server_hostname=host) as tls:
                    tls_ms = round((time.perf_counter() - t_tls) * 1000, 1)
                    cipher = tls.cipher()[0] if tls.cipher() else None
            results.append(
                {
                    "host": host,
                    "ok": True,
                    "tcp_ms": tcp_ms,
                    "tls_ms": tls_ms,
                    "cipher": cipher,
                    "error": None,
                }
            )
        except Exception as exc:
            results.append(
                {
                    "host": host,
                    "ok": False,
                    "tcp_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "tls_ms": None,
                    "cipher": None,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    return results


def quick_adc_probe() -> dict[str, Any]:
    """Check ADC token refresh speed and expiry without exposing token contents."""
    t0 = time.perf_counter()
    try:
        import google.auth
        from google.auth.transport.requests import Request
    except ImportError:
        return {"ok": False, "ms": 0.0, "error": "google-auth not installed"}

    try:
        creds, detected_project = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        creds.refresh(Request())
        expiry = getattr(creds, "expiry", None)
        return {
            "ok": bool(getattr(creds, "token", None)),
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "detected_project": detected_project,
            "expiry_utc": expiry.isoformat() if expiry else None,
            "error": None,
        }
    except Exception as exc:
        return {
            "ok": False,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "error": f"{type(exc).__name__}: {exc}",
        }


def invoke_with_timeout(llm: Any, payload: Any, timeout_seconds: float) -> Any:
    """Invoke llm.invoke(payload) in a daemon thread with a hard wall-clock deadline.

    Uses a dedicated ThreadPoolExecutor that does NOT wait on shutdown if timed out,
    so a hung socket or stalled Windows DNS call cannot freeze the diagnostic script.
    """
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = pool.submit(llm.invoke, payload)
    try:
        result = future.result(timeout=timeout_seconds)
        pool.shutdown(wait=False)
        return result
    except concurrent.futures.TimeoutError as exc:
        pool.shutdown(wait=False, cancel_futures=True)
        raise TimeoutError(
            f"LLM invoke hung beyond hard deadline ({timeout_seconds:.1f}s)"
        ) from exc
    except Exception:
        pool.shutdown(wait=False)
        raise


def run_burst(args: argparse.Namespace) -> int:
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.output) if args.output else (PROJECT_ROOT / "runs" / "llm_burst_diag" / run_id)
    out_dir.mkdir(parents=True, exist_ok=True)

    logger = _TeeLogger(out_dir / "run.log")
    events_path = out_dir / "events.jsonl"
    events = _NullEvents(events_path)

    provider = Config.get_llm_provider()
    project = Config.get_google_cloud_project()
    location = Config.get_google_cloud_location()
    model = args.model or Config.get_gemini_model()
    transport = Config.get_vertex_api_transport()

    context = {
        "provider": provider,
        "location": location,
        "project": project,
        "model": model,
    }
    hosts = diagnostic_targets(context)
    net_diag = NetworkDiagnostics(out_dir, events, context, enabled=not args.dry_run)

    logger.log("=" * 72)
    logger.log("Vertex AI / gcloud Fast LLM Burst & Network Diagnostic")
    logger.log("=" * 72)
    logger.log(
        f"Config: provider={provider} | project={project or '(none)'} | location={location} | "
        f"model={model} | transport={transport} | calls={args.calls} | interval={args.interval}s | "
        f"timeout={args.timeout}s | sdk_retries={args.max_retries} | payload={args.payload_size} | "
        f"multi_turn={args.multi_turn} | fresh_client={args.fresh_client} | dry_run={args.dry_run}"
    )
    logger.log(
        f"Env proxies/CA: HTTP_PROXY={'set' if os.getenv('HTTP_PROXY') else 'unset'} | "
        f"HTTPS_PROXY={'set' if os.getenv('HTTPS_PROXY') else 'unset'} | "
        f"REQUESTS_CA_BUNDLE={'set' if os.getenv('REQUESTS_CA_BUNDLE') else 'unset'} | "
        f"SSL_CERT_FILE={'set' if os.getenv('SSL_CERT_FILE') else 'unset'}"
    )
    logger.log(f"Target Google hosts: {', '.join(hosts)}")
    logger.log(f"Output directory: {out_dir}")

    events.emit(
        "run_started",
        config=context,
        hosts=hosts,
        calls=args.calls,
        interval=args.interval,
        timeout=args.timeout,
        sdk_retries=args.max_retries,
        payload_size=args.payload_size,
        multi_turn=args.multi_turn,
        fresh_client=args.fresh_client,
        dry_run=args.dry_run,
    )

    # 1. Pre-flight network & ADC probes
    if not args.dry_run:
        logger.log("--- Pre-flight DNS / TCP / TLS / ADC Probes ---")
        for item in quick_dns_probe(hosts):
            status = f"OK ({item['ms']} ms -> {', '.join(item['ips'])})" if item["ok"] else f"FAIL ({item['ms']} ms: {item['error']})"
            logger.log(f"  DNS  {item['host']}: {status}")
        for item in quick_tcp_tls_probe(hosts):
            if item["ok"]:
                logger.log(f"  TLS  {item['host']}: OK (tcp={item['tcp_ms']} ms, tls={item['tls_ms']} ms, cipher={item['cipher']})")
            else:
                logger.log(f"  TLS  {item['host']}: FAIL ({item['tcp_ms']} ms: {item['error']})")
        if provider == "vertexai":
            adc = quick_adc_probe()
            if adc["ok"]:
                logger.log(f"  ADC  token refresh: OK ({adc['ms']} ms, expiry_utc={adc.get('expiry_utc')})")
            else:
                logger.log(f"  ADC  token refresh: FAIL ({adc['ms']} ms: {adc.get('error')})")

    # 2. Initialize LLM client (unless fresh-client per call or dry-run)
    llm = None
    if not args.dry_run and not args.fresh_client:
        t_init = time.perf_counter()
        try:
            os.environ["GEMINI_MODEL"] = model
            llm = Config.get_llm(temperature=0, max_retries=args.max_retries)
            logger.log(f"LLM client initialized in {(time.perf_counter() - t_init):.2f}s (reused across calls).")
        except Exception as exc:
            logger.log(f"FATAL: LLM client initialization failed: {type(exc).__name__}: {exc}")
            net_diag.inspect(exc, stage="model_initialization", attempt=1)
            return 1

    # 3. Burst loop
    logger.log("--- Starting LLM Call Loop ---")
    records: list[dict[str, Any]] = []
    history: list[tuple[str, str]] = []

    for idx in range(1, args.calls + 1):
        prompt = _build_prompt(idx, args.payload_size)
        if args.multi_turn:
            # Reset conversation every 5 turns to mimic multi-turn ablation segments
            if (idx - 1) % 5 == 0:
                history = []
            payload: Any = [*history, ("human", prompt)]
        else:
            payload = prompt

        dns_before = quick_dns_probe(hosts) if not args.dry_run else []
        dns_ms_str = ", ".join(f"{d['host'].split('.')[0]}={d['ms']}ms" if d["ok"] else f"{d['host'].split('.')[0]}=FAIL" for d in dns_before)

        if args.dry_run:
            rec = {
                "call": idx,
                "status": "DRY_RUN",
                "latency_s": 0.0,
                "prompt_chars": len(prompt),
                "history_turns": len(history) // 2,
                "category": None,
                "error": None,
            }
            records.append(rec)
            logger.log(f"[call {idx:02d}/{args.calls:02d}] DRY_RUN | prompt_chars={len(prompt)}")
            events.emit("call_result", **rec)
            continue

        if args.fresh_client:
            try:
                os.environ["GEMINI_MODEL"] = model
                llm = Config.get_llm(temperature=0, max_retries=args.max_retries)
            except Exception as exc:
                ev = exception_evidence(exc)
                cls = classify_failure(ev, [])
                logger.log(f"[call {idx:02d}/{args.calls:02d}] INIT_FAIL | category={cls['category']} | {type(exc).__name__}: {exc}")
                net_diag.inspect(exc, stage="model_initialization", attempt=idx, turn=idx)
                records.append({"call": idx, "status": "INIT_FAIL", "latency_s": 0.0, "category": cls["category"], "error": str(exc)})
                continue

        logger.log(
            f"[call {idx:02d}/{args.calls:02d}] sending | chars={len(prompt)} | "
            f"history_turns={len(history) // 2} | pre_dns=[{dns_ms_str}]"
        )
        t0 = time.perf_counter()
        try:
            response = invoke_with_timeout(llm, payload, timeout_seconds=args.timeout)
            latency = round(time.perf_counter() - t0, 3)
            info = _extract_response_info(response)
            if args.multi_turn:
                history.append(("human", prompt))
                history.append(("ai", info["reply_preview"]))

            slow_flag = latency >= args.slow_threshold
            rec = {
                "call": idx,
                "status": "OK_SLOW" if slow_flag else "OK",
                "latency_s": latency,
                "prompt_chars": len(prompt),
                "history_turns": len(history) // 2,
                "dns_before": dns_before,
                "category": None,
                "error": None,
                **info,
            }
            records.append(rec)
            events.emit("call_result", **rec)
            logger.log(
                f"[call {idx:02d}/{args.calls:02d}] {rec['status']:<7} | {latency:6.2f}s | "
                f"tok={info['input_tokens']}/{info['output_tokens']} | reply='{info['reply_preview'][:70]}'"
            )
            if slow_flag:
                logger.log(
                    f"[call {idx:02d}/{args.calls:02d}] WARNING: latency {latency:.2f}s exceeded slow threshold ({args.slow_threshold}s); probing DNS/TLS..."
                )
                for item in quick_dns_probe(hosts):
                    logger.log(f"    post-slow DNS {item['host']}: ok={item['ok']} ({item['ms']} ms) {item['error'] or ''}")
        except Exception as exc:
            latency = round(time.perf_counter() - t0, 3)
            is_timeout = isinstance(exc, TimeoutError)
            ev = exception_evidence(exc)
            cls = classify_failure(ev, [])
            status_label = "TIMEOUT" if is_timeout else "FAIL"
            logger.log(
                f"[call {idx:02d}/{args.calls:02d}] {status_label:<7} | {latency:6.2f}s | "
                f"category={cls['category']} | {type(exc).__name__}: {exc}"
            )
            diag_record = net_diag.inspect(exc, stage="model_invocation", attempt=idx, turn=idx)
            final_cat = (diag_record.get("classification") or {}).get("category") or cls["category"]
            rec = {
                "call": idx,
                "status": status_label,
                "latency_s": latency,
                "prompt_chars": len(prompt),
                "history_turns": len(history) // 2,
                "dns_before": dns_before,
                "category": final_cat,
                "connectivity_after": diag_record.get("connectivity"),
                "process_scope": diag_record.get("process_scope"),
                "error": redact(f"{type(exc).__name__}: {exc}"),
            }
            records.append(rec)
            events.emit("call_result", **rec)

            # If a socket hung inside a reused client, rebuild the client so subsequent calls aren't stuck on the same dead pool
            if is_timeout and not args.fresh_client:
                logger.log("  -> Rebuilding LLM client after timeout to clear any wedged HTTP connection pool.")
                try:
                    llm = Config.get_llm(temperature=0, max_retries=args.max_retries)
                except Exception as rebuild_exc:
                    logger.log(f"  -> Client rebuild failed: {type(rebuild_exc).__name__}: {rebuild_exc}")

        if idx < args.calls and args.interval > 0:
            time.sleep(args.interval)

    # 4. Summary report
    ok_records = [r for r in records if r["status"] in ("OK", "OK_SLOW")]
    fail_records = [r for r in records if r["status"] not in ("OK", "OK_SLOW", "DRY_RUN")]
    latencies = [r["latency_s"] for r in ok_records]

    categories: dict[str, int] = {}
    for r in fail_records:
        cat = r.get("category") or "unknown"
        categories[cat] = categories.get(cat, 0) + 1

    summary_lines = [
        "=" * 72,
        "BURST DIAGNOSTIC SUMMARY",
        "=" * 72,
        f"Total calls      : {len(records)}",
        f"Succeeded        : {len(ok_records)} (slow >= {args.slow_threshold}s: {sum(1 for r in ok_records if r['status'] == 'OK_SLOW')})",
        f"Failed / Timeout : {len(fail_records)} (timeouts: {sum(1 for r in fail_records if r['status'] == 'TIMEOUT')})",
    ]
    if latencies:
        p95_idx = max(0, min(len(latencies) - 1, int(round(0.95 * (len(latencies) - 1)))))
        sorted_lat = sorted(latencies)
        summary_lines.append(
            f"Latency (OK)     : min={min(latencies):.2f}s | median={statistics.median(latencies):.2f}s | "
            f"p95={sorted_lat[p95_idx]:.2f}s | max={max(latencies):.2f}s"
        )
    if categories:
        summary_lines.append("Failure breakdown:")
        for cat, count in sorted(categories.items(), key=lambda kv: (-kv[1], kv[0])):
            summary_lines.append(f"  - {cat}: {count}")
    summary_lines.extend(
        [
            "",
            f"Saved logs:",
            f"  - Terminal log : {out_dir / 'run.log'}",
            f"  - Events JSONL : {events_path}",
            f"  - Summary      : {out_dir / 'summary.txt'}",
            f"  - Net diags    : {out_dir / 'network_diagnostics.txt'} (created only if failures occurred)",
        ]
    )

    summary_text = "\n".join(summary_lines)
    (out_dir / "summary.txt").write_text(summary_text + "\n", encoding="utf-8")
    for line in summary_lines:
        logger.log(line)

    return 1 if fail_records else 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fast Vertex AI / gcloud LLM burst & network/DNS hang diagnostic."
    )
    parser.add_argument("--calls", type=int, default=12, help="Number of LLM calls to send (default: 12).")
    parser.add_argument("--interval", type=float, default=1.0, help="Seconds to wait between calls (default: 1.0).")
    parser.add_argument("--timeout", type=float, default=45.0, help="Hard per-call timeout in seconds (default: 45.0).")
    parser.add_argument("--slow-threshold", type=float, default=15.0, help="Latency threshold (s) to flag slow calls (default: 15.0).")
    parser.add_argument("--max-retries", type=int, default=0, help="LangChain SDK internal retries (default: 0 so real errors surface immediately).")
    parser.add_argument("--payload-size", choices=("short", "medium", "large"), default="medium", help="Prompt size (default: medium).")
    parser.add_argument("--multi-turn", action="store_true", help="Accumulate 5-turn conversation history to mimic ablation sessions.")
    parser.add_argument("--fresh-client", action="store_true", help="Create a new ChatVertexAI client per call instead of reusing one.")
    parser.add_argument("--model", type=str, default=None, help="Override GEMINI_MODEL for this run.")
    parser.add_argument("--output", type=str, default=None, help="Custom output directory for logs.")
    parser.add_argument("--dry-run", action="store_true", help="Run without network or LLM calls.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    return run_burst(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
