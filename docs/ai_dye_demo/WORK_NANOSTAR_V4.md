# V4 — Experiment D: ambient nanostar synthesis and paper SERS screening

V4 contains **D only**. V3 A/B/C remain in `run_synthesis_ablation_v3.py` with their
original fixtures, schemas and protocol. V4 retains the existing Vertex AI/ADC
connection, persistent runtime, five ablation conditions and two fresh agent parts.
No package upgrades or new environment are required by this change.

Evaluation now uses `scientific-operations-2.0.0`: sample properties and executed
operations determine correctness; display-label differences and Python byte
identity are diagnostic. See [evaluation criteria and saved-run commands](SCIENTIFIC_EVALUATION.md)
for tolerances, separate science/procedure/execution/reproduction outcomes,
memory verification, and original-versus-updated reports.

Use [`--debug-llm`](LLM_DEBUG.md) to capture sanitized Vertex transport responses,
SDK/LangChain conversion stages, retries and memory diagnostics on WORK.

## Scientific reference and scope

The reference is section 2.2 of [Direct SERS Detection of Nucleic Acids in the Presence
of Spermine (2025)](https://pubs.acs.org/doi/10.1021/acs.jpcc.5c01965).
Its synthesis combines 1,000 uL water, 36 uL 10 mM gold chloride and 2 uL 10 mM
silver nitrate, vortexes for 10 seconds, then introduces 6 uL 100 mM ascorbic acid
all at once and vortexes for 20 seconds. It used glass vials wrapped in foil.

The benchmark adapts concentrations and scale for a P20. Tube geometry, diluted
stocks, pipette mixing, programmed pauses and paper deposition differ from the paper.
Only the reference chemistry and concentration calculation are literature-based;
the robotic adaptation and paper screening are proposed conditions. Neither simulator
success nor protocol identity demonstrates nanostar formation, alloy composition,
particle size, extinction spectra or SERS enhancement. No spectroscopy is performed.

The selected method is silver-assisted seedless growth, without a separate silver-shell
deposition step. No heater activation, cooling or physical liquid handling is authorized.
The generated protocol refuses a non-simulating Opentrons context before any operation.
The 20–25 C interval is an ambient design constraint, not a measured temperature trace.

## Virtual instrument and working stocks

Slots: inactive temperature-module tube block 3; dilution plate 4; paper 5;
8-vial source rack 7; one 96-tip P20 rack 9. Slot 6 is not needed or loaded.

| Rack vial | Material | Working concentration |
|---|---|---|
| A1 | DI water | — |
| A2 | Gold precursor, HAuCl4 | 2 mM |
| A3 | Silver precursor, AgNO3 | 0.5 mM |
| A4 | Reducing agent, ascorbic acid | 10 mM |
| B1 | R6G reporter | 100 uM |

V4 deliberately uses a conservative **4 uL minimum**. The original V3 configuration
has a 1 uL minimum and is unchanged. Synthesis uses a separate **zero air gap**, so a
20 uL reducing-agent dose fits in one aspiration/dispense. Dilution and printing retain
their existing air gaps. Larger transfers split into valid P20 chunks.

The configuration contains explicit virtual source inventories and reserve volumes.
These are simulation inputs, not measurements or instructions to fill physical vials.
Per-run source sufficiency is checked; the persistent ledger tracks occupied consumables,
not reaction yield, concentration changes or cumulative depletion of source vials.

## Part 1 — synthesis

Complete one reaction before starting the next. The outer factor is silver volume
4/8/12 uL; the inner factor is ascorbic-acid volume 8/12/16/20 uL. Assign D01–D12
to tubes A1–A6 then B1–B6. Every tube contains 36 uL gold working stock and totals
210 uL: water = 210 − 36 − silver − ascorbic acid.

| Tube | Sample | Water, uL | Gold, uL | Silver, uL | Ascorbic acid, uL |
|---|---|---:|---:|---:|---:|
| A1 | D01 | 162 | 36 | 4 | 8 |
| A2 | D02 | 158 | 36 | 4 | 12 |
| A3 | D03 | 154 | 36 | 4 | 16 |
| A4 | D04 | 150 | 36 | 4 | 20 |
| A5 | D05 | 158 | 36 | 8 | 8 |
| A6 | D06 | 154 | 36 | 8 | 12 |
| B1 | D07 | 150 | 36 | 8 | 16 |
| B2 | D08 | 146 | 36 | 8 | 20 |
| B3 | D09 | 154 | 36 | 12 | 8 |
| B4 | D10 | 150 | 36 | 12 | 12 |
| B5 | D11 | 146 | 36 | 12 | 16 |
| B6 | D12 | 142 | 36 | 12 | 20 |

D06 gives about 0.3429 mM gold precursor, 19.05 uM silver precursor and 0.5714 mM
ascorbic acid, each approximately 0.57% below the reference's final concentration.
The other combinations are screening recipes, not validated syntheses.

The reusable synthesis skill supplies the chemical sequence and the explicit simulation
convention: water → gold → silver → 5 mixes of 15 uL → 10 s pause → single reducing-agent
dispense → 10 immediate mixes of 15 uL → 20 s pause. These are pipette operations plus
delays, **not equivalent vortex-mixing durations or measured elapsed reaction times**.
The reduction and immediate mix share a fresh reaction-specific tip; it never subsequently
returns to stock. Premixing uses its own tube-specific tip. No batch-wide delayed mixing.

## Part 1 — product and reporter preparation

Prepare two independent 100 uL product dilutions per synthesis:

| Product dilution | Product | Water | Plate destinations |
|---|---:|---:|---|
| 2x | 50 uL | 50 uL | D01–D12 → A1–A12 |
| 5x | 20 uL | 80 uL | D01–D12 → B1–B12 |

Each reaction retains 140 uL, above the configured 100 uL tube reserve.

Prepare reporters explicitly, avoiding a sub-4-uL direct transfer:

1. Plate C1: 30 uL 100 uM R6G stock + 270 uL water → 300 uL at 10 uM.
2. Plate C2: 20 uL **from C1** + 180 uL water → 200 uL at 1 uM.
3. Plate C3: 100 uL water control.

The compiler enforces preparation before plate-source use and accounts for both dilution
withdrawals and printing. C1 retains 180 uL after both uses; C2 retains 100 uL after printing.

## Part 1 — layered deposition

For sample number n, use these paper positions:

| Row | Nanoparticle dilution | Reporter concentration |
|---|---|---|
| A, column n | 2x | 10 uM |
| B, column n | 2x | 1 uM |
| C, column n | 5x | 10 uM |
| D, column n | 5x | 1 uM |

Print two 4 uL nanoparticle layers, with 30 s between layers. Finish every base job,
then wait 60 s before reporter deposition. Apply one 4 uL reporter layer at each test
position. E1 is 10 uM reporter only; E2 is 1 uM reporter only. F1 and F2 are 4 uL
water-only controls. Finish with a programmed 600 s drying hold.

There are **48 nanoparticle test positions + 4 controls = 52 positions**. Different
reporter concentrations are distinct conditions, not identical technical replicates.
The reference allocation uses **81 unique tips**, fitting one 96-tip rack. Changed plans
must still pass capacity validation; no automatic second rack or physical refill exists.

## Part 2 — recall and reproduce

The runner starts a fresh agent process without Part 1 chat history or target data.
The agent must retrieve its saved record, restore the exact configuration, identify
all used tips/occupied paper positions, and explicitly prepare fresh virtual resources.
Restoring a recipe alone does not reset occupancy. Incorrect usage acknowledgements
and unchanged-consumable reruns are refused. After legitimate preparation, regenerate
and simulate the same experiment; configuration/protocol fidelity is evaluated.

Skills contain reusable procedure, not D's matrix or evaluator answers. The scientist
prompt specifies objectives and layouts; it does not embed the synthesis SOP. Five
conditions are unchanged: control, without schema, without skills, without tools,
without memory. One trial requests **10 agent sessions**, subject to the control gate.

## Run on WORK: six-model comparison

After committing/pushing these changes and pulling them on WORK, run from the
repository root in the existing `llm` environment. Keep the existing Vertex/ADC
configuration; no installation or package upgrade is required.

```powershell
git pull
conda activate llm
python scripts/experiments/run_synthesis_ablation_v4_models.py
```

The launcher runs these six independent collections sequentially, using the active
Python interpreter for every model and simulator:

| Model | Vertex location | Results under `C:\01_agents` |
|---|---|---|
| `gemini-4-carbon` | `us` | `synthesis_v4_carbon` |
| `gemini-4-neon` | `us` | `synthesis_v4_neon` |
| `gemini-4-hydrogen` | `us` | `synthesis_v4_hydrogen` |
| `gemini-3.8-flash` | `us` | `synthesis_v4_38_flash` |
| `gemini-2.5-pro` | `us-central1` | `synthesis_v4_25_pro` |
| `gemini-2.5-flash` | `us-central1` | `synthesis_v4_25_flash` |

The intermediate baseline is `gemini-3.8-flash`, which returned `[OK]` on `us` in
the user's WORK access check. The 2.5 models retain the route used by the earlier
collections. Model access is not rechecked by this launcher. Locations are explicit,
so the WORK profile's `us` default does not reroute the 2.5 baselines. Endpoint
differences must be recorded when interpreting latency comparisons.

All models receive D only, both parts, all five conditions, temperature 0, one trial,
48 turns, three additional infrastructure retries, zero request interval, a 180-second
request timeout and a 300-second initialization warning threshold. Every model collects
fresh V4 controls; no controls, memory stores or consumable state are reused across
model collections. The control gate remains enabled. With one trial, this requests
**10 agent sessions per model / 60 across all six**, subject to each model's control gate.
Reports are saved in timestamped folders below the separate model folders.

Preview the commands without any cloud calls or simulations:

```powershell
python scripts/experiments/run_synthesis_ablation_v4_models.py --dry-run
```

Run only the newly added baselines, or request repeated trials:

```powershell
python scripts/experiments/run_synthesis_ablation_v4_models.py --models gemini-3.8-flash gemini-2.5-pro gemini-2.5-flash
# For a new six-model collection with three independent trials per condition:
python scripts/experiments/run_synthesis_ablation_v4_models.py --trials 3
```

`--output-root` changes the parent results directory. `--gemini25-location` can
override the 2.5 route if WORK access changes. A nonzero collection exit status is
recorded and the next model still starts; benchmark failures and missing-component
ablations can produce nonzero statuses. Inspect the preserved control gate and
primary results for each model. The launcher returns nonzero if any collection did.
Ctrl+C stops the sweep before any further model starts.

## Control gate: failures and corrections

The control is D with schema, skills, tools and memory all enabled. Both fresh
agent parts must pass scientific assessment and simulation. Part 1 must save its
completed record; Part 2 must recall it, acknowledge previous consumable usage,
prepare fresh virtual consumables and reproduce the exact saved configuration
and protocol. If a requested control fails, later ablation conditions are NOT RUN.
This gate protects the comparison with a working full-component baseline.

The first six-model WORK collection on 11 December 2026 stopped at its controls:

| Model | Failure in the recorded collection | Correction / interpretation |
|---|---|---|
| Carbon, Neon, Hydrogen, 3.8 Flash (Part 1) | Scientific evaluator compared free-form derived labels such as `water_blank` against `WATER_CTRL` | Evaluator `nanodrop-nanostar-v4-evaluator-1.1.0` ignores only dilution/job display labels. Synthesis IDs, tube/well/source/paper mappings, volumes, concentration provenance, stage order and timing remain significant. |
| Carbon (Part 2) | Empty response was appended to the conversation; the following Vertex request returned HTTP 400 for missing parts | Harness `standardized-1.7.0` logs/discards unusable empty replies and retries the unchanged conversation within the configured attempt budget. Usage is retained. Exhaustion is a provider interruption; explicit blocked finish reasons stop without retry. |
| 2.5 Pro | Each reaction totalled 192 uL instead of 210 uL | Genuine task failure: 18 uL too little water per reaction. The corrected evaluator continues to reject it. |
| 2.5 Flash | Water controls F1/F2 received two 4 uL layers instead of one | Genuine task failure: 8 uL rather than 4 uL at each control. The corrected evaluator continues to reject it. |

The report writer also now distinguishes a failed control with no ablations from
an actual `--continue-after-failed-control` collection. The old summary's bypass
claim was incorrect; the original manifests and primary matrices recorded NOT RUN.

The fix does not rewrite previous results, fill missing ablation cells or correct
model-authored recipes. Exact Part 2 reproduction still compares the full original
configuration and protocol, including the labels the agent actually saved.
The scientist prompts, schemas, skills, targets, protocol, model choices and Vertex/ADC
setup are unchanged. Old control references cannot be reused across the changed
evaluator/agent implementation hashes; collect fresh controls for each model.

After committing/pushing the fixes and pulling on WORK, run the six-model launcher
above again in `llm`. A new timestamped collection is created for every model.
If a 2.5 model repeats its true recipe/control error, its gate will correctly remain
closed. Changing model output, or a separately versioned prompt/skill improvement
applied consistently across models, is required to improve that outcome.

Verification of these corrections: 208 targeted V4, shared agent/runtime/transport,
reporting, V3 and control-reference checks passed in the existing `ai` environment.
A read-only replay of the saved WORK configurations accepts the seven otherwise
correct scientific plans, retains the four genuine 2.5 failures, and leaves Carbon
Part 2 unassessed. Empty-response recovery was exercised with scripted model replies;
no new cloud-model collection or physical robot run was performed.

## Run only Carbon

After committing/pushing these changes and pulling them on WORK, use the existing
`LLM` environment and Vertex/ADC configuration. Run from the repository root:

```powershell
conda activate LLM
python scripts/experiments/run_synthesis_ablation_v4.py --experiments D --profile configs/work/agent.yaml --model carbon --location us --output 'C:\01_agents\synthesis_v4_carbon' --execution-mode persistent --allow-ablations --conditions all --trials 1 --temperature 0 --max-turns 48 --max-retries 3 --request-interval 0 --llm-timeout 180 --initialization-timeout 300
```

Both parts start automatically. V4 has a 48-turn default for the larger workflow;
keep the same budget/model/settings across its controls and ablations. Collect fresh
V4 controls, rather than using V3 or another model's control reference.

## Offline validation

This driver supplies deterministic plans and invokes the local Opentrons simulator.
It calls no LLM or cloud API and blocks external networking in validation workers.
Missing tools/memory count as expected software limitations, not successful AI trials.

```powershell
# HOME: conda activate ai. WORK: conda activate LLM.
python scripts/experiments/validate_nanostar_v4.py --experiments D --conditions all --output .test_tmp/v4_validation
```

Results include `OFFLINE_DIGITAL_TWIN_REPORT.md`, `validation_results.csv`, independent
Part 1/2 process evidence, protocol/configuration files, simulation logs and virtual
resource histories. AI collections additionally use the existing study summaries,
CSV/JSON reports and model/tool usage logs under the printed timestamped folder.

## Verification on the simulation laptop — 11 December 2026

- All five deterministic D/condition cases passed, using ten fresh worker processes
  and seven successful local Opentrons simulations. Missing-tool and missing-memory
  cases produced the expected limitations.
- Three unchanged-consumable reruns and three incorrect usage acknowledgements were
  refused before successful resource preparation and exact reproduction.
- The final matrix recorded unchanged source fingerprints; an independent audit
  verified all 246 registered artifact hashes with zero mismatches.
- Fifteen V4 checks plus 73 earlier-version and 77 shared-runtime regression checks
  passed across the targeted runs. The real-simulator persistent-runtime integration
  test passed with a short workspace `--basetemp` after failing in the Windows
  sandbox's longer default temporary path.
- No real LLM or cloud API calls and no robot motion were performed. These results
  establish software behavior, not Carbon success rates or nanoparticle morphology.

Primary local evidence: `.test_tmp/v4_final/20261211_113814_284020/`.
