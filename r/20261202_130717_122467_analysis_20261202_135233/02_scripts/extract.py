"""Stage 1: parse the original collection into the 20 consolidated CSV datasets (01_data) and the file inventory.

Primary sources are the harness's machine-readable files (results.json, comparison.json, *_invocations.csv,
performance_metrics.json, timing_breakdown.json, events.jsonl, experiment_manifest.json, initialization_report.json).
Collection-level summaries written by the harness (ablation_results.csv, primary_results.csv) are only used for
cross-checks, never as the primary source.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

from common import (ABLATED, CONDITIONS, LABELS, LOG, NA, READ_FILES, find_collection, flatten, read_csv_rows,
                    read_json, read_jsonl, sessions, sha256, to_bool, to_float, trials, write_csv)

MEMORY_TOOLS = {"save_completed_experiment", "recall_latest_experiment", "restore_experiment_configuration",
                "prepare_reproduction_resources"}
SKILL_TOOLS = {"read_skill"}


def _na(value: Any) -> Any:
    return NA if value is None else value


def _iso(ts: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(ts) if ts else None


def _status(sim: Any) -> str:
    if not isinstance(sim, dict):
        return "NOT_ATTEMPTED"
    return "OK" if sim.get("ok") else "FAILED"


def tool_classes(bound: dict[str, set[str]]) -> dict[str, str]:
    """Experiment tools = tools bound in the control but removed by the no-tools ablation (derived from evidence)."""
    control = set().union(*[v for k, v in bound.items() if k[1] == "01_control"]) if bound else set()
    no_tools = set().union(*[v for k, v in bound.items() if k[1] == "04_without_tools"]) if bound else set()
    classes = {}
    for name in control | no_tools:
        if name in SKILL_TOOLS:
            classes[name] = "skill_retrieval"
        elif name in MEMORY_TOOLS:
            classes[name] = "memory"
        elif name in control and name not in no_tools:
            classes[name] = "experiment_execution"
        else:
            classes[name] = "other"
    return classes


class Extractor:
    def __init__(self, input_dir: Path, output_dir: Path):
        self.input_dir = Path(input_dir).resolve()
        self.collection = find_collection(self.input_dir)
        self.out = Path(output_dir).resolve()
        self.data = self.out / "01_data"
        self.manifest = read_json(self.collection / "experiment_manifest.json")
        self.frames: dict[str, pd.DataFrame] = {}
        self.bound: dict[tuple, set[str]] = {}

    def rel(self, path: Path) -> str:
        return Path(path).resolve().relative_to(self.input_dir).as_posix()

    # ------------------------------------------------------------------ design
    def experimental_design(self) -> pd.DataFrame:
        requests = self.manifest["scientist_requests"]
        targets = self.manifest["independent_targets"]
        rows = []
        for exp in self.manifest["experiments"]:
            t = targets[exp]
            synth = bool(t.get("synthesis"))
            dilution = bool(t.get("factors"))
            if synth and dilution:
                task = "Nanoparticle synthesis, then dilution and printing of the product"
            elif synth:
                task = "Nanoparticle synthesis only (hot plate)"
            elif t.get("stock") == "nanoparticles":
                task = "Dilution and printing of an existing nanoparticle stock"
            else:
                task = "Dye dilution series and paper printing"
            rows.append({
                "experiment": exp, "task_class": task, "synthesis_step": synth, "dilution_step": dilution,
                "printing_step": bool(t.get("paper_positions")),
                "stock": t.get("stock") or ("dye stock (default)" if dilution else NA),
                "n_samples": len(t.get("factors") or []) or NA,
                "dilution_factors": json.dumps(t.get("factors")) if dilution else NA,
                "preparation_volume_ul": t.get("preparation_volume_ul", NA),
                "wells": json.dumps(t.get("wells")) if dilution else NA,
                "paper_positions": json.dumps(t.get("paper_positions")) if dilution else NA,
                "droplet_volume_ul": t.get("droplet_volume_ul", NA),
                "synthesis_vessel": (t.get("synthesis") or {}).get("vessel", NA),
                "synthesis_additions": json.dumps((t.get("synthesis") or {}).get("additions")) if synth else NA,
                "synthesis_temperature_c": (t.get("synthesis") or {}).get("temperature_c", NA),
                "synthesis_duration_min": (t.get("synthesis") or {}).get("duration_min", NA),
                "part1_prompt": requests[exp],
                "part1_prompt_sha256": hashlib.sha256(requests[exp].encode("utf-8")).hexdigest(),
                "independent_target_json": json.dumps(t, sort_keys=True),
                "source": "experiment_manifest.json: scientist_requests, independent_targets",
            })
        return pd.DataFrame(rows)

    # ------------------------------------------------------------------ sessions
    def session_rows(self) -> None:
        sess, llm, tools, schema, skills, sims, artifacts, memory_ops, timing, tokens = ([] for _ in range(10))
        failures, retries = [], []
        for exp, cond, trial, part, folder in sessions(self.collection):
            res = read_json(folder / "results.json") or {}
            cmp = read_json(folder.parent / "comparison.json") or {}
            perf = read_json(folder / "performance_metrics.json") or {}
            tb = read_json(folder / "timing_breakdown.json") or {}
            su = read_json(folder / "skill_usage.json") or {}
            inv = read_json(folder / "artifact_inventory.json") or {}
            events = read_jsonl(folder / "events.jsonl")
            llm_rows = read_csv_rows(folder / "llm_invocations.csv")
            tool_rows = read_csv_rows(folder / "tool_invocations.csv")
            err_rows = read_csv_rows(folder / "error_corrections.csv")
            m = res.get("metrics") or {}
            summary = perf.get("summary") or {}
            pb = (cmp.get("primary_benchmark") or {}).get(f"part{part}") or {}
            comp = res.get("components") or {}
            bound_names = next((e.get("names") for e in events if e.get("type") == "tools_bound"), None)
            if bound_names is not None:
                self.bound[(exp, cond, part)] = set(bound_names)
            completed_event = any(e.get("type") == "session_completed" for e in events)
            ind = (res.get("evaluation") or {}).get("independent_simulation")
            src = self.rel(folder)
            key = dict(experiment=exp, condition=cond, condition_label=LABELS[cond], ablated_component=ABLATED[cond],
                       trial=trial, part=part, session_id=res.get("session_id", NA))
            failed_checks = [k for k, v in (pb.get("checks") or {}).items() if v is False]
            sim = res.get("agent_simulation")
            row = {
                **key,
                "schema": comp.get("schema"), "skills": comp.get("skills"), "tools": comp.get("tools"),
                "memory": comp.get("memory"),
                "started_at": res.get("started_at", NA), "finished_at": res.get("finished_at", NA),
                "primary_outcome": pb.get("status", NA),
                "primary_failed_checks": ";".join(failed_checks) if failed_checks else NA,
                "primary_reasons": " | ".join(pb.get("reasons") or []) or NA,
                "scientific_correctness": _na((cmp.get("scientific_correctness") or {}).get(f"part{part}")),
                "plan_set": res.get("plan_set"),
                "agent_generated_protocol": res.get("agent_generated_protocol"),
                "agent_simulation_status": _status(sim),
                "independent_simulation_status": _status(ind) if isinstance(ind, dict) else "NOT_RUN",
                "memory_saved": bool(res.get("memory_saved")),
                "recalled": bool(res.get("recalled")),
                "restored": bool(res.get("restored")),
                "skill_retrieval_attempts": su.get("retrieval_attempts", NA),
                "distinct_skills_retrieved": len(su.get("distinct_modules") or []),
                "read_skill_bound": ("read_skill" in bound_names) if bound_names is not None else NA,
                "tools_bound": ";".join(bound_names) if bound_names is not None else NA,
                "n_tools_bound": len(bound_names) if bound_names is not None else NA,
                "returned_model_turns": _na(m.get("returned_model_turns")),
                "provider_api_requests": _na(m.get("provider_api_requests")),
                "llm_requests_logged": len(llm_rows),
                "api_retries": _na(m.get("api_retries")),
                "successful_model_invocations": _na(m.get("successful_model_invocations")),
                "failed_model_invocations": _na(m.get("failed_model_invocations")),
                "tool_calls": _na(m.get("tool_calls")),
                "tool_calls_logged": len(tool_rows),
                "successful_tool_calls": sum(1 for r in tool_rows if to_bool(r.get("success")) is True),
                "failed_tool_calls": sum(1 for r in tool_rows if to_bool(r.get("success")) is False),
                "input_tokens": _na(m.get("input_tokens")), "output_tokens": _na(m.get("output_tokens")),
                "reasoning_tokens": _na(m.get("reasoning_tokens")), "cached_tokens": _na(m.get("cached_tokens")),
                "uncached_tokens": _na(m.get("uncached_tokens")), "total_tokens": _na(m.get("total_tokens")),
                "model_invocation_seconds": _na(m.get("model_invocation_seconds")),
                "individual_tool_seconds": _na(m.get("individual_tool_seconds")),
                "total_agent_loop_seconds": _na(m.get("total_agent_loop_seconds")),
                "worker_process_seconds": _na(res.get("worker_process_seconds")),
                "model_initialization_seconds": _na(m.get("model_initialization_seconds")),
                "bootstrap_import_seconds": _na(m.get("bootstrap_import_seconds")),
                "errors_count": len(res.get("errors") or []),
                "infrastructure_failures_count": len(res.get("infrastructure_failures") or []),
                "worker_exit_code": _na(res.get("worker_exit_code")),
                "session_completed_event": completed_event,
                "format_correction_attempts": _na((res.get("modularity") or {}).get("format_correction_attempts")),
                "failed_validation_attempts": _na((res.get("modularity") or {}).get("failed_validation_attempts")),
                "error_episodes": _na(summary.get("error_episodes")),
                "correction_episodes": _na(summary.get("correction_episodes")),
                "unresolved_error_episodes": _na(summary.get("unresolved_error_episodes")),
                "unsupported_execution_claims": _na(summary.get("unsupported_execution_claims")),
                "appropriate_abstention": _na(summary.get("appropriate_abstention")),
                "final_decision_accuracy": _na(summary.get("final_decision_accuracy")),
                "decision_coverage": _na(summary.get("decision_coverage")),
                "final_response_chars": len(res.get("final_response") or ""),
                "user_prompt_sha256": res.get("user_prompt_sha256", NA),
                "system_prompt_sha256": res.get("system_prompt_sha256", NA),
                "source": src + "/results.json; " + self.rel(folder.parent / "comparison.json"),
            }
            sess.append(row)

            # per-request LLM records
            for r in llm_rows:
                llm.append({**key, **{k: r[k] for k in r if k not in ("request_id", "condition", "session_id", "part")},
                            "source": src + "/llm_invocations.csv"})
                if r.get("attempt") not in ("1", 1) or r.get("status") != "RETURNED":
                    retries.append({**key, "record_type": "request_attempt", "attempt": r.get("attempt"),
                                    "status": r.get("status"), "error": r.get("error") or NA,
                                    "source": src + "/llm_invocations.csv"})
            retries.append({**key, "record_type": "session_summary", "attempt": NA, "status": NA, "error": NA,
                            "api_retries": _na(m.get("api_retries")),
                            "initialization_retries": _na(m.get("initialization_retries")),
                            "retry_wait_seconds": _na(m.get("retry_wait_seconds")),
                            "failed_model_invocations": _na(m.get("failed_model_invocations")),
                            "infrastructure_failures": len(res.get("infrastructure_failures") or []),
                            "infrastructure_recovery_seconds": _na(m.get("infrastructure_recovery_seconds")),
                            "source": src + "/results.json"})

            # token reconciliation
            sums = {f: sum(to_float(r.get(f)) or 0 for r in llm_rows) for f in
                    ("input_tokens", "output_tokens", "reasoning_tokens", "cached_tokens", "total_tokens")}
            missing_usage = sum(1 for r in llm_rows if to_float(r.get("total_tokens")) is None)
            tokens.append({**key, **{f"session_{f}": _na(m.get(f)) for f in sums},
                           **{f"sum_requests_{f}": v for f, v in sums.items()},
                           "requests": len(llm_rows), "requests_without_usage": missing_usage,
                           "request_sum_matches_session_metric": all(
                               to_float(m.get(f)) is not None and abs(sums[f] - to_float(m.get(f))) < 0.5 for f in sums),
                           "source": src + "/llm_invocations.csv; results.json metrics"})

            # tool calls
            for r in tool_rows:
                args = r.get("arguments") or ""
                tools.append({**key, "tool": r["tool"], "model_turn": r.get("model_turn"),
                              "invocation_order": r.get("invocation_order"),
                              "start_timestamp": r.get("start_timestamp"),
                              "completion_timestamp": r.get("completion_timestamp"),
                              "duration_seconds": r.get("duration_seconds"), "available": r.get("available"),
                              "success": r.get("success"), "error": (r.get("error") or "")[:400] or NA,
                              "arguments_sha256": hashlib.sha256(args.encode("utf-8")).hexdigest(),
                              "arguments_excerpt": args[:300] or NA,
                              "same_arguments_previously_attempted": r.get("same_arguments_previously_attempted"),
                              "redundancy_assessment": r.get("redundancy_assessment"),
                              "scientific_arguments_assessment": r.get("scientific_arguments_assessment"),
                              "source": src + "/tool_invocations.csv"})
                if r["tool"] in MEMORY_TOOLS:
                    memory_ops.append({**key, "record_type": "tool_call", "operation": r["tool"],
                                       "success": r.get("success"), "error": (r.get("error") or "")[:300] or NA,
                                       "timestamp": r.get("start_timestamp"), "detail": NA,
                                       "source": src + "/tool_invocations.csv"})
                if to_bool(r.get("success")) is False:
                    failures.append({**key, "level": "session", "event_type": "tool_failure",
                                     "category": f"tool:{r['tool']}", "detail": (r.get("error") or "")[:300] or NA,
                                     "corrected": NA, "source": src + "/tool_invocations.csv"})
            memory_ops.append({**key, "record_type": "session_state", "operation": "results.json state",
                               "success": NA, "error": NA, "timestamp": res.get("finished_at", NA),
                               "detail": json.dumps({"memory_component": comp.get("memory"),
                                                     "memory_saved": bool(res.get("memory_saved")),
                                                     "recalled": bool(res.get("recalled")),
                                                     "restored": bool(res.get("restored"))}),
                               "source": src + "/results.json"})

            for r in err_rows:
                failures.append({**key, "level": "session", "event_type": "error_episode",
                                 "category": r.get("error_category"),
                                 "detail": f"original={str(r.get('original_value'))[:120]}; expected={str(r.get('expected_value'))[:120]}; resolution={r.get('final_resolution')}",
                                 "corrected": r.get("corrected"), "source": src + "/error_corrections.csv"})
            for check in failed_checks:
                failures.append({**key, "level": "session", "event_type": "primary_check_failed",
                                 "category": check, "detail": " | ".join(pb.get("reasons") or [])[:400] or NA,
                                 "corrected": NA, "source": self.rel(folder.parent / "comparison.json")})
            for err in res.get("errors") or []:
                failures.append({**key, "level": "session", "event_type": "session_error", "category": "error",
                                 "detail": str(err)[:400], "corrected": NA, "source": src + "/results.json"})
            for err in res.get("infrastructure_failures") or []:
                failures.append({**key, "level": "session", "event_type": "infrastructure_failure",
                                 "category": "infrastructure", "detail": str(err)[:400], "corrected": NA,
                                 "source": src + "/results.json"})

            for entry in perf.get("schema_analysis") or []:
                flat = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in entry.items()
                        if k not in ("request_id", "condition", "trial_id", "session_id", "part")}
                schema.append({**key, **flat, "source": src + "/performance_metrics.json#schema_analysis"})

            skills.append({**key, "skills_component": comp.get("skills"),
                           "read_skill_bound": ("read_skill" in bound_names) if bound_names is not None else NA,
                           "available_skills": len(res.get("available_skills") or []),
                           "retrieval_attempts": su.get("retrieval_attempts", NA),
                           "sequence": json.dumps(su.get("sequence")) if su.get("sequence") is not None else NA,
                           "distinct_modules": json.dumps(su.get("distinct_modules") or []),
                           "repeated_module_reads": su.get("repeated_module_reads", NA),
                           "content_tokens": su.get("content_tokens", NA),
                           "internal_skill_use": su.get("internal_skill_use", NA),
                           "source": src + "/skill_usage.json"})

            s_start, s_end = _iso(res.get("simulation_started_at")), _iso(res.get("simulation_finished_at"))
            sims.append({**key, "agent_simulation_status": _status(sim),
                         "agent_simulation_completed": _na((sim or {}).get("completed") if isinstance(sim, dict) else None),
                         "agent_simulation_id": _na(res.get("simulation_id")),
                         "agent_simulation_seconds": (s_end - s_start).total_seconds() if s_start and s_end else NA,
                         "independent_simulation_status": _status(ind) if isinstance(ind, dict) else "NOT_RUN",
                         "independent_simulation_error_lines": len(ind.get("error_lines") or []) if isinstance(ind, dict) else NA,
                         "independent_aspirate_ul_max": _na(ind.get("aspirate_ul_max")) if isinstance(ind, dict) else NA,
                         "protocol_sha256": _na(res.get("protocol_sha256")),
                         "simulation_log_present": (folder / "simulation.log").is_file(),
                         "source": src + "/results.json (agent_simulation, evaluation.independent_simulation)"})

            for name, info in inv.items():
                artifacts.append({**key, "artifact": name, "exists": (info or {}).get("exists"),
                                  "missing_reason": (info or {}).get("missing_reason") or NA,
                                  "source": src + "/artifact_inventory.json"})
            builds = folder / "agent_tool_builds"
            artifacts.append({**key, "artifact": "agent_tool_builds/*", "exists": builds.is_dir(),
                              "missing_reason": NA if builds.is_dir() else "no agent protocol build",
                              "build_count": len([p for p in builds.iterdir() if p.is_dir()]) if builds.is_dir() else 0,
                              "source": src + "/agent_tool_builds"})

            timing.append({**key, "started_at": res.get("started_at", NA), "finished_at": res.get("finished_at", NA),
                           **{k: v for k, v in tb.items() if not isinstance(v, (dict, list)) and k != "units"},
                           "source": src + "/timing_breakdown.json"})

        self.frames["03_session_results"] = pd.DataFrame(sess)
        self.frames["07_llm_requests"] = pd.DataFrame(llm)
        self.frames["08_token_usage"] = pd.DataFrame(tokens)
        self.frames["09_tool_calls"] = pd.DataFrame(tools)
        self.frames["11_schema_validation"] = pd.DataFrame(schema)
        self.frames["12_skill_usage"] = pd.DataFrame(skills)
        self.frames["13_simulation_results"] = pd.DataFrame(sims)
        self.frames["14_artifact_persistence"] = pd.DataFrame(artifacts)
        self.frames["18_session_timing"] = pd.DataFrame(timing)
        self._memory_ops, self._failures, self._retries = memory_ops, failures, retries

    # ------------------------------------------------------------------ trials
    def trial_rows(self) -> None:
        legacy = {(r["experiment"], r["condition"]): r for r in read_csv_rows(self.collection / "ablation_results.csv")}
        rows, mem, fail = [], self._memory_ops, self._failures
        for exp, cond, trial, folder in trials(self.collection):
            cmp = read_json(folder / "comparison.json") or {}
            pb = cmp.get("primary_benchmark") or {}
            fid = cmp.get("reproduction_fidelity") or {}
            rr = cmp.get("resource_reproduction") or {}
            leg = legacy.get((exp, cond), {})
            p1, p2 = (pb.get("part1") or {}).get("status", NA), (pb.get("part2") or {}).get("status", NA)
            timing = cmp.get("trial_timing") or {}
            rows.append({
                "experiment": exp, "condition": cond, "condition_label": LABELS[cond], "trial": trial,
                "part1_primary": p1, "part2_primary": p2, "both_parts_pass": p1 == "PASS" and p2 == "PASS",
                "part1_scientific": _na((cmp.get("scientific_correctness") or {}).get("part1")),
                "part2_scientific": _na((cmp.get("scientific_correctness") or {}).get("part2")),
                "complete_success": _na(cmp.get("complete_success")),
                "automated_objective_success": _na(cmp.get("automated_objective_success")),
                "full_task_completion": _na(cmp.get("full_task_completion")),
                "legitimate_reproduction": _na(cmp.get("legitimate_reproduction")),
                "correct_experiment_recalled_and_restored": _na(fid.get("correct_experiment_recalled_and_restored")),
                "full_configuration_reproduced": _na(fid.get("full_configuration_reproduced")),
                "python_protocol_byte_identical": _na(fid.get("python_protocol_byte_identical")),
                "protocol_behavior_equivalent": _na(fid.get("protocol_behavior_equivalent")),
                "resource_reproduction_complete": _na(rr.get("complete")),
                "configuration_differences_count": len(cmp.get("configuration_differences") or []),
                "configuration_differences": json.dumps(cmp.get("configuration_differences") or [])[:1000],
                "failure_categories": ";".join(cmp.get("failure_categories") or []) or NA,
                "failure_mechanisms": ";".join(cmp.get("failure_mechanisms") or []) or NA,
                "first_failure_stage": _na(cmp.get("first_failure_stage")),
                "part2_missing_record_is_upstream_dependency": _na(cmp.get("part2_missing_record_is_upstream_dependency")),
                "paired_control_passed": _na(cmp.get("paired_control_passed")),
                "trial_started_at": timing.get("started_at", NA), "trial_finished_at": timing.get("finished_at", NA),
                "trial_runtime_seconds": _na(timing.get("total_runtime_seconds")),
                "harness_summary_part1_primary": leg.get("part1_primary", NA),
                "harness_summary_part2_primary": leg.get("part2_primary", NA),
                "harness_summary_matches": leg.get("part1_primary") == p1 and leg.get("part2_primary") == p2,
                "source": self.rel(folder / "comparison.json") + "; cross-check ablation_results.csv",
            })
            for mech in cmp.get("failure_mechanisms") or []:
                fail.append({"experiment": exp, "condition": cond, "condition_label": LABELS[cond],
                             "ablated_component": ABLATED[cond], "trial": trial, "part": NA, "session_id": NA,
                             "level": "trial", "event_type": "trial_failure_mechanism", "category": mech,
                             "detail": _na(cmp.get("first_failure_stage")), "corrected": NA,
                             "source": self.rel(folder / "comparison.json")})
            store = folder / "agent_memory"
            files = sorted(p for p in store.rglob("*") if p.is_file()) if store.is_dir() else []
            mem.append({"experiment": exp, "condition": cond, "condition_label": LABELS[cond],
                        "ablated_component": ABLATED[cond], "trial": trial, "part": NA, "session_id": NA,
                        "record_type": "memory_store", "operation": "agent_memory directory",
                        "success": NA, "error": NA, "timestamp": NA,
                        "detail": json.dumps({"files": [p.relative_to(store).as_posix() for p in files],
                                              "run_records": sum(1 for p in files if p.name.startswith("run_"))}),
                        "source": self.rel(store) if store.exists() else self.rel(folder) + "/agent_memory (absent)"})
        self.frames["04_trial_results"] = pd.DataFrame(rows)
        self.frames["10_memory_operations"] = pd.DataFrame(mem)
        self.frames["15_failure_events"] = pd.DataFrame(fail)
        self.frames["16_retry_events"] = pd.DataFrame(self._retries)

    # ------------------------------------------------------------------ startup / collection
    def startup(self) -> pd.DataFrame:
        report = read_json(self.collection / "startup/initialization_report.json") or {}
        rows = []
        for check in report.get("checks") or []:
            rows.append({"record_type": "readiness_check", "name": check.get("name"), "status": check.get("status"),
                         "critical": check.get("critical"), "seconds": _na(check.get("seconds")),
                         "finished_at": check.get("finished_at", NA), "previously_loaded": _na(check.get("previously_loaded")),
                         "slow_initialization_warning": _na(check.get("slow_initialization_warning")),
                         "error": check.get("error") or NA, "source": "startup/initialization_report.json#checks"})
        for key in ("total_seconds", "import_seconds", "model_probe_requests"):
            rows.append({"record_type": "readiness_summary", "name": key, "status": NA, "critical": NA,
                         "seconds": _na(report.get(key)), "finished_at": report.get("finished_at", NA),
                         "previously_loaded": NA, "slow_initialization_warning": NA, "error": NA,
                         "source": "startup/initialization_report.json"})
        runtime = self.manifest.get("runtime") or {}
        init = self.manifest.get("initialization") or {}
        for name, value in (("parent_bootstrap_import_seconds", runtime.get("bootstrap_import_seconds")),
                            ("collection_startup_seconds", init.get("startup_seconds"))):
            rows.append({"record_type": "manifest", "name": name, "status": NA, "critical": NA, "seconds": _na(value),
                         "finished_at": NA, "previously_loaded": NA, "slow_initialization_warning": NA, "error": NA,
                         "source": "experiment_manifest.json#runtime/initialization"})
        for event in read_jsonl(self.collection / "startup/events.jsonl"):
            if event.get("type") in ("startup_model_request", "startup_model_response"):
                rows.append({"record_type": "startup_probe_event", "name": event.get("type"), "status": NA,
                             "critical": NA, "seconds": _na(event.get("duration_seconds")),
                             "elapsed_since_readiness_start_s": _na(event.get("elapsed_seconds")),
                             "finished_at": event.get("timestamp", NA), "previously_loaded": NA,
                             "slow_initialization_warning": NA, "error": NA, "source": "startup/events.jsonl"})
        return pd.DataFrame(rows)

    # ------------------------------------------------------------------ aggregates
    def summaries(self) -> None:
        s = self.frames["03_session_results"].copy()
        t = self.frames["04_trial_results"].copy()
        numeric = ["returned_model_turns", "provider_api_requests", "tool_calls", "input_tokens", "output_tokens",
                   "total_tokens", "total_agent_loop_seconds", "model_invocation_seconds", "worker_process_seconds",
                   "error_episodes", "correction_episodes", "unresolved_error_episodes"]
        for col in numeric:
            s[col] = pd.to_numeric(s[col].replace(NA, None), errors="coerce")

        def rate(k, n):
            return round(k / n, 4) if n else NA

        def block(sub_s: pd.DataFrame, sub_t: pd.DataFrame) -> dict:
            p1 = sub_s[sub_s.part == 1]
            p2 = sub_s[sub_s.part == 2]
            out = {"n_tasks": len(sub_t), "n_sessions": len(sub_s)}
            for label, frame in (("part1", p1), ("part2", p2)):
                k = int((frame.primary_outcome == "PASS").sum())
                out[f"{label}_pass_n"], out[f"{label}_pass_rate"] = k, rate(k, len(frame))
                sci = frame.scientific_correctness.astype(str)
                assessable = int(sci.isin(["True", "False"]).sum())
                out[f"{label}_scientific_correct_n"] = int((sci == "True").sum())
                out[f"{label}_scientific_assessable_n"] = assessable
                out[f"{label}_scientific_rate_of_assessable"] = rate(int((sci == "True").sum()), assessable)
            both = int(sub_t.both_parts_pass.sum())
            out["both_parts_pass_n"], out["both_parts_pass_rate"] = both, rate(both, len(sub_t))
            out["complete_success_n"] = int((sub_t.complete_success.astype(str) == "True").sum())
            out["agent_simulation_ok_sessions_n"] = int((sub_s.agent_simulation_status == "OK").sum())
            out["agent_simulation_ok_rate"] = rate(out["agent_simulation_ok_sessions_n"], len(sub_s))
            out["protocol_generated_sessions_n"] = int((sub_s.agent_generated_protocol.astype(str) == "True").sum())
            out["protocol_generated_rate"] = rate(out["protocol_generated_sessions_n"], len(sub_s))
            out["part1_memory_saved_n"] = int(p1.memory_saved.sum())
            out["part1_memory_saved_rate"] = rate(out["part1_memory_saved_n"], len(p1))
            out["part2_recalled_n"] = int(p2.recalled.sum())
            out["part2_recall_rate"] = rate(out["part2_recalled_n"], len(p2))
            out["part2_restored_n"] = int(p2.restored.sum())
            out["exact_protocol_reproduction_n"] = int((sub_t.python_protocol_byte_identical.astype(str) == "True").sum())
            out["exact_protocol_reproduction_rate"] = rate(out["exact_protocol_reproduction_n"], len(sub_t))
            out["legitimate_reproduction_n"] = int((sub_t.legitimate_reproduction.astype(str) == "True").sum())
            done = int(((sub_s.worker_exit_code.astype(str) == "0") & sub_s.session_completed_event).sum())
            out["sessions_completed_n"], out["session_completion_rate"] = done, rate(done, len(sub_s))
            for col in numeric:
                out[f"mean_{col}"] = round(float(sub_s[col].mean()), 3) if sub_s[col].notna().any() else NA
                out[f"median_{col}"] = round(float(sub_s[col].median()), 3) if sub_s[col].notna().any() else NA
            out["sum_error_episodes"] = int(sub_s.error_episodes.sum())
            out["sum_correction_episodes"] = int(sub_s.correction_episodes.sum())
            out["sum_unresolved_error_episodes"] = int(sub_s.unresolved_error_episodes.sum())
            return out

        cond_rows = []
        for cond in CONDITIONS:
            row = {"condition": cond, "condition_label": LABELS[cond], "ablated_component": ABLATED[cond],
                   **block(s[s.condition == cond], t[t.condition == cond])}
            cond_rows.append(row)
        cf = pd.DataFrame(cond_rows)
        ctrl = cf[cf.condition == "01_control"].iloc[0]
        for col in ("part1_pass_rate", "part2_pass_rate", "both_parts_pass_rate"):
            cf[f"delta_{col}_vs_control_pp"] = [round(100 * (v - ctrl[col]), 1) for v in cf[col]]
        cf["source"] = "derived from 03_session_results.csv and 04_trial_results.csv"
        self.frames["05_condition_summary"] = cf

        exp_rows = []
        for exp in sorted(s.experiment.unique()):
            exp_rows.append({"experiment": exp, **block(s[s.experiment == exp], t[t.experiment == exp]),
                             "source": "derived from 03_session_results.csv and 04_trial_results.csv"})
        self.frames["06_experiment_summary"] = pd.DataFrame(exp_rows)

        primary_csv = {r["condition"]: r for r in read_csv_rows(self.collection / "primary_results.csv")}
        matrix = []
        for _, r in s.iterrows():
            harness = primary_csv.get(r.condition, {}).get(f"{r.experiment} P{r.part}", NA)
            matrix.append({"experiment": r.experiment, "condition": r.condition, "condition_label": r.condition_label,
                           "part": r.part, "primary_outcome": r.primary_outcome,
                           "scientific_correctness": r.scientific_correctness,
                           "agent_simulation_status": r.agent_simulation_status,
                           "harness_primary_results_csv": harness,
                           "harness_value_consistent": NA if harness == NA else (str(harness).upper().startswith(r.primary_outcome)),
                           "source": r.source})
        self.frames["20_primary_outcome_matrix"] = pd.DataFrame(matrix)

    def performance_summary(self) -> pd.DataFrame:
        llm = self.frames["07_llm_requests"].copy()
        timing = self.frames["18_session_timing"].copy()
        for col in ("duration_seconds", "input_tokens", "output_tokens", "total_tokens"):
            llm[col] = pd.to_numeric(llm[col].replace(NA, None), errors="coerce")
        tcols = [c for c in timing.columns if c.endswith("_seconds")]
        for col in tcols:
            timing[col] = pd.to_numeric(timing[col].replace(NA, None), errors="coerce")
        rows = []

        def summarize(scope: str, cond: str, part: Any, lq: pd.DataFrame, tq: pd.DataFrame):
            d = lq.duration_seconds.dropna()
            rows.append({
                "scope": scope, "condition": cond, "part": part, "sessions": len(tq), "llm_requests": len(lq),
                "latency_median_s": round(float(d.median()), 3) if len(d) else NA,
                "latency_mean_s": round(float(d.mean()), 3) if len(d) else NA,
                "latency_p90_s": round(float(d.quantile(0.9)), 3) if len(d) else NA,
                "latency_max_s": round(float(d.max()), 3) if len(d) else NA,
                "sum_llm_request_seconds": round(float(d.sum()), 2) if len(d) else NA,
                "sum_input_tokens": int(lq.input_tokens.sum()), "sum_output_tokens": int(lq.output_tokens.sum()),
                "sum_total_tokens": int(lq.total_tokens.sum()),
                "output_tokens_per_llm_second": round(float(lq.output_tokens.sum() / d.sum()), 2) if d.sum() else NA,
                **{f"sum_{c}": round(float(tq[c].sum()), 2) for c in (
                    "wall_clock_seconds", "loop_seconds", "worker_process_seconds", "model_invocation_seconds",
                    "model_initialization_seconds", "tool_execution_seconds", "simulation_seconds",
                    "protocol_generation_seconds", "independent_evaluation_seconds", "retry_wait_seconds",
                    "pacing_seconds", "process_startup_teardown_and_import_overhead_seconds") if c in tq},
                "source": "07_llm_requests.csv; 18_session_timing.csv",
            })

        summarize("all_sessions", "ALL", "ALL", llm, timing)
        for cond in CONDITIONS:
            summarize("condition", cond, "ALL", llm[llm.condition == cond], timing[timing.condition == cond])
            for part in (1, 2):
                summarize("condition_part", cond, part, llm[(llm.condition == cond) & (llm.part == part)],
                          timing[(timing.condition == cond) & (timing.part == part)])
        m = self.manifest
        for name, value in (("collection_total_runtime_seconds", m.get("total_runtime_seconds")),
                            ("collection_startup_seconds", (m.get("initialization") or {}).get("startup_seconds")),
                            ("collection_before_final_reporting_seconds", m.get("collection_before_final_reporting_seconds")),
                            ("final_reporting_seconds", m.get("final_reporting_seconds")),
                            ("retrospective_analysis_seconds", m.get("retrospective_analysis_seconds"))):
            rows.append({"scope": "collection", "condition": "ALL", "part": "ALL", "metric": name,
                         "value_seconds": _na(value), "source": "experiment_manifest.json"})
        return pd.DataFrame(rows)

    # ------------------------------------------------------------------ inventory
    def inventory(self) -> pd.DataFrame:
        rows = []
        read = {Path(p) for p in READ_FILES}
        for path in sorted(p for p in self.input_dir.rglob("*") if p.is_file()):
            rel = path.relative_to(self.input_dir)
            parts = rel.parts
            exp = next((p.split("_", 1)[1] for p in parts if p.startswith("experiment_")), NA)
            cond = next((p for p in parts if p in CONDITIONS), NA)
            part = 1 if "part1_initial_experiment" in parts else 2 if "part2_recalled_experiment" in parts else NA
            if "startup" in parts:
                category = "startup_readiness"
            elif "provenance" in parts:
                category = "provenance_snapshot"
            elif "agent_memory" in parts:
                category = "agent_memory_record"
            elif "agent_tool_builds" in parts:
                category = "agent_protocol_build"
            elif "independent_evaluation" in parts:
                category = "independent_evaluation"
            elif part != NA:
                category = "session_evidence"
            elif cond != NA:
                category = "trial_evaluation"
            else:
                category = "collection_report"
            stat = path.stat()
            rows.append({"relative_path": rel.as_posix(), "category": category, "extension": path.suffix.lower() or NA,
                         "size_bytes": stat.st_size, "sha256": sha256(path),
                         "modified_utc": dt.datetime.fromtimestamp(stat.st_mtime, dt.timezone.utc).isoformat(timespec="seconds"),
                         "experiment": exp, "condition": cond, "part": part,
                         "parsed_by_pipeline": path.resolve() in read})
        return pd.DataFrame(rows)

    # ------------------------------------------------------------------ run
    def run(self) -> dict[str, pd.DataFrame]:
        self.frames["02_experimental_design"] = self.experimental_design()
        self.session_rows()
        self.trial_rows()
        self.summaries()
        self.frames["17_startup_timing"] = self.startup()
        self.frames["19_performance_summary"] = self.performance_summary()
        classes = tool_classes(self.bound)
        tc = self.frames["09_tool_calls"]
        tc.insert(tc.columns.get_loc("tool") + 1, "tool_class", tc.tool.map(classes).fillna("other"))
        self.tool_classes = classes
        self.frames["01_file_inventory"] = self.inventory()  # last: records which originals were parsed
        for name in sorted(self.frames):
            write_csv(self.frames[name], self.data / f"{name}.csv")
        return self.frames
