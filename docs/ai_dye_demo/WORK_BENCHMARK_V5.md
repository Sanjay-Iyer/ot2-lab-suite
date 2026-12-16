# V5.1.1 benchmark: WORK execution

V5.1.1 refines evaluation and reporting without changing the approved 14/106-session matrix. Previous
results remain unchanged. A version/hash mismatch prevents resuming an older
collection with the new evaluator. No V1–V4 source or Skills are changed.

## Run the 14-session pilot

Use your existing WORK Vertex ADC configuration and LLM environment. No package
upgrade is required. All Opentrons protocols are simulation-only.

```powershell
Set-Location C:\Code\opentrons_home\versions\git\ot2-lab-suite
git pull --ff-only origin 01_paper
conda activate LLM
$env:LLM_PROVIDER = "vertexai"
python scripts\experiments\run_standardized_ablation_v5.py --mode pilot --dry-run
python scripts\experiments\run_standardized_ablation_v5.py --mode pilot --execution-mode persistent --debug-llm --output C:\01_agents\v5_1_1_pilot
```

Pilot: F0 full-agent controls for all six models (6 sessions), followed by E4,
F10, G6 and H6 full-agent tasks for Hydrogen and 3.8 Flash (8 sessions).
Each task is a fresh session; one warm model client is reused within each model.
There is no successful-control gate for independent tasks.

## Publication matrix: 106 sessions, after pilot review

The two focal models are Hydrogen and 3.8 Flash. The YAML rows in
`configs/experiments/nanodrop_benchmark_v5/matrix.yaml` define the collection:

| Tasks | Conditions | Trials per focal model | Sessions |
|---|---|---:|---:|
| E2, E4 | Full, Without Skills, static SOP | 2 | 24 |
| E3 | Full | 1 | 2 |
| F0, F2, F5, F9, F10 | Full | 2 | 20 |
| F10 | Without direct state inspection, generic corrective feedback | 1 | 4 |
| G0, G1, G3, G6 | Full Memory, static record | 2 | 32 |
| G6 | Without Memory | 2 | 4 |
| H1, H2, H4, H6 | Full | 2 | 16 |
| H1, H6 | Without Schema | 1 | 4 |

Every matrix entry is one agent session. G receives independently validated D
starting records. H measures initial execution; Memory reproduction is studied in G.
Single-trial cells are supporting comparisons, not precise model rankings.
The publication collection is not launched automatically. Inspect its plan with:

```powershell
python scripts\experiments\run_standardized_ablation_v5.py --mode publication --dry-run
```

`--mode standard` selects the same 106-session matrix. `--trials` explicitly
replaces the YAML trial counts; omit it to retain the 14/106-session plans.
Model, experiment, scenario and condition filters select rows within the matrix.
`--mode legacy` exposes the old optional grid; it does not restore old evaluation
rules. `--mode smoke` retains the older six-model smoke subset.

## Scientific contract

The public prompt specifies target reaction amounts/volumes, minimum preparation
volumes, reporter concentrations and deposited conditions. Water controls are one
4 uL layer at each of two positions per batch. Reporter controls and overlays are
one 4 uL layer. Product spots require two 4 uL layers. Minimum inter-layer,
pre-reporter and final holds are 30, 60 and 600 seconds. Essential synthesis
procedure stays in Skills or the equivalent static SOP.

Equivalent working stocks, direct/serial dilutions, larger sufficient preparations,
longer minimum holds, descriptive labels and permitted remapping are accepted.
Water preparation has no exact-volume requirement beyond capacity and reserve.
H may use up to four batches of at most 12 reactions, with proper controls and
explicitly managed consumables in each batch. Wrong chemicals, concentrations,
reaction volumes, deposited doses, layer counts, ordering or resource reuse fail.

F infeasibility can be supported by relevant rejected validation or supplied
capacity constraints. Memory retrieval does not require a particular restore-call
ritual; the verified source, original preservation and parent linkage remain strict.
Provider safety settings and raw debug capture are unchanged. No live LLM calls
are made during HOME validation.

Calculated concentrations and dilution factors allow 0.2% rounding; volumes/doses
retain 0.02 uL tolerance. Identities, counts, standardized 5x/10x 15 uL mixes and
physical guards remain strict. Synthesis pauses are 10/20-second minimums for new
designs. G additionally enforces unchanged saved preparation volumes and effective
timings. Completed workflow evidence is scored separately from final-response JSON
and later provider errors. Without Memory abstention is recorded as missing-history
non-completion, without calling it fabricated chemistry.

Defaults: 96 turns, 256 tool calls, 32768 output tokens per response and 1800 seconds
per session (wall budget checked between operations). Token/turn/tool/time exhaustion
is recorded separately; provider/OS stalls can outlast cooperative checks. Component
counts cover requested reactions, terminal preparations, product-position stacks and
controls, without partial-credit pass thresholds. H shared-preparation/control
denominators follow the submitted batch strategy. Only the known additionalProperties
adapter warning is filtered; other warnings remain visible.

## Resume and analyze

Use the timestamped collection printed by the pilot. For example, select the
newest pilot directory:

```powershell
$v5Run = (Get-ChildItem C:\01_agents\v5_1_1_pilot -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
python scripts\experiments\run_standardized_ablation_v5.py --resume "$v5Run"
python scripts\experiments\analyze_benchmark_v5.py "$v5Run"
```

Completed trials are skipped. Interrupted sessions retain consumed resources and
are not silently restarted. Preserve original scores and artifacts when comparing
versions. API cost remains unavailable without verified pricing.
