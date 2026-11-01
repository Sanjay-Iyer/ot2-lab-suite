# OT-2 Lab Suite — Skills

This directory holds **Agent Skills** for the OT-2 Lab Suite. Each skill is a
self-contained playbook (`SKILL.md` + frontmatter) describing one capability
area, with the exact commands, file paths, and safety gates needed to perform it.

> **Environment note:** Skills that touch the physical robot (SCP, SSH,
> `opentrons_execute`) are written for the **lab laptop** — the machine with the
> real OT-2 connection, the live `.env`, and the SSH private key. The dev/code
> laptop cannot reach the robot; on it, only the config/generate/simulate steps
> work. LLM-backed testing on the simulation laptop may use
> `LLM_PROVIDER=api-key` + `GOOGLE_API_KEY`; live robot laptop agent runs must use
> Vertex AI / gcloud ADC with `LLM_PROVIDER=vertexai` and `GOOGLE_CLOUD_PROJECT`.
> See [commands](../docs/COMMANDS.md) for the two-machine split.

The primary publication demo is [Agent NanoDrop](../src/agents/dye_demo/README.md).
Its runtime skills are the four `nanodrop-*` entries below; other skills and
older agent tool libraries remain available for their original workflows.

## Skills

| Skill | Directory | What it covers |
|-------|-----------|----------------|
| **ot2-labware** | [`ot2-labware/`](ot2-labware/SKILL.md) | Create, derive, and validate custom Opentrons labware definitions (YAML config or structured params → validated JSON) via the agent tools or the CLI generator |
| **ot2-protocols** | [`ot2-protocols/`](ot2-protocols/SKILL.md) | Build, validate, generate, and simulate OT-2 workflow protocols (dilution, printing) |
| **ot2-robot-control** | [`ot2-robot-control/`](ot2-robot-control/SKILL.md) | Interact with the live OT-2 from the lab laptop: connectivity checks, SCP deploy, SSH, and running workflows with `opentrons_execute` |
| **vial-dilution-print** | [`vial-dilution-print/`](vial-dilution-print/SKILL.md) | The older 20 mL vial → 96-well dilution → 8-channel paper-print demo: build/validate/simulate/CV tools, protocol mechanics, and the full `vial_dilution_print.yaml` parameter dictionary |
| **printing_workflow** | [`printing_workflow/`](printing_workflow/SKILL.md) | An older printing workflow in the **unified config-driven schema**: P20 (single-spot) + P300 (8-up) selection, materials/vials, dilution/mixing, build/validate/simulate, begin/end imaging, and hardware/safety constraints. |
| **standard-paper-printing** | [`standard-paper-printing/`](standard-paper-printing/SKILL.md) | Runtime procedure for registered exact-well standard printing workflows. |
| **design-paper-printing** | [`design-paper-printing/`](design-paper-printing/SKILL.md) | Runtime procedure for registered continuous-coordinate design workflows. |
| **four-clover-printing** | [`four-clover-printing/`](four-clover-printing/SKILL.md) | Runtime specialization selected after the design registry resolves `four_clover`. |
| **standard-printing-experiment** | [`standard-printing-experiment/`](standard-printing-experiment/SKILL.md) | Build reviewed standard printing experiment YAML; loaded by the optional printing agent. |
| **four-clover-experiment** | [`four-clover-experiment/`](four-clover-experiment/SKILL.md) | Build reviewed four-clover experiment YAML; loaded by the optional printing agent. |
| **96-well-labware** | [`96-well-labware/`](96-well-labware/SKILL.md) | Create a regular 8 x 12 custom plate definition; used by the optional labware agent. |
| **ot2-robot-profile** | [`ot2-robot-profile/`](ot2-robot-profile/SKILL.md) | The hardware and software profile of this lab's OT-2, and the rules protocols follow to match it. |
| **nanodrop-edit-semantics** | [`nanodrop-edit-semantics/`](nanodrop-edit-semantics/SKILL.md) | Agent NanoDrop router: question vs change, scopes, and ADD / MODIFY / REPLACE edit modes (incl. the startup default selection). |
| **nanodrop-printing** | [`nanodrop-printing/`](nanodrop-printing/SKILL.md) | Agent NanoDrop router: logical print sources, per-source print intents, one-group edits, plan-wide print settings. |
| **nanodrop-dilutions** | [`nanodrop-dilutions/`](nanodrop-dilutions/SKILL.md) | Agent NanoDrop router: dilution factors and series edits, percentage mixtures, what cannot be made. |
| **nanodrop-plan-settings** | [`nanodrop-plan-settings/`](nanodrop-plan-settings/SKILL.md) | Agent NanoDrop router: deck, vials, tips, liquid-handling switches, lab-owned fields, physical reports. |

The four `nanodrop-*` skills (frontmatter `domain: dye_demo`, `agent: nanodrop`) are runtime procedures of the
Agent NanoDrop dye demo: [`src/agents/dye_demo/skills/`](../src/agents/dye_demo/skills/__init__.py) loads all of them, in
their `order`, after the router's fixed output contract (`conversation.CORE_ROUTER_PROMPT`). Editing one changes how
the router reads messages; Python still executes the edit modes and every physical check.

## How these relate to the AI agent

The optional agent in [`src/agents/optional/main.py`](../src/agents/optional/main.py) exposes 18 LangChain
tools that already orchestrate most of these steps conversationally. These skill
files document **both** paths:

1. **Agent path** — what to say to the running agent (`python -m src.agents.optional.main`)
2. **Manual path** — the underlying CLI commands / scripts, for when you want to
   do it by hand or debug a failure

## Related docs

- [src/agents/README.md](../src/agents/README.md) — current and optional agents
- [docs/SOP_AI_Agent_Lab_Laptop.md](../docs/SOP_AI_Agent_Lab_Laptop.md) — operator SOP
