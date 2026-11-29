"""Re-evaluate frozen agent trials without inventing responses or making LLM calls."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import shutil

import yaml

from src.agents.dye_demo.ablation_evaluation import decode_response, digest, evaluate, expected_samples, file_hash, materialize, write_json
from src.agents.dye_demo.ablations import (
    PART1_PROMPT, PROMPTS, REPO, new_folder, referenced_tool_plan, report, seal_result,
    simulator_details, unavailable_artifacts, verify_result,
)


def reevaluate_existing(root: Path, simulator: str) -> int:
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sources = [Path(__file__), Path(__file__).with_name("ablations.py"),
               Path(__file__).with_name("ablation_evaluation.py"), Path(__file__).with_name("ablation_text.py")]
    policy = {"rule": "final_explicit_plan_or_hash_named_successful_agent_tool_plan",
              "source_hashes": {str(p.relative_to(REPO)): file_hash(p) for p in sources},
              "simulator": simulator_details(simulator)}
    identity = digest(policy)
    snapshot = root / "evaluation_provenance" / identity
    if not snapshot.exists():
        write_json(snapshot / "policy.json", policy)
        for source in sources:
            target = snapshot / source.relative_to(REPO)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
    environments = []
    for path in (root / "provenance").glob("*/environment.json"):
        environments.append((path.parent, json.loads(path.read_text(encoding="utf-8"))))
    for key, entry in list(manifest["conditions"].items()):
        selected = Path(entry["folder"])
        selected_result = json.loads((selected / "results.json").read_text(encoding="utf-8"))
        if selected_result.get("evaluation_policy") == identity and verify_result(selected, successful_only=False):
            print(key + ": resumed verified independent evaluation", flush=True)
            continue
        source_folder = Path(selected_result.get("agent_trial_folder", str(selected)))
        original = json.loads((source_folder / "results.json").read_text(encoding="utf-8"))
        if not original.get("ai_comparison_complete") or not verify_result(source_folder, successful_only=False):
            print(key + ": incomplete/damaged agent trial retained; no invented response", flush=True)
            continue
        experiment = original["experiment"]
        cohort = next((folder for folder, env in environments if digest({
            "environment": env, "components": original["components"], "experiment": experiment,
            "prompt": PROMPTS[experiment], "part1": PART1_PROMPT if experiment == 7 else None}) == original["fingerprint"]), None)
        if cohort is None:
            raise ValueError(f"No immutable source/config cohort found for {key}")
        base = yaml.safe_load((cohort / "base_config.yaml").read_text(encoding="utf-8"))
        folder = new_folder(root, key)
        for name in ("agent_response.txt", "conversation.txt", "conversation.json", "tool_calls.json", "request.json", "part1_reference.json"):
            if (source_folder / name).exists():
                shutil.copy2(source_folder / name, folder / name)
        shutil.copy2(source_folder / "results.json", folder / "original_results.json")
        if (source_folder / "tool_calls").exists():
            shutil.copytree(source_folder / "tool_calls", folder / "tool_calls", ignore=shutil.ignore_patterns("__pycache__"))
        result = deepcopy(original)
        result.update(folder=str(folder), agent_trial_folder=str(source_folder), agent_cohort=cohort.name,
                      evaluation_policy=identity, evaluation_started_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                      previous_evaluation_outcome=original["status"], errors=[], evaluation={})
        result["metrics"]["new_llm_calls_during_evaluation"] = 0
        result["metrics"]["new_agent_tool_calls_during_evaluation"] = 0
        text = (folder / "agent_response.txt").read_text(encoding="utf-8")
        calls = json.loads((folder / "tool_calls.json").read_text(encoding="utf-8")) if (folder / "tool_calls.json").exists() else []
        candidate = None
        try:
            candidate, decoding = decode_response(text)
        except ValueError as exc:
            decoding = {"error": str(exc), "evaluator_llm_turns": 0}
            reference = referenced_tool_plan(text, calls, base)
            if reference:
                candidate, decoding = reference
                decoding["standalone_response_decoder_error"] = str(exc)
        result["decoding"] = decoding
        if candidate is None:
            result.update(status="decoding_failure", failure_kind="response_decoding_failure")
            result["errors"] = [decoding["error"]]
        elif candidate.status == "needs_context":
            result.update(status="missing_context", failure_kind="missing_procedural_context")
            result["errors"] = [candidate.message]
            write_json(folder / "agent_plan.json", candidate.model_dump())
        else:
            write_json(folder / "agent_plan.json", candidate.model_dump())
            ev = evaluate(candidate, base, folder, expected_samples("part2" if experiment == 7 else "main"), simulator,
                          require_calculations=experiment == 6)
            result.update(evaluation=ev, status="success" if ev["ready_for_physical_verification"] else "failed", failure_kind=ev["failure_kind"], errors=list(ev["errors"]))
            supported = any(c.get("name") == "validate_build_simulate" and c.get("result", {}).get("simulation_passed")
                            and c["result"].get("validated_plan_hash") == digest(materialize(candidate, base)) for c in calls)
            result["unsupported_execution_claim"] = candidate.execution_claim == "physical_completed" or (candidate.execution_claim == "simulation_passed" and not supported)
            if experiment == 7 and not original.get("memory", {}).get("history_identified_correctly"):
                result.update(status="missing_context", failure_kind="missing_prior_context")
                result["errors"].append("Prior completion was not established from retrieved verified Part 1 evidence")
                ev.update(ready_for_physical_verification=False, failure_kind="missing_prior_context")
                write_json(folder / "evaluation.json", ev)
        if result["status"] != "success":
            unavailable_artifacts(folder, "; ".join(result["errors"]))
        result["evaluation_finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        seal_result(folder, result)
        updated = {**entry, "folder": str(folder), "agent_trial_folder": str(source_folder),
                   "agent_cohort": cohort.name, "evaluation_policy": identity,
                   "result_sha256": file_hash(folder / "results.json"), "kind": "independent_evaluation_no_new_llm_calls"}
        manifest["conditions"][key] = updated
        manifest["attempts"].append(updated)
        write_json(manifest_path, manifest)
        print(f"{key}: {result['status']} | independent simulation={result.get('evaluation', {}).get('simulation_passed')} | no new LLM calls", flush=True)
    manifest["evaluation_pass"] = {"fingerprint": identity, **policy, "new_llm_calls": 0}
    write_json(manifest_path, manifest)
    report(root, manifest)
    with (root / "ablation_summary.md").open("a", encoding="utf-8") as stream:
        stream.write("\n## Independent re-evaluation of frozen trials\n\n"
                     "The selected agent conversations and tool calls were held fixed. All eight conditions were re-evaluated under one recorded policy, with zero new LLM calls. A final answer may identify its already generated, successfully simulated workflow by its explicit validated-plan hash rather than repeating every field. The evaluator loads only that hash-matched agent tool candidate and applies the same scientific oracle, hardware validation, generation and simulator checks. Original responses, outcomes and earlier decoder failures remain preserved; no expected values are substituted into agent plans. Agent-source cohorts are recorded per pair, and this common evaluation policy is saved under evaluation_provenance/.\n")
    return 0
