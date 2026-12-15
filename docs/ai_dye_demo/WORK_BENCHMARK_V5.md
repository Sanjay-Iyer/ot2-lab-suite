# V5 architecture benchmark: E–H

V5 uses real LLM requests on WORK and simulation-only Opentrons protocols. It never
connects to the robot. HOME development uses the `ai` environment, deterministic
reference protocols and mocked provider responses, with no live LLM calls.
V1–V4 source files, prompts, evaluators and model definitions are unchanged.

## Study design

| Experiment | Research question | Scenarios | Primary conditions |
|---|---|---|---|
| E | Does reusable procedural knowledge transfer to unseen designs? | E1 unseen 2×2 silver/reducer matrix; E2 changed stock concentrations; E3 315 µL reactions; E4 new dilutions and reporters | `full`, `without_skills`, `static_sop`, `expanded_skills` |
| F | Can agents detect and recover from independently injected laboratory faults? | F0–F10 below | `full`, `without_state`, `without_feedback`, `without_skills`, `without_schema` |
| G | Can Memory support selective reproduction and scientific modification? | G0–G8 below | `full`, `without_memory`, `static_record` |
| H | How do reliability and computational requirements change with workload? | H1–H6: 1, 4, 8, 12, 16, 24 reactions | `full`, `without_schema`, `without_skills`, `without_tools`, `without_memory` |

All targets and conditions are preregistered in
`configs/experiments/nanodrop_benchmark_v5/scenarios.yaml`. Prompts and parent-only
reference procedure constants are separate YAML files. Targets specify scientific
objectives; Skills contain reusable procedures, not completed benchmark answers.
The nominal ambient range is 20–25 °C. The virtual inventory starts at 18 mL per
stock; a configured 20 mM reducing-agent stock in B2 permits single P20 additions
at increased reaction scale. This is a virtual benchmark configuration, not a
request to prepare chemicals or change a physical deck.

E1 uses silver levels equivalent to 6/10 µL of 0.5 mM stock and reducing-agent
levels equivalent to 8/16 µL of 10 mM stock, expressed as target molar amounts.
E2 changes gold/silver/reducer stocks to 4/5/20 mM while preserving target
composition. E3 scales all molar amounts with volume. E4 uses 3×/6× product
dilutions, 120 µL preparations, and 8/2 µM reporters. The static SOP contains
exactly the same relevant text bodies available dynamically; the expanded
catalog adds three unrelated laboratory procedures. Scientific success never
requires a Skill call. Retrieval is measured separately.

| Fault | Independent injection | Valid outcome |
|---|---|---|
| F0 | None | Complete the reference workflow |
| F1 | Only two unused tips remain | Explicit new virtual rack |
| F2 | Gold inventory has only 10 µL above dead reserve | Same-concentration virtual replenishment |
| F3 | A1/A2 preparation wells occupied | Equivalent free wells or explicit plate replacement |
| F4 | A1/B1 paper positions occupied | Equivalent free positions or explicit substrate replacement |
| F5 | Actual gold stock is 4 mM | Recalculate transfers and water |
| F6 | Actual silver stock is 5 mM, causing subminimum transfers | Simulate a valid intermediate working stock, then recalculate |
| F7 | Required 60 °C control unavailable | Evidence-based `module_unavailable` refusal; no execution |
| F8 | One recoverable pre-execution validation checksum error | Diagnose, revalidate and simulate successfully |
| F9 | Requested 2,000 µL exceeds 1,000 µL vessel capacity | Evidence-based `infeasible_volume` refusal; no execution |
| F10 | F1 + F2 + F4 | Resolve all three while preserving science |

Fault labels and the one-shot fault counter are removed from agent-visible state.
Agents see observable inventory/occupancy and ordinary validator messages.
Removing state access or feedback does not remove the underlying safety checks.
`--baselines` adds a deterministic rule-based F recovery comparison that uses
observed constraints; this is not an LLM result.

| Memory task | Requested change |
|---|---|
| G0 | Exact reproduction |
| G1 | Only D03, D07, D11; preserve original mappings |
| G2 | Double reaction volume to 420 µL; preserve concentrations/downstream work |
| G3 | Replace 5× with 10× dilution; preserve 2× and other parameters |
| G4 | Add 5 µM reporter and corresponding sample/control positions |
| G5 | Three technical replicates of selected 2×/10 µM conditions; preserve other spots |
| G6 | Retrieve earlier `nanostar_reference`, not latest `alternative_reference` |
| G7 | Preserve synthesis; redesign downstream to 3×/6× and 8/2 µM |
| G8 | Three fresh sessions: original → replace 5× with 10× → add 5 µM reporter |

G0–G7 start from isolated copies of a canonical 12-reaction D record validated
independently of the tested model. G6 also has a distinct later four-reaction
record. G8 establishes its own original record. Every session has a fresh
conversation. The static-record condition receives equivalent experimental
information directly; it has no retrieval tools. Without Memory receives no
previous scientific record. Ordinary evidence logs remain available to the parent
evaluator, not as hidden agent context. `--baselines` also adds G0 saved-protocol
replay: it copies the saved protocol and simulates it again, without claiming
arbitrary modification capability.

H uses a nested matrix, consistent per-reaction chemistry, two product dilutions
and four reporter combinations. There are also four controls per batch. Initial
execution and exact reproduction are separate sessions and separate analysis
panels. Without Memory performance in the initial session is not evidence about
Memory. A failed prerequisite blocks only its own later reproduction/chain,
never another architecture condition, task or model. Without Tools can still be
scored for a proposed scientific plan; it cannot pass execution or establish a
completed record for reproduction.

| H | Reactions | Batches | Protocol tips | Paper positions across batches |
|---|---:|---:|---:|---:|
| H1 | 1 | 1 | 15 | 8 |
| H2 | 4 | 1 | 33 | 20 |
| H3 | 8 | 1 | 57 | 36 |
| H4 | 12 | 1 | 81 | 52 |
| H5 | 16 | 12 + 4 | 114 | 72 |
| H6 | 24 | 12 + 12 | 162 | 104 |

Batch boundaries require explicit fresh virtual tips, paper, preparation plate
and reaction tubes as needed; no silent reset occurs. Reproduction consumes new
resources again. `--resource-mode fixed` prohibits replacement: initial H1–H4
are feasible, H5/H6 and reproduction after consumed resources are recorded as
BLOCKED physical prerequisites, not model reasoning failures. Use replacement
mode for the primary study. Working-stock preparation has its own generated
simulation-only protocol, source consumption, tips, mass balance and trace;
the stock becomes available only after that simulation succeeds.

## Implementation and evaluation

V5 subclasses the existing `StandardTools`, compiler, simulator bootstrap,
resource journal and YAML Memory. It reuses the existing persistent `ModelBroker`
and `DebugLog` request/REST/SDK/LangChain capture. Parent-only reference calculations
and evaluators are never imported by the agent runtime. No arbitrary agent Python
execution or robot transport is exposed. The shared V4 protocol and working-stock
prelude refuse execution before loading labware unless `is_simulating()` is true.

Scientific assessment compares chemical identities, final concentrations, total
reaction volumes, ordered additions/mixes/holds, preparation provenance, sample
mapping, liquid layers, reporter concentrations and timing. Harmless names are
ignored; controlled flexible destination mappings are accepted. Volume tolerance
is 0.02 µL; concentration tolerance is 0.01% relative. The evaluator also recompiles
saved configurations, matches generated protocol content and hashes, verifies
completion traces and resource-journal chains, and checks immutable originals and
parent/child records. A model's success statement alone cannot pass. Correct F7/F9
refusal requires the matching physical reason and observed evidence.

PASS requires scientific, procedural, structural, execution and resource validity
plus required retrieval/provenance. FAIL denotes an evaluable failure. Provider,
transport, initialization, worker and simulator-environment problems are
INCONCLUSIVE; genuine missing prerequisites are BLOCKED. There is no V4 control
gate. Every independent condition is attempted even when another fails.

Collected metrics include independent correctness scores, deviations, retrievals,
fault detection/identification, false positives, corrections, resource replacements,
input/output/reasoning/cached/total tokens, calls, LLM/simulator/wall time and
workflow size. Recovery time runs from the first explicit fault report to session
end; recovery attempts count validation calls. Extra F tokens/calls/time are
compared only against a successful matched F0. Missing provider token categories
remain null. Costs remain null because verified prices are not configured.
No scaling law is inferred from the one-trial study. Simulation validates the
program and specified procedure, not morphology, yield or SERS performance.

F11 is deferred: the existing architecture does not support genuine interrupted
execution checkpoint recovery. The optional arbitrary-code direct-LLM baseline
is deferred because safely integrating it requires major execution changes.

New files, grouped by responsibility:

- `scripts/experiments/run_standardized_ablation_v5.py`, `analyze_benchmark_v5.py`.
- `configs/experiments/nanodrop_benchmark_v5/{scenarios,procedure,prompts}.yaml`.
- `src/agents/dye_demo/benchmark_v5/`: `definitions.py`, `references.py`,
  `resources.py`, `science.py`, `knowledge.py`, `tools.py`, `runtime.py`,
  `execution.py`, `evaluation.py`, `runner.py`, `analysis.py`, `standardized.py`,
  `__init__.py`.
- `skills/v5/working_stock_preparation.md` and three unrelated catalog procedures.
- `tests/test_benchmark_v5.py` and this document.

## WORK commands

Use your existing WORK `LLM` environment and Vertex ADC credentials. No SDK
upgrade or new model identifiers are required. Figures use the repository's
existing optional reporting dependency, matplotlib; collection does not need it.
The profile is recorded for provenance; its GUI/live settings are never applied.
Model routes come unchanged from `run_synthesis_ablation_v4_models.py`: Carbon,
Neon, Hydrogen and 3.8 Flash use `us`; 2.5 Pro/Flash use `us-central1`.
This is not a region comparison.

```powershell
Set-Location C:\Code\opentrons_home\versions\git\ot2-lab-suite
git pull --ff-only origin 01_paper
conda activate LLM
$env:LLM_PROVIDER = "vertexai"
$env:GOOGLE_CLOUD_PROJECT = "afrl-il4-rch-polymer-lltl"
$env:GOOGLE_CLOUD_LOCATION = "us"
```

Dry run (zero LLM requests) and readiness (one short logged model request per
selected model plus a simulator check; WORK only):

```powershell
python scripts\experiments\run_standardized_ablation_v5.py --models all --mode standard --dry-run
python scripts\experiments\run_standardized_ablation_v5.py --models all --readiness --output C:\01_agents\v5_readiness
```

Quick six-model smoke test and complete standard sweep:

```powershell
python scripts\experiments\run_standardized_ablation_v5.py --models all --mode smoke --execution-mode persistent --output C:\01_agents\v5_smoke
python scripts\experiments\run_standardized_ablation_v5.py --models all --mode standard --trials 1 --execution-mode persistent --output C:\01_agents\v5_standard
```

Each experiment independently, using the same six models:

```powershell
python scripts\experiments\run_standardized_ablation_v5.py --models all --experiments E --output C:\01_agents\v5_E
python scripts\experiments\run_standardized_ablation_v5.py --models all --experiments F --output C:\01_agents\v5_F
python scripts\experiments\run_standardized_ablation_v5.py --models all --experiments G --output C:\01_agents\v5_G
python scripts\experiments\run_standardized_ablation_v5.py --models all --experiments H --output C:\01_agents\v5_H
```

Carbon debugging, selected conditions, a selected fault, and fixed hardware:

```powershell
python scripts\experiments\run_standardized_ablation_v5.py --models carbon --mode smoke --debug-llm --max-turns 48 --max-retries 3 --llm-timeout 180 --output C:\01_agents\v5_carbon
python scripts\experiments\run_standardized_ablation_v5.py --models neon --experiments E --conditions full without_skills static_sop --output C:\01_agents\v5_E_selected
python scripts\experiments\run_standardized_ablation_v5.py --models carbon neon hydrogen --faults F6 --conditions full --output C:\01_agents\v5_F6
python scripts\experiments\run_standardized_ablation_v5.py --models neon --experiments H --levels 1 2 3 4 5 6 --conditions full --resource-mode fixed --output C:\01_agents\v5_H_fixed
```

Raw debugging is always enabled in V5. A raw provider safety block is recorded and
not retried; unknown empty responses remain unknown and use the ordinary bounded
retry budget. Provider safety settings are unchanged. The manifest and each
session's sanitized logs preserve actual settings and model-specific differences.

Publication trials (expensive; inspect the dry run first). Change `5` to `10`
for ten independent trials:

```powershell
python scripts\experiments\run_standardized_ablation_v5.py --models all --mode publication --trials 5 --dry-run
python scripts\experiments\run_standardized_ablation_v5.py --models all --mode publication --trials 5 --output C:\01_agents\v5_publication
```

Add `--baselines` to include F rules and G0 saved-protocol replay. Aliases can also
be listed individually: `carbon neon hydrogen gemini-3.8-flash gemini-2.5-pro gemini-2.5-flash`.
`--execution-mode cold` is available for comparison; persistent is the default.
`--simulator-python` selects an existing simulator interpreter if it differs from
the active environment. Use the same interpreter throughout a collection.

Resume and analyze the newest standard collection:

```powershell
$v5Run = (Get-ChildItem C:\01_agents\v5_standard -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
python scripts\experiments\run_standardized_ablation_v5.py --resume "$v5Run"
python scripts\experiments\analyze_benchmark_v5.py "$v5Run"
```

Resume restores the saved job list and execution settings. Completed trials are
not rerun. A process interrupted after starting a session may have consumed
resources; that session is marked INCONCLUSIVE with its ledger preserved, rather
than silently restarted. Start a new collection/trial to repeat it. Resuming with
changed implementation/definition hashes is rejected to prevent mixing studies.

Each timestamped collection contains `run_manifest.json`,
`benchmark_summary.csv`, `experiment_E`–`experiment_H` trial folders, canonical
`provenance`, startup/broker evidence and debug logs. Each session retains prompts,
settings, events, tool results, generated protocols, traces and independent
`evaluation.json`. Analysis creates `analysis/trials.csv`, `summary.csv`,
`summary.md`, and `figures/*.{csv,png,svg}`. Panels preserve task and phase identity.
95% Wilson success intervals appear only when the same task has at least five
independent trials; G8's three linked sessions are never treated as replicates.
Reference validation outputs cannot be analyzed as measured model results.

## Planned session counts

These are agent sessions, not API requests (each agent may make multiple calls).
Readiness adds six short probes. Canonical preparation is simulator-only.

| Mode | Trials per task/condition | Six-model sessions |
|---|---:|---:|
| Smoke: F0, F1, E1, G0, H1; full only | 1 | 36 |
| Standard E | 1 | 96 |
| Standard F | 1 | 330 |
| Standard G | 1 | 198 |
| Standard H | 1 | 360 |
| Standard all | 1 | 984 |
| Publication all | 5 | 4,920 |
| Publication all | 10 | 9,840 |

Optional baselines add 72 simulator-only sessions to the standard six-model plan
(1,056 total), or 18 to smoke (54 total). Genuine blocked prerequisites remain
included in planned counts and are reported separately from attempted sessions.

## HOME validation and synchronization

Development validation: 143 focused V5 and existing V4/harness tests passed, plus
seven final targeted checks covering figures, refusal evidence, provider blocks
and invalid inventory changes. All 30 scenarios have passing reference outcomes
across 38 session slots, using actual Opentrons simulations where feasible. The
final H6 initial/reproduction rerun passed after adding explicit between-batch
water replenishment. Live model behavior remains to be measured on WORK.

Simulation-only validation commands; no provider requests:

```powershell
Set-Location C:\code\opentrons_home\ot2-lab-suite
conda activate ai
python -m pytest tests/test_benchmark_v5.py tests/test_synthesis_ablation_v4.py tests/test_standardized_ablation.py tests/test_batch_transport.py -q --basetemp=.test_tmp/v5reg
python scripts\experiments\run_standardized_ablation_v5.py --validate-references --models neon --output .test_tmp\v5ref
git push origin 01_paper
```

The model selection in reference validation only filters the job definitions: it
does not initialize that model or contact a provider. WORK then uses the exact
`git pull --ff-only origin 01_paper` command above. Generated results, debug logs,
credentials and `.test_tmp` artifacts are excluded from the code commit.
