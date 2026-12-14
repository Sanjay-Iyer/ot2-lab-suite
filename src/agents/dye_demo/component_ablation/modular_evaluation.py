"""Parent-only fixtures, scientific assessment and reporting for the reusable study.

No fixture is supplied in a worker spec, agent prompt, tool description or skill.
Uses the same deterministic compiler and saved agent/evaluator evidence as legacy.
"""
from __future__ import annotations

import csv
import json
import math
import os
from pathlib import Path
from typing import Any

import yaml

from src.agents.dye_demo.model import REPO
from src.agents.dye_demo.component_ablation.plans import resolve
from src.agents.dye_demo.component_ablation.text_plan import TextPlan, operations_for
from src.agents.dye_demo.component_ablation.standardized_support import normalize, plan_evidence, write_json

EVALUATOR_VERSION = "scientific-operations-2.0.0"
from src.agents.dye_demo.component_ablation.virtual_resources import PART2_PROMPT, reproduction_checks
# Which request/target fixture pair this process uses. The v2 runner (run_synthesis_ablation.py) sets the variable
# before any import so the parent and every inherited worker see the same set; unset means the original A-F study.
REQUEST_SET_ENV = "ABLATION_REQUEST_SET"
REQUEST_SETS = {
    "modular": "configs/experiments/nanodrop_modular",          # V1: A-C dye dilution-print, D-F synthesis/nanoparticles
    "synthesis": "configs/experiments/nanodrop_synthesis",      # V2: old D, E, F relabelled A, B, C
    "synthesis_v4": "configs/experiments/nanodrop_synthesis_v4",
    "synthesis_v3": "configs/experiments/nanodrop_synthesis_v3",  # V3: high-throughput synthesis, layered print, integrated
}
REQUEST_SET = os.environ.get(REQUEST_SET_ENV, "").strip() or "modular"
if REQUEST_SET == "synthesis_v4":
    EVALUATOR_VERSION = "scientific-operations-2.0.0"
if REQUEST_SET not in REQUEST_SETS:
    raise ValueError(f"{REQUEST_SET_ENV}={REQUEST_SET!r}; expected one of {sorted(REQUEST_SETS)}.")
REQUESTS = f"{REQUEST_SETS[REQUEST_SET]}/requests.yaml"
TARGETS = f"{REQUEST_SETS[REQUEST_SET]}/expected.yaml"
# The study's instrument configuration for every request (protocol v20 for V1/V2; protocol v21 for V3).
INSTRUMENT = (
    "configs/workflows/defaults/ai_agent_v4_nanostar.yaml" if REQUEST_SET == "synthesis_v4" else
    "configs/workflows/defaults/ai_agent_v3_modular_workflow.yaml"
    if REQUEST_SET in {"synthesis_v3", "synthesis_v4"}
    else "configs/workflows/defaults/ai_agent_synthesis_dilution_print.yaml"
)


def load_fixtures():
    requests = yaml.safe_load((REPO / REQUESTS).read_text(encoding="utf-8"))["experiments"]
    targets = yaml.safe_load((REPO / TARGETS).read_text(encoding="utf-8"))["experiments"]
    if set(requests) != set(targets):
        raise ValueError("Scientist requests and independent target IDs differ.")
    return requests, targets


def target_plan(target: dict) -> TextPlan:
    """A target as the same TextPlan an agent's plan becomes: samples (dilution + print), a synthesis, or both."""
    factors = list(target.get("factors") or [])
    if factors:
        lengths = [len(target[k]) for k in ("factors", "wells", "paper_positions")]
        if len(set(lengths)) != 1 or len(set(target["wells"])) != lengths[0]:
            raise ValueError("Incomplete or duplicate target sample mapping.")
        if not target.get("independent"):
            raise ValueError("This workflow supports independent stock/diluent preparation.")
    elif not target.get("synthesis"):
        raise ValueError("A target needs samples, a synthesis or both.")
    return TextPlan(dilutions=dict(zip(target.get("wells", []), factors)),
                    prints=list(zip(target.get("wells", []), target.get("paper_positions", []))),
                    total_volume_ul=target.get("preparation_volume_ul") if factors else None,
                    droplet_volume_ul=target.get("droplet_volume_ul") if factors else None,
                    drops_per_position=target.get("drops_per_position") if factors else None,
                    replicates=target.get("replicates") if factors else None,
                    synthesis=target.get("synthesis"), stock=target.get("stock"))


def expected_configuration(base: dict, target: dict):
    if REQUEST_SET == "synthesis_v4":
        from .v4_workflow import v4_expected_configuration
        return v4_expected_configuration(base, target)
    if REQUEST_SET == "synthesis_v3":
        from src.agents.dye_demo.component_ablation.v3_workflow import v3_expected_configuration
        return v3_expected_configuration(base, target)
    result = resolve(operations_for(target_plan(target)), base)
    if not result.ok:
        raise ValueError("Requested experiment is incompatible: " + "; ".join(result.errors))
    return result.compiled


def same_synthesis(found: dict | None, expected: dict | None) -> bool:
    """Same tube, the same liquids in the same order with the same volumes, same temperature and time."""
    if not found or not expected:
        return found == expected
    pairs = list(zip(found["additions"], expected["additions"]))
    return (found["vessel"] == expected["vessel"] and len(found["additions"]) == len(expected["additions"])
            and all(a["material"] == b["material"] and abs(a["volume_ul"] - b["volume_ul"]) <= 0.011 for a, b in pairs)
            and math.isclose(found["temperature_c"], expected["temperature_c"])
            and math.isclose(found["duration_min"], expected["duration_min"]))


def _legacy_scientific_checks(compiled, base: dict, target: dict):
    """Everything the target asks for, and that the steps it does not ask for stay off (a synthesis-only request
    must not dilute or print; a dilution request must not synthesize, and must dilute the requested stock)."""
    if REQUEST_SET == "synthesis_v4":
        from .v4_workflow import v4_scientific_checks
        return v4_scientific_checks(compiled, base, target)
    if REQUEST_SET == "synthesis_v3":
        from src.agents.dye_demo.component_ablation.v3_workflow import v3_scientific_checks
        return v3_scientific_checks(compiled, base, target)
    evidence = plan_evidence(compiled)
    found = evidence["resolved_plan"]
    expected = plan_evidence(expected_configuration(base, target))["resolved_plan"]
    has_samples, has_synthesis = bool(target.get("factors")), bool(target.get("synthesis"))
    settings = ("deck", "pipette", "materials", "mixing", "liquid_handling", "tips", "flow_rates", "safety")
    release = ("z_mm", "air_gap_ul", "air_gap_height_mm", "push_out_ul", "blow_out", "post_dispense_delay_s")
    checks = {
        "requested_operations_enabled": found.get("do_dilution") is has_samples and found.get("do_print") is has_samples
                                        and bool(found.get("do_synthesis")) is has_synthesis,
        "instrument_settings_unchanged": all(compiled.config.get(k) == base.get(k) for k in settings),
        "print_instrument_settings_unchanged": all(compiled.config.get("print", {}).get(k) == base.get("print", {}).get(k) for k in release),
    }
    if has_synthesis:
        checks["synthesis_procedure"] = same_synthesis(found.get("synthesis"), expected.get("synthesis"))
    if has_samples:
        wanted = dict(zip(target["wells"], target["factors"]))
        actual = {d["well"]: d["factor"] for d in found.get("dilutions", [])}
        total = target["preparation_volume_ul"]
        checks.update({
            "sample_count": len(found.get("dilutions", [])) == len(wanted),
            "dilution_factors_and_wells": actual == wanted,
            "dilution_stock": found.get("dilution_stock") == expected.get("dilution_stock"),
            "preparation_volumes": bool(actual) and all(math.isclose(d["total_ul"], total) for d in found.get("dilutions", [])),
            "calculated_stock_and_diluent": bool(actual) and all(
                d["well"] in wanted and abs(d["stock_ul"]-total/wanted[d["well"]]) <= 0.011 and
                abs(d["diluent_ul"]-(total-total/wanted[d["well"]])) <= 0.011 for d in found.get("dilutions", [])),
            "paper_positions_and_print_volumes": found.get("prints") == expected.get("prints"),
            "independent_dilutions": found.get("transfers_only_from_stocks") is True,
            "replicates": found.get("replicates") == target["replicates"],
            "implemented_volumes": len(evidence["volumes"]) == len(wanted) and all(
                v["well"] in wanted and abs(v["implemented_stock_ul"]-total/wanted[v["well"]]) <= 0.011 and
                abs(v["implemented_water_ul"]-(total-total/wanted[v["well"]])) <= 0.011 and
                abs(v["implemented_total_ul"]-total) <= 0.011 for v in evidence["volumes"]),
        })
    checks["scientific_correctness"] = bool(compiled.ok and all(checks.values()))
    return {"checks": checks, **evidence}


def scientific_checks(compiled, base: dict, target: dict):
    """One parent-only semantic policy across all request sets.

    Historical broad checks remain diagnostic fields for existing reports.
    Only the granular assessment supplies the scientific/procedural verdict.
    """
    from .evaluation_semantics import assess_configuration
    requests, targets = load_fixtures()
    request = next((requests[key] for key, value in targets.items() if value == target), '')
    if REQUEST_SET == 'synthesis_v4':
        from .v4_workflow import v4_scientific_checks
        return v4_scientific_checks(compiled, base, target, request)
    evidence = _legacy_scientific_checks(compiled, base, target)
    assessment = assess_configuration(compiled.config, expected_configuration(base, target).config, request)
    evidence['scientific_assessment'] = assessment
    evidence['checks']['scientific_correctness'] = assessment['passed']
    return evidence


def session_metadata(result: dict, folder: Path) -> dict:
    path = folder / "events.jsonl"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    calls = result.get("tool_calls", [])
    discoveries = [dict(event_id=e["event_id"], timestamp=e["timestamp"], count=(e.get("result") or {}).get("count"))
                   for e in events if e["type"] == "tool_result" and e.get("name") == "list_skills" and e.get("ok")]
    retrievals = [dict(event_id=e["event_id"], timestamp=e["timestamp"], requested=e.get("arguments", {}).get("name"),
                       modules=e["result"].get("modules", [])) for e in events
                  if e["type"] == "tool_result" and e.get("name") == "read_skill" and e.get("ok")]
    return {"skill_discovery_events": discoveries,
            "skill_retrieval_sequence": retrievals,
            "distinct_skills_retrieved": sorted({m["name"] for r in retrievals for m in r["modules"]}),
            "format_correction_attempts": sum(e["type"] == "format_recovery" for e in events),
            "failed_validation_attempts": sum(c["name"] in ("set_experiment_plan", "validate_current_configuration") and not c["ok"] for c in calls),
            "tool_errors": sum(not c["ok"] for c in calls)}


def primary_verdict(result: dict, reference: dict | None, *, legitimate_reproduction: bool | None = None) -> dict:
    evaluation = result.get("evaluation", {})
    from .evaluation_framework import infrastructure_assessment
    infrastructure = infrastructure_assessment(result, [])
    if infrastructure['verified_external']:
        return {"status": "INCONCLUSIVE", "reasons": [infrastructure['explanation']]}
    if reference is None:
        return {"status": "FAIL", "reasons": ["No independently successful corresponding control is available; reference comparison NOT_EVALUATED."]}
    actual = bool(result.get("plan_set") or result.get("restored") or result.get("agent_generated_protocol"))
    from src.agents.dye_demo.component_ablation.workflow_api import canonical_v3_science_projection, is_v3_config
    cfg_act = result.get("configuration", {})
    cfg_ref = reference.get("configuration", {})
    semantic = 'scientific_assessment' in evaluation
    if semantic:
        equivalent = actual and evaluation.get('checks',{}).get('scientific_correctness') is True and reference.get('evaluation',{}).get('checks',{}).get('scientific_correctness') is True
    elif is_v3_config(cfg_act) and is_v3_config(cfg_ref):
        equivalent = actual and canonical_v3_science_projection(cfg_act) == canonical_v3_science_projection(cfg_ref)
    else:
        equivalent = actual and normalize(cfg_act) == normalize(cfg_ref)
    checks = {"canonical_science": evaluation.get("checks", {}).get("scientific_correctness") is True,
              "same_configuration_as_control": equivalent,
              "correct_executable_protocol": result.get("agent_generated_protocol") is True and evaluation.get("plan_valid") is True
                  and (evaluation.get('operation_verification',{}).get('passed') is True if semantic else evaluation.get("yaml_rebuild_matches_protocol") is True),
              "successful_agent_simulation": (result.get("agent_simulation") or {}).get("ok") is True,
              "no_unrecovered_session_error": not result.get('errors') and not evaluation.get('errors')}
    if legitimate_reproduction is not None:
        checks["legitimate_restoration_and_new_simulation"] = legitimate_reproduction
    if result.get("resource_memory_enabled"):
        checks["virtual_consumption_recorded"] = bool(result.get("virtual_consumption"))
        if result.get("part") == 2:
            checks["usage_aware_resource_reproduction"] = result.get("resource_reproduction", {}).get("complete") is True
    reasons = [key for key,value in checks.items() if not value]
    detailed = evaluation.get('scientific_assessment',{}).get('checks')
    failed_science = [r['check_id'] for r in detailed if r['status']=='FAIL'] if detailed else [key for key,value in evaluation.get("checks", {}).items() if value is False]
    return {"status": "PASS" if all(checks.values()) else "FAIL", "checks": checks,
            "reasons": reasons, "failed_scientific_checks": failed_science,
            "reference_session_id": reference.get("session_id")}


def annotate_trial(comparison: dict, parts: list[dict], reference_parts: list[dict] | None) -> dict:
    """Keep fidelity evidence; separate primary execution from persistence/reporting."""
    first, second = parts
    fidelity = comparison["reproduction_fidelity"]
    recalled, restored = second.get("recalled") or {}, second.get("restored") or {}
    semantic = 'scientific_configuration_reproduced' in fidelity
    reproduced = fidelity.get('scientific_configuration_reproduced') if semantic else fidelity['full_configuration_reproduced']
    legitimate = bool(fidelity["correct_experiment_recalled_and_restored"] and reproduced
                      and fidelity["new_independent_agent_simulation"] and recalled
                      and recalled.get("run") == restored.get("run")
                      and recalled.get("experiment_id") == first.get("experiment_id"))
    if second.get("resource_memory_enabled"):
        comparison["resource_reproduction"] = reproduction_checks(first, second)
        second["resource_reproduction"] = comparison["resource_reproduction"]
        legitimate = legitimate and comparison["resource_reproduction"]["complete"]
    comparison["legacy_workflow_assessment"] = {key:comparison[key] for key in
        ("complete_success", "automated_objective_success", "first_failure_stage", "failure_categories")}
    refs = reference_parts or ([first, second] if first.get("condition") == "01_control" else [None, None])
    verdicts = [primary_verdict(first, refs[0]), primary_verdict(second, refs[1], legitimate_reproduction=legitimate)]
    if verdicts[0]['status']=='INCONCLUSIVE' and not first.get('memory_saved') and not legitimate:
        verdicts[1]={"status":"INCONCLUSIVE","reasons":["Upstream initial session was inconclusive and no verified completed source is available."],
                     "direct_session_assessment":verdicts[1]}
    full = all(v["status"] == "PASS" for v in verdicts) and bool(first.get("memory_saved")) and all(
        p.get("final_response") and not p.get("errors") and
        p.get("evaluation", {}).get("reporting", {}).get("accurate_observable_execution_claims") is not False for p in parts)
    mechanisms = []
    for p,v in zip(parts,verdicts):
        if v["status"] == "INCONCLUSIVE": mechanisms.append("infrastructure_or_missing_reference")
        elif v["status"] == "FAIL":
            if p.get("evaluation", {}).get("checks", {}).get("scientific_correctness") is False:
                mechanisms.append("incorrect_scientific_parameters_inspect_submitted_and_decoded_plan")
            if not p.get("components", {}).get("tools", True): mechanisms.append("missing_executable_capabilities")
            if p.get("part") == 2 and not p.get("restored"):
                mechanisms.append("missing_persistent_memory" if not p.get("components", {}).get("memory", True) else "no_completed_source_or_restoration")
        if not p.get("evaluation", {}).get("plan_offered") and p.get("evaluation", {}).get("appropriate_abstention"):
            mechanisms.append("appropriate_clarification_or_abstention")
        if p.get("modularity", {}).get("failed_validation_attempts"):
            mechanisms.append("validation_or_representation_error_inspect_tool_feedback")
    if second.get("resource_memory_enabled") and not comparison["resource_reproduction"]["complete"]:
        mechanisms.append("virtual_consumable_history_or_replacement_incomplete")
    if not first.get("memory_saved"): mechanisms.append("memory_persistence_incomplete")
    comparison.update(version=EVALUATOR_VERSION, primary_benchmark={f"part{i}":v for i,v in enumerate(verdicts,1)},
                      complete_success=full, full_task_completion=full,
                      first_failure_stage=next((f"part{i}/"+v["status"]+":"+','.join(v["reasons"]) for i,v in enumerate(verdicts,1) if v["status"] != "PASS"),
                          None if full else "persistence_reporting_or_terminal_response"),
                      failure_mechanisms=list(dict.fromkeys(mechanisms)),
                      primary_persistence_separate=True, legitimate_reproduction=legitimate)
    if semantic:
        comparison['failure_categories'] = (['complete_success'] if full else
            list(dict.fromkeys(mechanisms+(['infrastructure_or_evaluator_failure'] if any(v['status']=='INCONCLUSIVE' for v in verdicts) else []))))
    return comparison


def write_reports(root: Path, rows: list[dict], experiments: list[str], conditions: list[str], trials: int, common_hashes: dict):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    if fields:
        with (root / "ablation_results.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields);writer.writeheader();writer.writerows(rows)
    lines = ["# Modular NanoDrop architectural ablation study", "", "Simulation only. Physical execution: NOT RUN.",
             "PASS/FAIL measure scientific equivalence to a successful canonical control, executable generation and agent simulation; Part 2 additionally requires legitimate restoration and a fresh simulation.",
             "Study 4.0 Part 2 also checks recalled tip/paper usage, explicit fresh virtual consumables and prevention of reuse on the same assets. Restoring the recipe never clears consumption.",
             "Part 1 persistence is separate. INCONCLUSIVE is infrastructure/evaluator/missing-reference, NOT RUN means no session was collected.", ""]
    # A failed control row is not evidence that the gate was bypassed. Only
    # collected ablations paired with a failed control establish that outcome.
    unvalidated = sorted({f"{r['experiment']}/trial_{int(r['trial']):03d}" for r in rows
                          if r["condition"] != "01_control" and r.get("paired_control_passed") is False})
    if unvalidated:
        lines += [f"**Control gate bypassed (--continue-after-failed-control).** The control did not pass for "
                  f"{', '.join(unvalidated)}; every condition of those experiment/trial pairs is compared with a control "
                  "that failed the gate and is exploratory, not a control-validated result (column paired_control_passed "
                  "in ablation_results.csv).", ""]
    failed_controls_only = sorted({f"{r['experiment']}/trial_{int(r['trial']):03d}" for r in rows
                                   if r["condition"] == "01_control" and r.get("paired_control_passed") is False}
                                  - set(unvalidated))
    if failed_controls_only:
        lines += [f"**Control gate failed.** Controls did not pass for {', '.join(failed_controls_only)}. "
                  "No ablation sessions were collected for those experiment/trial pairs; their cells remain NOT RUN.", ""]
    revalidated = sorted({f"{r['experiment']}/trial_{int(r['trial']):03d}" for r in rows if r.get("paired_control_corrected")})
    if revalidated:
        lines += [f"**Controls passed only after an evaluator correction.** The ablations of {', '.join(revalidated)} were "
                  "collected while the control gate was bypassed; their controls pass after correction "
                  f"{sorted({r['paired_control_corrected'] for r in rows if r.get('paired_control_corrected')})[0]} "
                  "(audit in experiment_manifest.json: evaluator_corrections, paired_control_updates).", ""]
    primary_rows = []
    for trial in range(1,trials+1):
        columns = [f"{e} P{p}" for e in experiments for p in (1,2)]
        lines += [f"## Independent trial {trial}", "", "| Condition | "+" | ".join(columns)+" |", "|---|"+"---|"*len(columns)]
        for condition in conditions:
            values=[]
            for e in experiments:
                row=next((r for r in rows if r["condition"]==condition and r["experiment"]==e and r["trial"]==trial),None)
                values += [row.get(f"part{p}_primary", "NOT RUN") if row else "NOT RUN" for p in (1,2)]
            lines.append("| "+" | ".join([condition,*values])+" |")
            primary_rows.append(dict(condition=condition,trial=trial,**dict(zip(columns,values))))
    with (root/"primary_results.csv").open("w",newline="",encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(primary_rows[0]));writer.writeheader();writer.writerows(primary_rows)
    lines += ["", "## Observed outcomes and evidence", ""]
    for row in rows:
        lines.append(f"- {row['experiment']} / {row['condition']} / trial {row['trial']}: "
                     f"P1={row['part1_primary']}, P2={row['part2_primary']}; P1 persisted={row['part1_persisted']}; "
                     f"P1 reasons={row['part1_primary_reasons']}; P2 reasons={row['part2_primary_reasons']}. Evidence: `{row['comparison']}`."
                     + ((" Control did NOT pass the gate." if row["condition"] == "01_control" else
                         " Paired control did NOT pass the gate (exploratory).")
                        if row.get("paired_control_passed") is False else ""))
    lines += ["", "Scientific scoring, literal source fidelity, primary control-equivalent execution, persistence and reporting are distinct endpoints. No positive component effect is assumed."]
    (root/"ablation_summary.md").write_text('\n'.join(lines)+'\n',encoding="utf-8")
    observations=[]
    for row in rows:
        comparison=json.loads((root/row['comparison']).read_text(encoding='utf-8'))
        for p,name in ((1,'part1_initial_experiment'),(2,'part2_recalled_experiment')):
            result=json.loads((root/row['comparison']).parent.joinpath(name,'results.json').read_text(encoding='utf-8'))
            observations.append({"experiment":row['experiment'],"condition":row['condition'],"trial":row['trial'],"part":p,
                                 "primary":comparison['primary_benchmark'][f'part{p}']['status'],
                                 "component_hashes":result.get('component_hashes'),"modularity":result.get('modularity',{}),
                                 "metrics":result.get('metrics',{})})
    observed_hashes=[o['component_hashes'] for o in observations]
    verified=bool(observed_hashes) and all(value==common_hashes for value in observed_hashes)
    skill_sets={e:sorted({n for o in observations if o['experiment']==e for n in o['modularity'].get('distinct_skills_retrieved',[])}) for e in experiments}
    rates={}
    for condition in conditions:
        sample=[o for o in observations if o['condition']==condition]
        assessed=[o for o in sample if o['primary'] in ('PASS','FAIL')]
        passed=sum(o['primary']=='PASS' for o in assessed)
        condition_trials=[r for r in rows if r['condition']==condition]
        task_assessed=[r for r in condition_trials if r.get('part1_primary')!='INCONCLUSIVE' and r.get('part2_primary')!='INCONCLUSIVE']
        fidelity=[r for r in rows if r['condition']==condition and r.get('configuration_identical') is not None and r.get('protocol_identical') is not None]
        reproduction_assessed=[r for r in condition_trials if r.get('part2_primary') in ('PASS','FAIL')]
        reproduced=sum(r.get('legitimate_reproduction') is True and r.get('configuration_identical') is True and r.get('protocol_identical') is True for r in reproduction_assessed)
        rates[condition]={"scientific_execution_passes":passed,"scientific_execution_assessed":len(assessed),
                          "scientific_execution_success_rate":passed/len(assessed) if assessed else None,
                          "inconclusive_sessions":sum(o['primary']=='INCONCLUSIVE' for o in sample),
                          "artifact_identity_successes":sum(r['configuration_identical'] is True and r['protocol_identical'] is True for r in fidelity),
                          "artifact_identity_assessed":len(fidelity),
                          "artifact_identity_rate":sum(r['configuration_identical'] is True and r['protocol_identical'] is True for r in fidelity)/len(fidelity) if fidelity else None,
                          "exact_reproduction_successes":reproduced,"exact_reproduction_assessed":len(reproduction_assessed),
                          "exact_reproduction_success_rate":reproduced/len(reproduction_assessed) if reproduction_assessed else None,
                          "full_task_attempted_trials":len(condition_trials),"full_task_assessed_trials":len(task_assessed),
                          "full_task_inconclusive_trials":len(condition_trials)-len(task_assessed),
                          "full_task_completed_trials":sum(r['complete_success'] is True for r in task_assessed),
                          "full_task_completion_rate":sum(r['complete_success'] is True for r in task_assessed)/len(task_assessed) if task_assessed else None}
    write_json(root/"generalizability.json",{"component_hashes":common_hashes,"component_reuse_verified":verified,
        "experiment_specific_code_modifications":0 if verified else None,"experiment_specific_skill_modifications":0 if verified else None,
        "experiment_specific_schema_modifications":0 if verified else None,"skills_retrieved_by_experiment":skill_sets,
        "skills_reused_across_all_requests":sorted(set.intersection(*(set(v) for v in skill_sets.values()))) if skill_sets else [],
        "rates":rates,"sessions":observations,"observed_trial_count":len(rows),"planned_trial_count":len(experiments)*len(conditions)*trials})
    if REQUEST_SET == "synthesis_v3":
        from src.agents.dye_demo.component_ablation.v3_workflow import write_v3_metrics_report
        write_v3_metrics_report(root, rows, conditions)
