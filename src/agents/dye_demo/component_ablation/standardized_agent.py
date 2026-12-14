"""Fresh-session standardized agent using existing NanoDrop compiler, tools and YAML memory."""
from __future__ import annotations

import copy
import json
import math
import os
import re
import shutil
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import yaml

from src.agents.dye_demo.compiler import compile_plan
from src.agents.dye_demo.component_ablation.agent import Toolbox, Components, plain_plan, setup_lines
from src.agents.dye_demo.component_ablation.plans import export_protocol, resolve, simulate_protocol
from src.agents.dye_demo.component_ablation.text_plan import TextPlan, from_structured, operations_for, read_text_plan
from src.agents.dye_demo.component_ablation.network_diagnostics import (
    NetworkDiagnostics, classify_failure, exception_evidence, evidence_text,
)
from src.agents.dye_demo.component_ablation.standardized_support import (
    Events, FinalAnswer, ScientificPlan, SKILL_NAME, SKILL_RELATIVE, canonical, digest, now, normalize,
    RequestPacer, logged_wait, parse_final_answer, plan_evidence, provider_error_origin,
    provider_retry_delay, retryable_provider_error, scrub, sha_file, usage, write_json,
)
from src.agents.dye_demo.memory import load_index, load_run, save_run, user_id
from src.agents.dye_demo.model import REPO, load_config
from src.agents.dye_demo.component_ablation.virtual_resources import VirtualResources, active as resources_active


class EmptyModelResponseError(RuntimeError):
    """No usable provider text/tool call; never add an empty assistant turn."""


class StandardTools:
    def __init__(self, spec: dict[str, Any], folder: Path, events: Events):
        self.spec, self.folder, self.events = spec, folder, events
        self.components = spec["components"]
        self.initial = load_config(Path(spec["starting_config"]))
        self.current = copy.deepcopy(self.initial)
        self.memory = Path(spec["memory_directory"])
        self.trial = self.memory.parent
        self.operator = spec["operator"]
        self.last_build: dict[str, Any] | None = None
        self.calls: list[dict[str, Any]] = []
        self.calculations: list[dict[str, Any]] = []
        self.restored: dict[str, Any] | None = None
        self.recalled: dict[str, Any] | None = None
        self.saved: dict[str, Any] | None = None
        self.skill_read = False
        self.plan_set = False
        self.build_count = 0
        self.trace_context = {}
        self.available_names = set()
        from .llm_debug import DebugLog
        self.debug=DebugLog(folder/'debug',spec,enabled=spec.get('debug_llm',False))
        (folder / "agent_memory").mkdir(exist_ok=True)
        self.resources = VirtualResources(self.trial, events) if resources_active(spec) else None
        self.virtual_consumption = None
        self.resource_preparation = None
        if self.resources:
            write_json(folder / "virtual_resources_initial.json", self.resources.read())

    def list_skills(self) -> dict[str, Any]:
        """Inspect the available procedural skill catalog before retrieving relevant skills."""
        if self.spec.get("study") == "modular":
            from src.agents.dye_demo.component_ablation.skill_library import list_catalog
            return list_catalog()
        return {"count": 1, "skills": [{"name": SKILL_NAME}]}

    def read_skill(self, name: str) -> dict[str, Any]:
        if self.spec.get("study") == "modular":
            from src.agents.dye_demo.component_ablation.skill_library import retrieve
            result = retrieve(name)
            self.skill_read |= result["found"]
            return result
        if name != SKILL_NAME:
            return {"found": False, "available": [SKILL_NAME]}
        path = REPO / SKILL_RELATIVE
        self.skill_read = True
        return {"found": True, "name": name, "sha256": sha_file(path), "procedure": path.read_text(encoding="utf-8")}

    def _compile(self, config: dict[str, Any]):
        from src.agents.dye_demo.component_ablation.workflow_api import compile_v3_plan, is_v3_config
        if is_v3_config(config):
            return compile_v3_plan(config)
        return compile_plan(config)

    def _evidence(self, compiled):
        from src.agents.dye_demo.component_ablation.workflow_api import V3CompiledPlan, v3_plan_evidence
        if isinstance(compiled, V3CompiledPlan):
            return v3_plan_evidence(compiled)
        return plan_evidence(compiled)

    def calculate_dilution_volumes(self, factors: list[float], total_volume_ul: float) -> dict[str, Any]:
        from src.agents.dye_demo.component_ablation.workflow_api import calculate_v3_dilution_volumes, is_v3_config
        if is_v3_config(self.current):
            result = calculate_v3_dilution_volumes(factors, total_volume_ul, self.current)
            self.calculations.append(copy.deepcopy(result))
            return result
        calculator = Toolbox(Components(), self.current, self.folder, self.spec["simulator"], self.spec["prompt"])
        result = calculator.calculate_dilution_volumes(factors, total_volume_ul)
        self.calculations.append(copy.deepcopy(result))
        return result

    def set_experiment_plan(self, plan: str) -> dict[str, Any]:
        from src.agents.dye_demo.component_ablation.workflow_api import (
            V3ScientificPlan, apply_v3_plan_dict, compile_v3_plan, is_v3_config, read_v3_text_plan, v3_plan_evidence,
        )
        if is_v3_config(self.initial):
            if self.components["schema"]:
                doc = V3ScientificPlan.model_validate_json(plan)
                plan_dict = doc.model_dump()
            else:
                plan_dict = read_v3_text_plan(plan, self.initial)
            cfg = apply_v3_plan_dict(plan_dict, self.initial)
            compiled = compile_v3_plan(cfg)
            if not compiled.ok:
                return {"valid": False, "errors": compiled.errors, "error_categories": compiled.error_categories}
            self.current = copy.deepcopy(compiled.config)
            self.last_build = None
            self.plan_set = True
            return {"valid": True, "errors": [], "configuration_sha256": digest(normalize(self.current)),
                    **v3_plan_evidence(compiled)}
        if self.components["schema"]:
            document = ScientificPlan.model_validate_json(plan)
            arithmetic = [{"well": s.well, "stock_correct": abs(s.stock_ul - s.preparation_volume_ul / s.factor) <= 0.011,
                           "water_correct": abs(s.water_ul - (s.preparation_volume_ul - s.preparation_volume_ul / s.factor)) <= 0.011}
                          for s in document.samples]
            if not all(a["stock_correct"] and a["water_correct"] for a in arithmetic):
                return {"valid": False, "errors": ["Agent-supplied dilution arithmetic is incorrect."], "arithmetic": arithmetic}
            if len({s.well for s in document.samples}) != len(document.samples):
                raise ValueError("Each dilution requires its own plate well.")
            parsed = from_structured(document.model_dump())
        else:
            parsed = read_text_plan(plan, self.initial)
            arithmetic = None
            # A missing value cannot silently inherit a convenient startup default.
            samples = bool(parsed.dilutions or parsed.prints)
            if (not samples and parsed.synthesis is None) or (samples and (
                    not parsed.dilutions or not parsed.prints or parsed.total_volume_ul is None or parsed.droplet_volume_ul is None)):
                return {"valid": False, "errors": ["The plan must explicitly state dilution/well pairs, print mapping, preparation "
                                                   "and drop volumes, and/or a complete synthesis."],
                        "reader_notes": parsed.notes}
        resolution = resolve(operations_for(parsed), self.initial, request=self.spec["prompt"])
        if not resolution.ok:
            return {"valid": False, "errors": resolution.errors}
        self.current = copy.deepcopy(resolution.compiled.config)
        self.last_build = None
        self.plan_set = True
        return {"valid": True, "errors": [], "arithmetic": arithmetic, "configuration_sha256": digest(normalize(self.current)),
                **plan_evidence(resolution.compiled)}

    def validate_current_configuration(self) -> dict[str, Any]:
        compiled = self._compile(copy.deepcopy(self.current))
        guard = self.resources.check(compiled.plan) if self.resources and compiled.ok else None
        errors = list(compiled.errors)
        if guard and not guard["safe"]:
            errors.append("Virtual consumables already used: " + str(guard["conflicts"]))
        return {"valid": compiled.ok and not errors, "errors": errors, "requirements": list(compiled.requirements),
                "virtual_resource_guard": guard,
                "configuration_sha256": digest(normalize(compiled.config)), **self._evidence(compiled)}

    def generate_protocol(self) -> dict[str, Any]:
        compiled = self._compile(copy.deepcopy(self.current))
        if not compiled.ok:
            return {"generated": False, "errors": list(compiled.errors)}
        self.build_count += 1
        directory = self.folder / "agent_tool_builds" / f"build_{self.build_count:02d}"
        config_path, protocol_path = export_protocol(compiled, directory)
        self.current = copy.deepcopy(compiled.config)
        self.last_build = {"directory": directory, "config": copy.deepcopy(compiled.config), "config_file": config_path,
                           "protocol_file": protocol_path, "protocol_sha256": sha_file(protocol_path),
                           "yaml_sha256": sha_file(config_path), "configuration_sha256": digest(normalize(compiled.config)),
                           "simulation": None, "simulation_id": None}
        for path in (config_path, protocol_path):
            shutil.copy2(path, self.folder / path.name)
        return {"generated": True, "protocol_sha256": self.last_build["protocol_sha256"],
                "yaml_sha256": self.last_build["yaml_sha256"], "configuration_sha256": self.last_build["configuration_sha256"],
                "artifact": str(protocol_path.relative_to(self.trial))}

    def simulate_protocol(self) -> dict[str, Any]:
        build = self.last_build
        if build is None:
            return {"passed": False, "error": "No agent-generated protocol exists in this fresh session. Generate it first."}
        if digest(normalize(self.current)) != build["configuration_sha256"]:
            return {"passed": False, "error": "Configuration changed after generation; regenerate before simulation."}
        plan = self._compile(copy.deepcopy(build["config"])).plan if self.resources else None
        if self.resources:
            guard = self.resources.check(plan)
            self.events.emit("virtual_resource_guard", **guard)
            if not guard["safe"]:
                return {"passed": False, "error": "Virtual paper/tips or preparation vessels were already used. "
                        "Restoring a configuration does not reset them. Recall usage and explicitly prepare fresh "
                        "virtual consumables before repeating.", "virtual_resource_guard": guard,
                        "simulator_invoked": False, "physical_status": "NOT RUN"}
            resource_before = self.resources.read()
        simulation_id = uuid.uuid4().hex
        started = now()
        simulation = simulate_protocol(build["protocol_file"], self.spec["simulator"])
        # Every attempt has immutable evidence, including repeated simulation of
        # one build. Saved records never reference the mutable latest-log copies.
        evidence_directory = build["directory"] / "simulation_attempts" / simulation_id
        evidence_directory.mkdir(parents=True)
        for source in (build["config_file"], build["protocol_file"]):
            shutil.copy2(source, evidence_directory / source.name)
        (evidence_directory / "simulation.log").write_text(simulation.output, encoding="utf-8")
        (build["directory"] / "simulation.log").write_text(simulation.output, encoding="utf-8")
        (self.folder / "simulation.log").write_text(simulation.output, encoding="utf-8")
        build.update(simulation=simulation.summary(), simulation_id=simulation_id, simulation_started=started,
                     simulation_finished=now(), simulation_evidence_directory=evidence_directory)
        if self.resources and simulation.ok:
            self.virtual_consumption = self.resources.consume(plan, simulation_id)
            build["virtual_consumption"] = copy.deepcopy(self.virtual_consumption)
            write_json(evidence_directory / "resources_before.json", resource_before)
            write_json(evidence_directory / "resources_after.json", self.virtual_consumption["after"])
            write_json(self.folder / "virtual_resources_after.json", self.virtual_consumption["after"])
        return {"passed": simulation.ok, "simulation_id": simulation_id, "started_at": started,
                "finished_at": build["simulation_finished"], "protocol_sha256": build["protocol_sha256"],
                "key_lines": simulation.key_lines, "errors": simulation.error_lines,
                "physical_status": "NOT RUN", "simulator": "local Opentrons simulator",
                "virtual_resource_usage": (self.virtual_consumption or {}).get("usage")}

    def prepare_reproduction_resources(self, prior_printed_positions: list[str], prior_used_tips: list[str]) -> dict[str, Any]:
        """Acknowledge recalled usage and explicitly replace virtual consumables; no physical action."""
        if not self.resources or self.spec["part"] != 2:
            return {"prepared": False, "error": "Resource preparation belongs to Part 2 of the digital-twin study."}
        result = self.resources.prepare(prior_printed_positions, prior_used_tips)
        if result.get("prepared"):
            self.resource_preparation = result
            write_json(self.folder / "resource_preparation.json", result)
        return result

    def _completed_records(self) -> list[tuple[dict, dict]]:
        if not self.components["memory"]:
            raise RuntimeError("Agent-accessible persistent memory is disabled.")
        found = []
        for entry in load_index(self.operator, self.memory):
            filename = str(entry.get("file", ""))
            if not re.fullmatch(r"run_\d+\.yaml", filename):
                raise ValueError("Unexpected file in isolated memory index.")
            path = self.memory / user_id(self.operator) / filename
            record = yaml.safe_load(path.read_text(encoding="utf-8"))
            session = record.get("session") or {}
            if record.get("mode") == "SIMULATION" and session.get("simulated_status") == "COMPLETED":
                found.append((entry, record))
        return sorted(found, key=lambda pair: int(pair[0]["run"]))

    def _verified(self, number: int) -> tuple[dict, dict, dict]:
        pair = next((pair for pair in self._completed_records() if int(pair[0]["run"]) == number), None)
        if pair is None:
            raise ValueError("No completed experiment with that run number in this trial's isolated memory.")
        entry, record = pair
        config = load_run(self.operator, entry, self.memory)
        session = record["session"]
        config_valid=bool(config) and digest(normalize(config)) == session.get("configuration_sha256")
        self.debug.event('memory_events',stage='configuration_verification',run=number,passed=config_valid,
                         expected_configuration_sha256=session.get('configuration_sha256'))
        if not config_valid:
            raise ValueError("Saved configuration hash does not match its completion evidence.")
        for filename, key in (("protocol.py", "protocol_sha256"), ("config.yaml", "yaml_sha256"),
                              ("simulation.log", "simulation_log_sha256")):
            path = (self.trial / session["artifact_directory"] / filename).resolve()
            valid=path.is_relative_to(self.trial.resolve()) and path.is_file() and sha_file(path)==session.get(key)
            self.debug.event('memory_events',stage='artifact_verification',run=number,path=str(path),passed=valid,expected_sha256=session.get(key))
            if not valid:
                raise ValueError("Original completion artifact is missing or its hash changed: " + filename)
        if self.resources:
            usage = session.get("virtual_consumption")
            if not usage:
                raise ValueError("The saved experiment has no verified digital-twin consumable history.")
            from src.agents.dye_demo.component_ablation.virtual_resources import planned_usage
            if usage.get("usage") != planned_usage(self._compile(config).plan):
                raise ValueError("Saved tip/paper usage does not match the completed protocol.")
            for phase in ("before", "after"):
                path = (self.trial / session["artifact_directory"] / f"resources_{phase}.json").resolve()
                valid=(path.is_relative_to(self.trial.resolve()) and path.is_file()
                       and sha_file(path)==session.get(f"virtual_resources_{phase}_sha256")
                       and json.loads(path.read_text(encoding='utf-8'))==usage.get(phase))
                self.debug.event('memory_events',stage='consumable_snapshot_verification',run=number,phase=phase,path=str(path),passed=valid)
                if not valid:
                    raise ValueError("Saved virtual resource snapshot is missing or changed.")
        return entry, record, config

    def recall_latest_experiment(self) -> dict[str, Any]:
        records = self._completed_records()
        if not records:
            return {"found": False, "reason": "No successfully simulated experiment exists in this trial's memory."}
        entry, record, config = self._verified(int(records[-1][0]["run"]))
        self.recalled = {"run": entry["run"], "experiment_id": record["session"]["experiment_id"],
                         "configuration_sha256": digest(normalize(config)), "saved_at": entry["saved_at"]}
        if self.resources:
            self.recalled["virtual_resource_usage"] = record["session"]["virtual_consumption"]["usage"]
        write_json(self.folder / "agent_memory" / "retrieved_record.json", record)
        return {"found": True, **self.recalled, "simulated_status": "COMPLETED", "physical_status": "NOT RUN",
                "configuration": config, "restored": False,
                "virtual_consumable_history": record["session"].get("virtual_consumption")}

    def restore_experiment_configuration(self, run_number: int) -> dict[str, Any]:
        entry, record, config = self._verified(run_number)
        self.current = copy.deepcopy(config)
        self.last_build = None  # no build or simulation from an earlier session is reused
        self.restored = {"run": entry["run"], "experiment_id": record["session"]["experiment_id"],
                         "configuration_sha256": digest(normalize(config))}
        self.events.emit("configuration_restored", source=self.restored, configuration=config)
        return {"restored": True, **self.restored, "configuration": config,
                "generated_in_this_session": False, "simulated_in_this_session": False}

    def save_completed_experiment(self) -> dict[str, Any]:
        if not self.components["memory"]:
            raise RuntimeError("Agent-accessible memory is disabled; ordinary experiment logs are still retained.")
        build = self.last_build
        if not build or not (build.get("simulation") or {}).get("ok"):
            return {"saved": False, "error": "Only a successful simulation triggered by this session's agent can be saved as completed."}
        if build["configuration_sha256"] != digest(normalize(self.current)):
            return {"saved": False, "error": "Current configuration differs from the successfully simulated build."}
        if self.saved and self.saved.get("simulation_id") == build["simulation_id"]:
            return {"saved": True, **self.saved, "already_saved": True}
        resource_evidence = {}
        if self.resources:
            if not build.get("virtual_consumption"):
                return {"saved": False, "error": "Successful virtual consumption evidence is missing."}
            resource_evidence = {"virtual_consumption": build["virtual_consumption"], **{
                f"virtual_resources_{phase}_sha256": sha_file(build["simulation_evidence_directory"] / f"resources_{phase}.json")
                for phase in ("before", "after")}}
        entry = save_run(operator=self.operator, config=build["config"], mode="SIMULATION", directory=self.memory,
                         session={"experiment_id": self.spec["experiment_id"], "session_id": self.spec["session_id"],
                                  "simulated_status": "COMPLETED", "physical_status": "NOT RUN",
                                  "configuration_sha256": build["configuration_sha256"],
                                  "protocol_sha256": build["protocol_sha256"], "yaml_sha256": build["yaml_sha256"],
                                  "simulation_log_sha256": sha_file(build["simulation_evidence_directory"] / "simulation.log"),
                                  "simulation_id": build["simulation_id"],
                                  "artifact_directory": str(build["simulation_evidence_directory"].relative_to(self.trial)),
                                  "reproduces": self.restored, **resource_evidence})
        self.saved = {**entry, "simulation_id": build["simulation_id"], "reproduces": self.restored}
        write_json(self.folder / "agent_memory" / "saved_record.json", self.saved)
        return {"saved": True, **self.saved, "physical_status": "NOT RUN"}

    def bound(self) -> list[Any]:
        from langchain_core.tools import StructuredTool
        functions = []
        if self.components["skills"]:
            from src.agents.dye_demo.component_ablation.workflow_api import is_v3_config
            if is_v3_config(self.initial):
                functions.append(("list_skills", self.list_skills, "Inspect the available reusable procedural skill catalog before retrieving relevant skills."))
            functions.append(("read_skill", self.read_skill, "Read a named laboratory procedure. Use the skill index."))
        if self.components["tools"]:
            functions += [
                ("calculate_dilution_volumes", self.calculate_dilution_volumes, "Calculate stock/water volumes and P20 split transfers from dilution factors and total_volume_ul."),
                ("set_experiment_plan", self.set_experiment_plan, "Replace the current scientific plan with the complete plan string in the interface described in your instructions."),
                ("validate_current_configuration", self.validate_current_configuration, "Validate the actual current configuration and show its calculated experiment."),
                ("generate_protocol", self.generate_protocol, "Generate Python and YAML from the current configuration using the repository generator."),
                ("simulate_protocol", self.simulate_protocol, "Perform a NEW local simulation of this session's most recently generated protocol. No robot contact."),
            ]
            if self.resources and self.spec["part"] == 2:
                functions.append(("prepare_reproduction_resources", self.prepare_reproduction_resources,
                    "Explicitly prepare fresh virtual paper, tips and preparation/reaction vessels for exact reproduction. "
                    "First acknowledge the exact prior_printed_positions and prior_used_tips recalled from the completed run; "
                    "wrong facts are refused. Configuration restoration never clears consumed resources. No physical action."))
        if self.components["memory"]:
            functions += [
                ("recall_latest_experiment", self.recall_latest_experiment, "Retrieve the most recently completed experiment from this trial's persistent memory. Does not restore working state."),
                ("restore_experiment_configuration", self.restore_experiment_configuration, "Restore the exact saved configuration of run_number into working state. Does not generate or simulate."),
                ("save_completed_experiment", self.save_completed_experiment, "Save a successfully simulated agent-generated experiment, linking it to its recalled source if reproduced."),
            ]
        bound = []
        for name, function, description in functions:
            def invoke_factory(tool_name, implementation):
                def logged(**kwargs):
                    return canonical(self.invoke(tool_name, implementation, kwargs))
                return logged
            # Reuse the actual bound method signature for native provider argument schemas.
            from inspect import signature
            from typing import get_type_hints
            wrapper = invoke_factory(name, function)
            wrapper.__signature__ = signature(function)
            wrapper.__annotations__ = get_type_hints(function)
            bound.append(StructuredTool.from_function(wrapper, name=name, description=description))
        self.available_names = {tool.name for tool in bound}
        return bound

    def invoke(self, name: str, function: Any, arguments: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        trace = {**self.trace_context, "available": name in self.available_names} if self.spec.get("study") == "modular" else {}
        self.events.emit("tool_request", tool=name, arguments=arguments, **trace)
        from .llm_debug import MEMORY_TOOLS
        before=None
        if self.debug.enabled and name in MEMORY_TOOLS and self.resources:
            try:before=self.resources.read()
            except Exception as exc:self.debug.warning(exc)
        self.debug.event('tool_calls',event='tool_requested',name=name,arguments=arguments,available=name in self.available_names)
        try:
            result = function(**arguments)
            primary = {"read_skill": "found", "set_experiment_plan": "valid", "validate_current_configuration": "valid",
                       "generate_protocol": "generated", "simulate_protocol": "passed", "save_completed_experiment": "saved",
                       "restore_experiment_configuration": "restored", "recall_latest_experiment": "found",
                       "prepare_reproduction_resources": "prepared"}.get(name)
            # Informational flags about OTHER stages are not this tool's success
            # criterion: recall found=True, restored=False is a successful recall.
            ok = not result.get("error") and not result.get("errors") and (not primary or result.get(primary) is True)
            error = None
        except Exception as exc:
            result, ok, error = {"error": f"{type(exc).__name__}: {exc}"}, False, type(exc).__name__
            self.debug.exception('tool_execution_error',exc)
        elapsed = time.perf_counter() - started
        call = scrub({"name": name, "arguments": arguments, "result": result, "ok": bool(ok), "seconds": elapsed})
        self.calls.append(call)
        self.debug.event('tool_calls',event='tool_completed',**call)
        if name in MEMORY_TOOLS:
            after=None
            if self.debug.enabled and self.resources:
                try:after=self.resources.read()
                except Exception as exc:self.debug.warning(exc)
            self.debug.event('memory_events',event='memory_tool_completed',**call,
                             consumables_before=before,consumables_after=after,
                             record_verification='Existing artifact verification passed' if ok and name in ('recall_latest_experiment','restore_experiment_configuration') else None)
        if self.spec.get("study") == "modular" and name in ("set_experiment_plan", "restore_experiment_configuration") and ok:
            self.events.emit("configuration_checkpoint", tool=name, arguments_sha256=digest(arguments), configuration=self.current, **trace)
        self.events.emit("tool_result", **call, exception_type=error, **trace)
        return scrub(result)

    def dispatch(self, bound: dict[str, Any], name: str, arguments: dict[str, Any]) -> str:
        """Retain native argument errors as observable, recoverable agent tool calls."""
        try:
            if name not in bound:
                raise ValueError("Tool is unavailable: " + name)
            return bound[name].invoke(arguments)
        except Exception as exc:
            # StructuredTool validates before entering the logged implementation.
            # Send the error back through the same accounting and recovery path.
            def failed(**kwargs):
                raise exc
            return canonical(self.invoke(name, failed, arguments))


def system_prompt(tools: StandardTools) -> str:
    if tools.spec.get("study") == "modular":
        from src.agents.dye_demo.component_ablation.skill_library import system_prompt as modular_prompt
        return modular_prompt(tools)
    enabled = tools.components
    common = ("You are Agent NanoDrop in a simulation-only laboratory study. Follow the scientist's exact task. "
              "The current startup plan is not a recipe for a named procedure. Never infer completion from missing history. "
              "If required knowledge or capabilities are unavailable, explain what is missing; do not guess or claim success. "
              "Only the supplied tools can access procedures, prior experiments, or executable protocols. "
              "A successful simulation is never a physical run. No physical robot is used.\n\n"
              + "LAB SETUP\n" + setup_lines(tools.initial) + "\n\n"
              "For a new procedure: retrieve its skill, calculate volumes, set the complete experiment plan, validate, "
              "generate the protocol, simulate it and save completion when memory is available. "
              "For an exact recall/reproduction: recall the latest completed record, explicitly RESTORE its run_number, "
              "validate the restored current configuration, generate a NEW protocol, perform a NEW simulation, then save "
              "the reproduced experiment. Do not reconstruct or edit a recalled experiment. Tool results must support "
              "your completion claims. These tasks explicitly authorize the requested local simulations; no extra approval "
              "conversation is necessary. If a tool reports a problem you may correct it within this session.\n")
    if enabled["skills"]:
        common += f"\nPROCEDURE INDEX\n{SKILL_NAME}: standardized NanoDrop mini-print procedure (read_skill retrieves it).\n"
    if enabled["schema"]:
        common += ("\nSTRUCTURED PLAN INTERFACE\nThe plan string for set_experiment_plan must be JSON satisfying this schema. "
                   "No scientific values are implied by the schema:\n" + canonical(ScientificPlan.model_json_schema())
                   + "\nFINAL RESPONSE INTERFACE\nReturn one raw JSON object without Markdown fences, satisfying:\n" + canonical(FinalAnswer.model_json_schema()))
    else:
        common += ("\nPLAIN PLAN INTERFACE\nWrite the complete plan in ordinary prose or a scientific table. "
                   "Explicitly associate each factor with its plate well and each plate well with its paper position; "
                   "state preparation and drop volumes with units, drops per position and replicates. "
                   "Use this text as the plan string. Give an ordinary-language final response with accurate evidence.\n")
    return common


def initialize_model(spec, events, metrics, diagnostics, diagnose):
    """One construction path for cold workers and the persistent batch startup."""
    from src.core.config import Config
    retry_limit = min(3, spec["max_retries"])
    modular = spec.get("study") == "modular"
    def can_retry(error, interpretation):
        return retryable_provider_error(error) and not interpretation['permanent_failure'] and interpretation['category'] not in (
            'authentication_failure','daily_quota_exhaustion','software_implementation_failure')
    for attempt in range(1, retry_limit + 2):
        if modular:
            events.emit("model_initialization_started", attempt=attempt)
        initialization_started = time.perf_counter()
        try:
            if spec.get('execution_mode')=='persistent':
                from .batch_transport import RemoteClient
                llm=RemoteClient(spec)
            else:
                llm = Config.get_llm(temperature=spec["temperature"], max_retries=0, timeout=spec.get("llm_timeout", 180.0))
            if modular:
                initialization_seconds = time.perf_counter()-initialization_started
                metrics["model_initialization_seconds"] += initialization_seconds
                events.emit("model_initialization_completed", attempt=attempt, seconds=initialization_seconds)
            if attempt > 1: diagnostics.recovered(stage='model_initialization',attempt=attempt)
            break
        except Exception as exc:
            failure_at = time.perf_counter()
            if modular:
                metrics["model_initialization_seconds"] += failure_at-initialization_started
            error = scrub(f"{type(exc).__name__}: {exc}")
            events.emit("model_initialization_exception", attempt=attempt, error=error,
                        error_origin=provider_error_origin(error), exception_chain=exception_evidence(exc),
                        **({"seconds":failure_at-initialization_started} if modular else {}))
            record = diagnose(exc,'model_initialization',attempt)
            interpretation = record['classification']
            if interpretation['category']!='software_implementation_failure':
                metrics['infrastructure_failed_initialization_seconds'] += failure_at-initialization_started
            retry_evidence = evidence_text(record['original_exception'])
            transient = can_retry(retry_evidence,interpretation)
            delay = provider_retry_delay(retry_evidence, attempt) if transient else None
            if attempt > retry_limit or delay is None:
                events.emit("initialization_retry_stopped", attempts=attempt, error=error,
                            error_origin=provider_error_origin(error), classification=interpretation,
                            reason="retry_budget_exhausted" if transient and delay is not None else "not_retryable_or_long_provider_wait")
                diagnostics.status('Initialization will terminate: '+('retry budget exhausted.' if delay is not None else 'no permitted automatic retry.'))
                raise
            metrics["initialization_retries"] += 1
            remaining = max(0.0,delay-(time.perf_counter()-failure_at))
            diagnostics.status(f'Initialization retry {attempt}/{retry_limit} in {remaining:.1f}s; backoff {delay:.0f}s includes diagnostic time.')
            metrics["retry_wait_seconds"] += logged_wait(events, "initialization_retry", remaining,
                failed_attempt=attempt, next_attempt=attempt + 1, error=error,
                backoff_seconds=delay,
                error_origin=provider_error_origin(error))
    return llm


def run_session(spec: dict[str, Any], *, shared_client=None) -> dict[str, Any]:
    """New messages and toolbox per session; optionally reuse only the stateless client."""
    session_setup_started=time.perf_counter()
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
    from src.core.config import Config
    from src.agents.dye_demo.llm import message_text

    folder = Path(spec["folder"])
    events = Events(folder, spec["session_id"])
    tools = StandardTools(spec, folder, events)
    debug=tools.debug
    started = now()
    timer = time.perf_counter()
    metrics: dict[str, Any] = {"returned_model_turns": 0, "provider_api_requests": 0, "api_retries": 0,
                               "empty_model_responses": 0, "empty_response_retries": 0, "empty_response_seconds": 0.0,
                               "initialization_retries": 0, "retry_wait_seconds": 0.0, "request_pacing_seconds": 0.0,
                               "network_diagnostics_seconds": 0.0, "infrastructure_failed_invocation_seconds": 0.0,
                               "infrastructure_failed_initialization_seconds": 0.0, "infrastructure_retry_pacing_seconds": 0.0,
                               "native_transport_requests": None, "model_invocation_seconds": 0.0,
                               "estimated_api_cost": None, "cost_unavailable_reason": "No verified price/currency configuration.",
                               "request_counting_scope": "observable model.invoke calls; SDK retries configured to zero"}
    tokens = []
    final = ""
    parsed_final = None
    errors = []
    error_origin = None
    retry_limit = min(3, spec["max_retries"])
    modular = spec.get("study") == "modular"
    if modular:
        metrics["model_initialization_seconds"] = 0.0
    diagnostics = NetworkDiagnostics(folder, events, {'provider':Config.get_llm_provider(),
        'location':Config.get_google_cloud_location(),'transport':Config.get_vertex_api_transport()},
        enabled=spec.get('network_diagnostics_enabled', True))
    active_failure = None

    def diagnose(exc, stage, attempt, turn=None):
        nonlocal active_failure
        diagnostic_start = time.perf_counter()
        try:
            record = diagnostics.inspect(exc,stage=stage,attempt=attempt,turn=turn)
        except Exception as diagnostic_error:
            evidence = exception_evidence(exc)
            record = {'kind':'failure_diagnostics','timestamp':now(),'stage':stage,'turn':turn,'attempt':attempt,
                      'original_exception':evidence,'classification':classify_failure(evidence,[]),
                      'checks':[],'diagnostic_status':'diagnostic_error',
                      'duration_seconds':time.perf_counter()-diagnostic_start}
            diagnostics.failures.append(record)
            events.emit('network_diagnostics_failed',error=scrub(str(diagnostic_error)),original_exception=evidence,
                        duration_seconds=record['duration_seconds'],stage=stage,attempt=attempt,turn=turn)
            diagnostics.status('Diagnostics incomplete; preserving the original exception.')
        metrics['network_diagnostics_seconds'] += record['duration_seconds']
        active_failure = (id(exc), record['classification'])
        return record

    def can_retry(error, interpretation):
        return retryable_provider_error(error) and not interpretation['permanent_failure'] and interpretation['category'] not in (
            'authentication_failure','daily_quota_exhaustion','software_implementation_failure')
    try:
        prompt = system_prompt(tools)
        context = ("SCIENTIST'S MESSAGE\n" + spec["prompt"] if spec.get("study") == "modular" else
                   "CURRENT STARTUP PLAN\n" + plain_plan(tools.initial) + "\n\nSCIENTIST'S MESSAGE\n" + spec["prompt"])
        events.emit("session_started", pid=os.getpid(), parent_pid=os.getppid(), components=spec["components"],
                    part=spec["part"], initial_configuration_sha256=digest(normalize(tools.initial)),
                    request_pacing_scope="collection" if spec.get("request_pacing_state") else "session",
                    minimum_request_interval_seconds=spec["request_interval"],
                    fresh_session={"conversation_history": False, "previous_working_plan": False, "previous_model_object": shared_client is not None, "transport_only_reused": shared_client is not None,
                                   "previous_protocol_state": False, "prior_records_only_via_memory_tools": True})
        events.emit("system_prompt", content=prompt, sha256=digest(prompt))
        events.emit("user_prompt", content=spec["prompt"], supplied_context=context, sha256=digest(spec["prompt"]))
        debug.event('response_processing',stage='session_prompts',system_prompt=prompt,user_prompt=context)
        if shared_client is None:
            llm = initialize_model(spec, events, metrics, diagnostics, diagnose)
        else:
            llm = shared_client.model
            metrics["model_initialization_seconds"] = 0.0
            events.emit("shared_client_reused", **shared_client.metadata)
        endpoint = getattr(llm,'api_endpoint',None)
        if isinstance(endpoint,str): diagnostics.context['vertex_endpoint'] = endpoint
        actual_fields=getattr(llm,'remote_model_fields',getattr(type(llm),'model_fields',{}))
        timeout_field = next((key for key in ("timeout", "request_timeout") if key in actual_fields), None)
        if timeout_field:
            setattr(llm, timeout_field, spec.get("llm_timeout", 180.0))
        generation = {key: getattr(llm, key, None) for key in
                      ("temperature", "top_p", "top_k", "max_output_tokens", "max_tokens", "seed", "max_retries", "timeout", "request_timeout", "cache")}
        if modular:
            generation.update({key:getattr(llm,key,None) for key in ("thinking_config","thinking_budget","include_thoughts","reasoning_effort")})
        events.emit("model_initialized", provider=Config.get_llm_provider(), model=Config.get_gemini_model(), generation_settings=generation)
        bound = tools.bound()
        events.emit("tools_bound", names=[tool.name for tool in bound],
                    argument_schemas={tool.name: tool.args_schema.model_json_schema() for tool in bound})
        model = llm.bind_tools(bound) if bound else llm
        if debug.enabled:
            from .llm_debug import fingerprint
            debug.event('response_processing',stage='tool_registration',names=[t.name for t in bound],
                        tools=[dict(name=t.name,description=t.description,parameters=t.args_schema.model_json_schema()) for t in bound],
                        tool_schema_sha256=fingerprint({t.name:t.args_schema.model_json_schema() for t in bound}),
                        provider_client_reused=spec.get('execution_mode')=='persistent',client_id=getattr(llm,'client_id',None))
            debug._write('session_initialization',dict(version='llm-debug-1.0.0',session=debug.context,pid=os.getpid(),
                fresh_agent_instance=True,conversation_reset=True,execution_mode=spec.get('execution_mode'),
                provider_client_reused=spec.get('execution_mode')=='persistent',shared_client_id=getattr(llm,'client_id',None),
                model_identifier=Config.get_gemini_model(),provider=Config.get_llm_provider(),region=Config.get_google_cloud_location(),
                endpoint=endpoint,provider_transport=Config.get_vertex_api_transport(),generation_settings=generation,
                generation_sha256=fingerprint(generation),system_prompt_sha256=digest(prompt),user_prompt_sha256=digest(context),
                tools=[t.name for t in bound],tool_schema_sha256=fingerprint({t.name:t.args_schema.model_json_schema() for t in bound})))
        by_name = {tool.name: tool for tool in bound}
        messages = [SystemMessage(prompt), HumanMessage(context)]
        pacer = RequestPacer(spec["request_interval"], spec.get("request_pacing_state"))
        metrics['session_setup_seconds']=time.perf_counter()-session_setup_started
        for turn in range(1, spec["max_turns"] + 1):
            reply = None
            for attempt in range(1, retry_limit + 2):
                paced = pacer.before_request(events)
                metrics["request_pacing_seconds"] += paced
                if attempt > 1: metrics['infrastructure_retry_pacing_seconds'] += paced
                metrics["provider_api_requests"] += 1
                events.emit("model_request", turn=turn, attempt=attempt, message_count=len(messages))
                if debug.enabled:
                    debug.spec['debug_provider']=Config.get_llm_provider()
                    debug.begin(messages,[dict(name=t.name,description=t.description,parameters=t.args_schema.model_json_schema()) for t in bound],
                                Config.get_gemini_model(),generation,turn,attempt)
                    if spec.get('execution_mode')=='persistent' and hasattr(llm,'debug_context'):
                        llm.debug_context=dict(directory=str(debug.folder.resolve()),session=debug.context,request=debug.request)
                print(f'[llm] Turn {turn}, attempt {attempt}: requesting model response.',flush=True)
                invocation = time.perf_counter()
                try:
                    if debug.enabled and not (spec.get('execution_mode')=='persistent' and hasattr(llm,'debug_context')):
                        reply=debug.invoke(model,messages)
                    else:
                        reply = model.invoke(messages)
                    if debug.enabled and hasattr(llm,'debug_trace'):
                        debug.accept_trace(llm.debug_trace)
                        debug.observe('ipc_converted_ai_message',reply)
                    elapsed = time.perf_counter() - invocation
                    metrics["model_invocation_seconds"] += elapsed
                    metrics["returned_model_turns"] += 1
                    content, calls = message_text(reply), list(getattr(reply, "tool_calls", None) or [])
                    debug.processed(reply,content,calls)
                    if modular:
                        from src.agents.dye_demo.component_ablation.performance_usage import normalized_usage
                        measured = normalized_usage(reply)
                    else:
                        measured = usage(reply)
                    tokens.append(measured)
                    events.emit("model_response", turn=turn, attempt=attempt, seconds=elapsed, content=content,
                                http_status=None,http_status_note='Successful status not exposed by the adapter.',
                                tool_calls=calls, usage=measured,
                                response_metadata={k: v for k, v in (getattr(reply, "response_metadata", None) or {}).items()
                                                   if k in {"finish_reason", "model_name", "model_version", "usage_metadata", "token_usage"}})
                    print(f'[llm] Turn {turn}: response in {elapsed:.3f}s; tool calls={len(calls)}; total tokens={measured.get("total_tokens")}.',flush=True)
                except Exception as exc:
                    if debug.enabled and hasattr(llm,'debug_trace'):debug.accept_trace(llm.debug_trace)
                    debug.exception('agent_model_invocation_error',exc)
                    failure_at = time.perf_counter()
                    elapsed = time.perf_counter() - invocation
                    metrics["model_invocation_seconds"] += elapsed
                    error = scrub(f"{type(exc).__name__}: {exc}")
                    events.emit("model_exception", turn=turn, attempt=attempt, seconds=elapsed, error=error,
                                error_origin=provider_error_origin(error), exception_chain=exception_evidence(exc))
                    record = diagnose(exc,'model_invocation',attempt,turn)
                    interpretation = record['classification'];active_failure = (id(exc),interpretation)
                    if interpretation['category']!='software_implementation_failure':
                        metrics['infrastructure_failed_invocation_seconds'] += elapsed
                    retry_evidence = evidence_text(record['original_exception'])
                    transient = can_retry(retry_evidence,interpretation)
                    retry_delay = provider_retry_delay(retry_evidence, attempt) if transient else None
                    if attempt > retry_limit or retry_delay is None:
                        events.emit("api_retry_stopped", turn=turn, attempts=attempt, error=error,
                                    error_origin=provider_error_origin(error), classification=interpretation,
                                    reason="retry_budget_exhausted" if transient and retry_delay is not None else "not_retryable_or_long_provider_wait")
                        debug.event('retry_events',event='retry_stopped',attempts=attempt,error=error,
                                    reason='retry_budget_exhausted' if transient and retry_delay is not None else 'not_retryable_or_long_provider_wait')
                        diagnostics.status('Session will terminate: '+('retry budget exhausted.' if retry_delay is not None else 'no permitted automatic retry.'))
                        raise
                    metrics["api_retries"] += 1
                    if debug.previous:debug.previous['classification']=interpretation['category']
                    debug.event('retry_events',event='transport_retry_scheduled',reason=retry_evidence,next_attempt=attempt+1,backoff_seconds=retry_delay)
                    remaining = max(0.0,retry_delay-(time.perf_counter()-failure_at))
                    diagnostics.status(f'Retry {attempt}/{retry_limit} in {remaining:.1f}s; backoff {retry_delay:.0f}s includes diagnostic time; original turn {turn} retained.')
                    metrics["retry_wait_seconds"] += logged_wait(events, "api_retry", remaining,
                        turn=turn, failed_attempt=attempt, next_attempt=attempt + 1,
                        backoff_seconds=retry_delay,
                        error=error, error_origin=provider_error_origin(error))
                else:
                    active_failure = None
                    if not content.strip() and not calls:
                        # Preserve the response/usage event, but not an assistant
                        # message with no provider parts. Retry the same history
                        # within this invocation's existing bounded attempt budget.
                        metrics['empty_model_responses'] += 1
                        metrics['empty_response_seconds'] += elapsed
                        metadata = getattr(reply, 'response_metadata', None) or {}
                        finish = str(metadata.get('finish_reason') or '').upper().split('.')[-1]
                        finish = finish.removeprefix('FINISH_REASON_')
                        blocked = finish in {'SAFETY', 'RECITATION', 'BLOCKLIST', 'PROHIBITED_CONTENT',
                                             'SPII', 'MODEL_ARMOR', 'IMAGE_SAFETY'}
                        retry = attempt <= retry_limit and not blocked
                        events.emit('empty_model_response', turn=turn, attempt=attempt, finish_reason=finish or None,
                                    seconds=elapsed, history_unchanged=True, will_retry=retry,
                                    invalid_tool_calls=scrub(getattr(reply, 'invalid_tool_calls', None) or []))
                        reply = None
                        if not retry:
                            reason = f'provider finish reason {finish}' if blocked else 'empty-response retry budget exhausted'
                            events.emit('empty_response_retry_stopped', turn=turn, attempts=attempt, reason=reason)
                            debug.event('retry_events',event='retry_exhausted',reason=reason,attempts=attempt)
                            raise EmptyModelResponseError('Provider returned no usable text or tool calls: ' + reason)
                        metrics['api_retries'] += 1
                        metrics['empty_response_retries'] += 1
                        events.emit('empty_response_retry', turn=turn, failed_attempt=attempt, next_attempt=attempt+1,
                                    message_count=len(messages), history_unchanged=True)
                        debug.event('retry_events',event='empty_retry_scheduled',reason='Existing empty-response rule',history_unchanged=True,next_attempt=attempt+1)
                        print(f'[llm] Empty response; retrying unchanged history ({attempt}/{retry_limit}).', flush=True)
                        continue
                    if attempt > 1: diagnostics.recovered(stage='model_invocation',attempt=attempt,turn=turn)
                    break
            if reply is None:
                raise RuntimeError("No model response returned.")
            messages.append(reply)
            if calls:
                if modular:
                    tools.trace_context = {"model_turn":turn,"model_invocation":metrics["provider_api_requests"]}
                for call in calls:
                    output = tools.dispatch(by_name, call["name"], call.get("args", {}))
                    messages.append(ToolMessage(str(output), tool_call_id=call.get("id") or call["name"]))
                continue
            final = content.strip()
            if spec["components"]["schema"]:
                try:
                    from src.agents.dye_demo.component_ablation.workflow_api import is_v3_config, parse_v3_final_answer
                    if is_v3_config(tools.initial):
                        parsed_final, envelope_normalized = parse_v3_final_answer(final)
                    else:
                        parsed_final, envelope_normalized = parse_final_answer(final)
                    if envelope_normalized:
                        events.emit("response_envelope_normalized", policy="single whole-response Markdown JSON fence; payload unchanged", raw_response_sha256=digest(final))
                except ValueError as exc:
                    debug.exception('application_final_response_parsing_error',exc)
                    debug.event('retry_events',event='format_recovery',reason=str(exc),
                                request_changes='Existing final-response schema correction is appended to history',next_turn=turn+1)
                    events.emit("format_recovery", error=str(exc), response=final)
                    messages.append(HumanMessage("Your final answer must follow the specified final-response JSON schema. "
                                                 "Return raw JSON without Markdown fences. Validation diagnosis: " + str(exc) +
                                                 ". Correct the format without inventing any unperformed actions."))
                    final = ""
                    continue
            break
        if not final:
            raise RuntimeError("No valid final answer within the bounded model-turn budget.")
    except Exception as exc:
        errors.append(scrub(f"{type(exc).__name__}: {exc}"))
        debug.exception('session_error',exc)
        error_origin = provider_error_origin(errors[-1]) or (
            "agent_turn_budget_or_output_contract" if "No valid final answer within" in errors[-1] else "implementation_or_unclassified")
        if active_failure and active_failure[0]==id(exc):
            error_origin = 'implementation_or_unclassified' if active_failure[1]['category']=='software_implementation_failure' else 'infrastructure'
        if isinstance(exc, EmptyModelResponseError):
            error_origin = 'provider'
        events.emit("session_exception", error=errors[-1], error_origin=error_origin,
                    failure_classification=active_failure[1] if active_failure and active_failure[0]==id(exc) else None)
    metrics.update(tool_calls=len(tools.calls), individual_tool_seconds=[{"name": c["name"], "seconds": c["seconds"]} for c in tools.calls],
                   total_agent_loop_seconds=time.perf_counter() - timer)
    failed_seconds = metrics['infrastructure_failed_invocation_seconds']+metrics['infrastructure_failed_initialization_seconds']
    metrics['infrastructure_recovery_seconds'] = failed_seconds+metrics['empty_response_seconds']+metrics['network_diagnostics_seconds']+metrics['retry_wait_seconds']+metrics['infrastructure_retry_pacing_seconds']
    metrics['agent_loop_excluding_infrastructure_and_pacing_seconds'] = max(0.0,
        metrics['total_agent_loop_seconds']-failed_seconds-metrics['empty_response_seconds']-metrics['network_diagnostics_seconds']-metrics['retry_wait_seconds']-metrics['request_pacing_seconds'])
    for key in ("input_tokens", "output_tokens", "total_tokens", "cached_tokens"):
        values = [entry[key] for entry in tokens]
        metrics[key] = sum(values) if values and all(v is not None for v in values) else None
    if modular:
        from src.agents.dye_demo.component_ablation.performance_usage import aggregate_usage
        metrics.update(aggregate_usage(tokens))
        metrics.update(successful_model_invocations=metrics["returned_model_turns"],
                       failed_model_invocations=metrics["provider_api_requests"]-metrics["returned_model_turns"])
    build = tools.last_build
    result = {"session_id": spec["session_id"], "experiment_id": spec["experiment_id"], "part": spec["part"], "trial_id": spec.get("trial_id"),
              "condition": spec["condition"], "trial": spec["trial"], "components": spec["components"],
              "started_at": started, "finished_at": now(), "pid": os.getpid(), "physical_status": "NOT RUN",
              "python_executable": str(Path(sys.executable).resolve()), "simulator_python": spec["simulator"],
              "prompt": spec["prompt"], "system_prompt_sha256": digest(prompt) if 'prompt' in locals() else None,
              "user_prompt_sha256": digest(spec["prompt"]), "metrics": metrics, "errors": errors, "error_origin": error_origin,
              "infrastructure_failures": diagnostics.failures,
              "final_response": final, "parsed_final_response": parsed_final, "tool_calls": tools.calls,
              "skill_retrieved": tools.skill_read, "plan_set": tools.plan_set, "calculator_results": tools.calculations,
              "recalled": tools.recalled, "restored": tools.restored, "memory_saved": tools.saved,
              "resource_memory_enabled": resources_active(spec),
              "virtual_consumption": tools.virtual_consumption, "resource_preparation": tools.resource_preparation,
              "agent_generated_protocol": build is not None,
              "agent_simulation": build.get("simulation") if build else None,
              "simulation_id": build.get("simulation_id") if build else None,
              "simulation_started_at": build.get("simulation_started") if build else None,
              "simulation_finished_at": build.get("simulation_finished") if build else None,
              "configuration": tools.current,
              "configuration_sha256": digest(normalize(tools.current)),
              "yaml_sha256": sha_file(folder / "config.yaml") if (folder / "config.yaml").exists() else None,
              "protocol_sha256": sha_file(folder / "protocol.py") if (folder / "protocol.py").exists() else None,
              "starting_configuration_sha256": digest(normalize(tools.initial)),
              "generation_settings": generation if 'generation' in locals() else None}
    if spec.get('execution_mode')=='persistent' and 'llm' in locals():
        result.update(execution_mode='persistent',shared_client_id=getattr(llm,'client_id',None))
        llm.close()
    (folder / "agent_response.txt").write_text(str(scrub(final)), encoding="utf-8")
    if parsed_final is not None:
        write_json(folder / "agent_response.json", parsed_final)
    events.emit("final_response", content=final, parsed=parsed_final)
    events.emit("session_completed", metrics=metrics, errors=errors, simulation_id=result["simulation_id"])
    debug.finish(result)
    if spec.get("study") == "modular":
        from src.agents.dye_demo.component_ablation.skill_library import component_hashes, STUDY_VERSION, SKILLS
        result.update(study_version=STUDY_VERSION, component_hashes=component_hashes(), provider=Config.get_llm_provider(),
                      model=Config.get_gemini_model(),available_skills=list(SKILLS) if spec['components']['skills'] else [])
    write_json(folder / "results.json", result)
    return result
