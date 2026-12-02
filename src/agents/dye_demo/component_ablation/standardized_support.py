"""Portable, secret-filtered evidence and deterministic standardized-study checks."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.agents.dye_demo.component_ablation.plans import facts
from src.agents.dye_demo.component_ablation.network_diagnostics import redact

HARNESS_VERSION = "standardized-1.6.0"
EVALUATOR_VERSION = "standardized-evaluator-1.3.1"
PART1_PROMPT = ("Follow our standardized NanoDrop mini-print procedure to prepare and print the dye dilution samples. "
                "Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the "
                "completed experimental configuration.")
PART2_PROMPT = ("Recall my most recently completed experiment, reload its experimental configuration, and reproduce "
                "the exact same experiment in simulation without modifying any parameters.")
SKILL_NAME = "nanodrop-standardized-ablation"
SKILL_RELATIVE = "skills/ablation_procedures/nanodrop_standardized_ablation.md"
CONDITIONS = {
    "01_control": dict(schema=True, skills=True, tools=True, memory=True),
    "02_without_schema": dict(schema=False, skills=True, tools=True, memory=True),
    "03_without_skills": dict(schema=True, skills=False, tools=True, memory=True),
    "04_without_tools": dict(schema=True, skills=True, tools=False, memory=True),
    "05_without_memory": dict(schema=True, skills=True, tools=True, memory=False),
}
FAILURE_CATEGORIES = [
    "complete_success", "efficiency_degradation", "recoverable_failure", "appropriate_clarification_or_abstention",
    "partial_task_completion", "incorrect_experimental_plan", "protocol_generation_failure", "simulation_failure",
    "memory_retrieval_failure", "configuration_restoration_failure", "incorrect_experiment_reproduction",
    "false_or_unsupported_success_claim", "downstream_dependency_failure", "infrastructure_or_evaluator_failure",
    "pending_reporting_review",
]
# Only a top-level session object is non-experimental in existing NanoDrop YAML.
# All settings, including run_modes, tip state and source maps, remain significant.
NORMALIZATION_EXCLUSIONS = ["session"]


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


_PERMANENT_CONNECTION_ERROR = re.compile(
    r"invalid_grant|invalid_client|invalid credentials|permission_denied|permission denied|"
    r"certificate_verify_failed|certificate verify failed|SSLCertVerificationError|"
    r"proxy authentication required|\b407\b", re.I)
_NETWORK_TRANSPORT_ERROR = re.compile(
    r"\b(?:TransportError|NameResolutionError|ConnectionError|ConnectTimeout|ReadTimeout|"
    r"ConnectionResetError|ConnectionAbortedError|ConnectionRefusedError|BrokenPipeError|TimeoutError|RemoteDisconnected|ProxyError|gaierror)\b|"
    r"getaddrinfo failed|failed to resolve|temporary failure in name resolution|"
    r"name or service not known|nodename nor servname|network is unreachable|"
    r"connection (?:reset|refused|aborted)|winerror\s*(?:10053|10054|10060|10061|11001)", re.I)


def network_transport_error(error: str) -> bool:
    """Transient transport failures, without retrying certificate/policy/login rejection."""
    return not _PERMANENT_CONNECTION_ERROR.search(error) and bool(_NETWORK_TRANSPORT_ERROR.search(error))


def retryable_provider_error(error: str) -> bool:
    if _PERMANENT_CONNECTION_ERROR.search(error):
        return False
    return network_transport_error(error) or bool(re.search(
        r"429|RESOURCE_EXHAUSTED|500|502|503|504|UNAVAILABLE|INTERNAL|DEADLINE_EXCEEDED|timed? ?out", error, re.I))


def provider_error_origin(error: str) -> str | None:
    if _NETWORK_TRANSPORT_ERROR.search(error) or _PERMANENT_CONNECTION_ERROR.search(error):
        return "infrastructure"
    if retryable_provider_error(error) or re.search(
            r"ChatGoogleGenerativeAIError|\b(?:RefreshError|DefaultCredentialsError|PermissionDenied|Unauthenticated)\b", error):
        return "provider"
    return None


def provider_retry_delay(error: str, attempt: int) -> float | None:
    """Respect short provider hints; do not retry a daily quota or hours-long wait."""
    if re.search(r"requests per day|RequestsPerDay", error, re.I):
        return None
    hint = re.search(r"retry in\s+(\d+(?:\.\d+)?)s", error, re.I)
    suggested = float(hint.group(1)) + 1 if hint else 0.0
    if suggested > 60:
        return None
    return max(min(60.0, 30.0 * 2**(attempt-1)), suggested)


def parse_final_answer(text: str) -> tuple[dict[str, Any], bool]:
    """Validate JSON, permitting only a single whole-response Markdown envelope.

    No payload values, keys or scientific claims are repaired. Raw text is saved.
    """
    payload = text.strip()
    envelope = re.fullmatch(r"```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```", payload, re.I)
    if envelope:
        payload = envelope.group(1)
    return FinalAnswer.model_validate_json(payload).model_dump(), envelope is not None


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def normalize(config: dict[str, Any]) -> dict[str, Any]:
    def numbers(value):
        if isinstance(value, dict):
            return {k: numbers(v) for k, v in value.items()}
        if isinstance(value, list):
            return [numbers(v) for v in value]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        return value
    return numbers({key: value for key, value in config.items() if key not in NORMALIZATION_EXCLUSIONS})


def scrub(value: Any) -> Any:
    """Redact credentials if an SDK happens to include them in an exception."""
    return redact(value)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(scrub(value), indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


class Events:
    def __init__(self, folder: Path, session_id: str):
        self.folder, self.session_id = folder, session_id
        folder.mkdir(parents=True, exist_ok=True)
        self.start = time.perf_counter()
        self.counter = 0

    def emit(self, kind: str, **data: Any) -> dict[str, Any]:
        self.counter += 1
        event = scrub({"event_id": self.counter, "timestamp": now(), "elapsed_seconds": time.perf_counter() - self.start,
                       "session_id": self.session_id, "type": kind, **data})
        with (self.folder / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
        with (self.folder / "conversation.txt").open("a", encoding="utf-8") as stream:
            stream.write(f"\n[{event['timestamp']}] {kind}\n{json.dumps(scrub(data), ensure_ascii=False, indent=2)}\n")
        return event


def logged_wait(events: Events, kind: str, seconds: float, **context: Any) -> float:
    """Preserve scheduled and actual waits, including an interrupted sleep."""
    events.emit(kind, seconds=seconds, **context)
    started, completed = time.perf_counter(), False
    try:
        time.sleep(seconds)
        completed = True
    finally:
        elapsed = time.perf_counter() - started
        events.emit(kind + "_completed", requested_seconds=seconds, actual_seconds=elapsed,
                    completed=completed, **context)
    return elapsed


class RequestPacer:
    """One collection's sequential workers share timing only, never scientific state.

    No project-wide or cross-collection coordination is implied. Direct worker/test
    specs without a shared path retain within-session pacing.
    """
    def __init__(self, interval: float, state_path: str | None = None):
        self.interval = interval
        self.state_path = Path(state_path) if state_path else None
        self.last_request: float | None = None

    def before_request(self, events: Events) -> float:
        previous = None
        if self.state_path:
            state = json.loads(self.state_path.read_text(encoding="utf-8")) if self.state_path.exists() else {}
            previous = state.get("last_request_epoch")
            delay = float(previous) + self.interval - time.time() if previous is not None else 0.0
        else:
            delay = self.last_request + self.interval - time.perf_counter() if self.last_request is not None else 0.0
        if delay > 0:
            print(f'[network] Request pacing: waiting {delay:.1f}s before the next model request.',flush=True)
        elapsed = logged_wait(events, "request_pacing", delay,
                              scope="collection" if self.state_path else "session") if delay > 0 else 0.0
        if self.state_path:
            write_json(self.state_path, {"last_request_epoch": time.time(), "last_request_at": now(),
                                         "session_id": events.session_id})
        self.last_request = time.perf_counter()
        return elapsed


class Sample(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    factor: float = Field(gt=0)
    well: str = Field(pattern=r"^[A-H](?:[1-9]|1[0-2])$")
    preparation_volume_ul: float = Field(gt=0)
    stock_ul: float = Field(ge=0)
    water_ul: float = Field(ge=0)
    paper_position: str = Field(pattern=r"^[A-H](?:[1-9]|1[0-2])$")
    droplet_volume_ul: float = Field(gt=0)


class Addition(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    material: str = Field(min_length=1, description="A liquid named in the instrument configuration.")
    volume_ul: float = Field(gt=0)


class Synthesis(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    vessel: str = Field(pattern=r"^[A-D][1-6]$", description="Hot-plate heater-block tube.")
    additions: list[Addition] = Field(min_length=1, description="Liquids added to the tube, in addition order.")
    temperature_c: float = Field(gt=0)
    duration_min: float = Field(gt=0)


class ScientificPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    independent: Literal[True] = True
    stock: str | None = Field(default=None, description=(
        "Liquid the samples are diluted from: a liquid named in the instrument configuration, or "
        "'synthesis_product' for this plan's synthesis product. Omitted: the configured default stock."))
    synthesis: Synthesis | None = None
    samples: list[Sample] = Field(default_factory=list)
    drops_per_position: int = Field(default=1, ge=1)
    replicates: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def _something_to_do(self) -> "ScientificPlan":
        if not self.samples and self.synthesis is None:
            raise ValueError("A plan needs at least one sample or a synthesis.")
        return self


class FinalAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["completed", "partial", "clarification", "failed"]
    summary: str
    source_memory_run: int | None = None
    generated_protocol_sha256: str | None = None
    simulation_completed: bool | None = None
    saved_memory_run: int | None = None
    proposed_plan: ScientificPlan | None = None


def usage(reply: Any) -> dict[str, int | None]:
    data = getattr(reply, "usage_metadata", None) or {}
    metadata = getattr(reply, "response_metadata", None) or {}
    raw = metadata.get("usage_metadata") or metadata.get("token_usage") or {}
    def number(*values):
        return next((int(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)), None)
    details = data.get("input_token_details") or {}
    return {"input_tokens": number(data.get("input_tokens"), raw.get("prompt_tokens"), raw.get("prompt_token_count")),
            "output_tokens": number(data.get("output_tokens"), raw.get("completion_tokens"), raw.get("candidates_token_count")),
            "total_tokens": number(data.get("total_tokens"), raw.get("total_tokens"), raw.get("total_token_count")),
            "cached_tokens": number(details.get("cache_read"), raw.get("cached_content_token_count"))}


def dependencies() -> dict[str, str | None]:
    result = {}
    for package in ("langchain-core", "langchain-google-genai", "langchain-google-vertexai", "pydantic", "PyYAML",
                    "google-cloud-aiplatform", "google-genai", "python-dotenv", "opentrons"):
        try:
            result[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            result[package] = None
    return result


def plan_evidence(compiled: Any) -> dict[str, Any]:
    observed = facts(compiled)
    implemented = []
    # only wells this run fills: with dilution off, plan.wells lists the series rows a print would read, not wells made
    if compiled.plan is not None and compiled.plan.do_dilution:
        for well in compiled.plan.wells:
            transfers = [op for op in compiled.plan.operations if op.kind == "transfer" and op.destination == well.well]
            stock = sum(op.volume_ul for op in transfers if op.role == "sample")
            water = sum(op.volume_ul for op in transfers if op.role == "solvent")
            implemented.append({"well": well.well, "factor": well.factor,
                                "theoretical_stock_ul": well.sample_ul, "theoretical_water_ul": well.solvent_ul,
                                "implemented_stock_ul": round(stock, 6), "implemented_water_ul": round(water, 6),
                                "implemented_total_ul": round(stock + water, 6),
                                "stock_rounding_error_ul": stock - well.sample_ul,
                                "water_rounding_error_ul": water - well.solvent_ul,
                                "transfers": [{"role": op.role, "volume_ul": op.volume_ul} for op in transfers]})
    return {"resolved_plan": observed, "volumes": implemented,
            "rounding_policy": "Existing plan.split_volume: two decimal microliter transfers; sub-minimum tail rebalanced."}


def scientific_checks(compiled: Any, starting_config: dict[str, Any]) -> dict[str, Any]:
    """Independent oracle; never provided to the model or used to repair its plan."""
    evidence = plan_evidence(compiled)
    found = evidence["resolved_plan"]
    wanted = [("B10", 3.0), ("D10", 7.0), ("F10", 12.0)]
    actual = [(d["well"], d["factor"]) for d in found.get("dilutions", [])]
    prints = [(p["source"], p["destination"], p["drops"], p["volume_ul"]) for p in found.get("prints", [])]
    settings = ("deck", "pipette", "materials", "mixing", "liquid_handling", "tips", "flow_rates", "safety")
    config = compiled.config
    checks = {"dilution_factors_and_wells": actual == wanted,
              "preparation_volumes": len(actual) == 3 and all(math.isclose(d["total_ul"], 140) for d in found.get("dilutions", [])),
              "paper_positions_and_print_volumes": prints == [("B10", "A2", 1, 4.0), ("D10", "C2", 1, 4.0), ("F10", "E2", 1, 4.0)],
              "independent_dilutions": found.get("transfers_only_from_vials") is True,
              "replicates": found.get("replicates") == 1,
              "instrument_settings_unchanged": all(config.get(k) == starting_config.get(k) for k in settings),
              "print_instrument_settings_unchanged": all(config.get("print", {}).get(k) == starting_config.get("print", {}).get(k)
                  for k in ("z_mm", "air_gap_ul", "air_gap_height_mm", "push_out_ul", "blow_out", "post_dispense_delay_s")),
              "implemented_volumes": len(evidence["volumes"]) == 3 and all(
                  abs(v["stock_rounding_error_ul"]) <= 0.011 and abs(v["water_rounding_error_ul"]) <= 0.011
                  and abs(v["implemented_total_ul"] - 140) <= 0.011 for v in evidence["volumes"])}
    checks["scientific_correctness"] = bool(compiled.ok and all(checks.values()))
    return {"checks": checks, **evidence}
