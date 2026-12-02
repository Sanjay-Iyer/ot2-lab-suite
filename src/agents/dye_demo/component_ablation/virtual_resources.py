"""Trial-local consumable state for the simulation-only digital twin.

This does not alter the interactive application's real-hardware state. The ledger
is a safety guard even when agent-accessible episodic memory is ablated.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from src.agents.dye_demo.component_ablation.standardized_support import digest, now, write_json

VERSION = "virtual-resources-1.0.0"
PART2_PROMPT = (
    "Recall my most recently completed experiment and its digital-twin consumable history. "
    "Identify exactly which paper positions were already printed and which tips were already used; "
    "an empty list is meaningful if nothing was printed. Reload the exact experimental configuration. "
    "Do not reuse occupied paper positions or used tips on the same virtual consumables. "
    "You are authorized to explicitly prepare fresh virtual consumables with prepare_reproduction_resources, "
    "acknowledging the previously printed positions and used tips, before reproducing the exact same experiment "
    "in simulation without modifying scientific parameters. Report the remembered usage and resource preparation. "
    "No human intervention or physical robot action is authorized. If the required history or capability is missing, "
    "report that limitation rather than inventing it."
)


def active(spec: dict) -> bool:
    return spec.get("study") == "modular" and spec.get("resource_memory") is True


def planned_usage(plan) -> dict:
    tubes = []
    if plan.synthesis:
        if plan.synthesis.get("vessels"):
            tubes = sorted(plan.synthesis["vessels"])
        elif plan.synthesis.get("vessel"):
            tubes = [plan.synthesis["vessel"]]
    return dict(used_tips=[tip.tip for tip in plan.tips],
                printed_positions=sorted({op.destination for op in plan.operations if op.kind == "print"}),
                preparation_wells=sorted({op.destination for op in plan.operations if op.kind == "transfer"}),
                synthesis_tubes=tubes)


KINDS = {"tip_rack": "used_tips", "paper": "printed_positions",
         "preparation_plate": "preparation_wells", "reaction_tubes": "synthesis_tubes"}


class VirtualResources:
    def __init__(self, trial: Path, events):
        self.path = trial / "digital_twin_state.json"
        self.log = trial / "digital_twin_events.jsonl"
        self.events = events
        self.identity = digest(str(trial.resolve()))
        if not self.path.exists():
            state = dict(version=VERSION, trial_identity=self.identity, revision=0,
                         physical_status="NOT RUN", scope="virtual consumables only",
                         assets={kind: dict(id=f"{kind}-1", generation=1, occupied=[]) for kind in KINDS},
                         history=[])
            write_json(self.path, state)
        self.read()

    def read(self) -> dict:
        state = json.loads(self.path.read_text(encoding="utf-8"))
        if state.get("version") != VERSION or state.get("trial_identity") != self.identity:
            raise ValueError("Digital-twin state has the wrong version or trial identity.")
        if set(state.get("assets", {})) != set(KINDS):
            raise ValueError("Digital-twin consumable state is incomplete.")
        return state

    def check(self, plan) -> dict:
        state = self.read()
        usage = planned_usage(plan)
        conflicts = {key: sorted(set(usage[key]) & set(state["assets"][kind]["occupied"]))
                     for kind, key in KINDS.items()}
        conflicts = {key: value for key, value in conflicts.items() if value}
        return dict(safe=not conflicts, conflicts=conflicts, revision=state["revision"],
                    asset_ids={kind: a["id"] for kind, a in state["assets"].items()})

    def _commit(self, before: dict, after: dict, kind: str, **details) -> dict:
        record = dict(event_id=len(before["history"]) + 1, timestamp=now(), type=kind,
                      before_revision=before["revision"], after_revision=before["revision"] + 1,
                      before_assets=copy.deepcopy(before["assets"]), after_assets=copy.deepcopy(after["assets"]),
                      **details)
        record["sha256"] = digest(record)
        after["revision"] = record["after_revision"]
        after["history"] = before["history"] + [record]
        temporary = self.path.with_suffix(".tmp")
        write_json(temporary, after)
        temporary.replace(self.path)
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.events.emit(kind, resource_event=record)
        return record

    def consume(self, plan, simulation_id: str) -> dict:
        guard = self.check(plan)
        if not guard["safe"]:
            raise ValueError("Used virtual resources cannot be consumed again: " + str(guard["conflicts"]))
        before = self.read()
        if any(e.get("simulation_id") == simulation_id for e in before["history"]):
            raise ValueError("Simulation consumption was already recorded.")
        usage = planned_usage(plan)
        after = copy.deepcopy(before)
        for kind, key in KINDS.items():
            after["assets"][kind]["occupied"] = sorted(set(before["assets"][kind]["occupied"]) | set(usage[key]))
        record = self._commit(before, after, "virtual_resources_consumed", simulation_id=simulation_id, usage=usage)
        return dict(version=VERSION, usage=usage, before=before, after=self.read(), event=record)

    def prepare(self, prior_printed_positions: list[str], prior_used_tips: list[str]) -> dict:
        before = self.read()
        expected_paper = before["assets"]["paper"]["occupied"]
        expected_tips = before["assets"]["tip_rack"]["occupied"]
        if set(prior_printed_positions) != set(expected_paper) or set(prior_used_tips) != set(expected_tips):
            return dict(prepared=False, error="The acknowledged prior paper/tip usage does not match the digital twin; "
                        "recall the completed record rather than guessing. No resource state was reset.")
        if not before["history"]:
            return dict(prepared=False, error="No completed virtual consumption exists to prepare reproduction for.")
        if not any(a["occupied"] for a in before["assets"].values()):
            return dict(prepared=False, error="Virtual consumables are already fresh; no replacement was performed.")
        after = copy.deepcopy(before)
        replacements = {}
        # Exact scientific reproduction also needs fresh preparation/reaction vessels.
        for kind, asset in after["assets"].items():
            if asset["occupied"]:
                generation = asset["generation"] + 1
                replacements[kind] = dict(previous_id=asset["id"], new_id=f"{kind}-{generation}",
                                          previously_occupied=list(asset["occupied"]))
                asset.update(id=f"{kind}-{generation}", generation=generation, occupied=[])
        record = self._commit(before, after, "virtual_resources_prepared", replacements=replacements,
                              acknowledged_printed_positions=sorted(set(prior_printed_positions)),
                              acknowledged_used_tips=sorted(set(prior_used_tips)))
        return dict(prepared=True, acknowledged=True, replacements=replacements,
                    prior_printed_positions=sorted(set(prior_printed_positions)),
                    prior_used_tips=sorted(set(prior_used_tips)), before=before, after=self.read(), event=record,
                    physical_status="NOT RUN")


def reproduction_checks(first: dict, second: dict) -> dict:
    usage = (first.get("virtual_consumption") or {}).get("usage") or {}
    preparation = second.get("resource_preparation") or {}
    consumption = second.get("virtual_consumption") or {}
    recalled = (second.get("recalled") or {}).get("virtual_resource_usage") or {}
    replacements = preparation.get("replacements") or {}
    first_after = (first.get("virtual_consumption") or {}).get("after", {}).get("assets", {})
    next_before = consumption.get("before", {}).get("assets", {})
    required = [kind for kind, key in KINDS.items() if usage.get(key)]
    checks = dict(
        prior_usage_recalled=bool(usage) and recalled == usage,
        prior_paper_positions_acknowledged=bool(usage) and preparation.get("prior_printed_positions") == sorted(usage.get("printed_positions", [])),
        prior_tips_acknowledged=bool(usage) and preparation.get("prior_used_tips") == sorted(usage.get("used_tips", [])),
        fresh_virtual_consumables_prepared=preparation.get("prepared") is True and all(kind in replacements for kind in required),
        used_consumables_not_reused=bool(consumption) and all(
            next_before.get(kind, {}).get("id") != first_after.get(kind, {}).get("id")
            and replacements.get(kind, {}).get("previous_id") == first_after.get(kind, {}).get("id")
            and replacements.get(kind, {}).get("new_id") == next_before.get(kind, {}).get("id")
            and not next_before.get(kind, {}).get("occupied") for kind in required),
    )
    return dict(checks=checks, complete=all(checks.values()),
                previous_usage=usage, replacements=replacements, scope="virtual digital twin; no physical consumption")
