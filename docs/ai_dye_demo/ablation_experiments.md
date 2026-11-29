# Four component ablations (experiments 4–7)

The independent harness reuses NanoDrop's compiler, validator, standalone v19
generator, local simulator and YAML memory API. It makes no robot connection.
It neither imports the HTTP runner nor executes model-generated Python. The
existing GUI, terminal, workflow defaults and hardware definitions are unchanged.

Protocol **v19** is the repository workflow version. Its Opentrons Protocol API
level is **2.15**, tested with the existing Opentrons 7.0.2 simulator. The harness
finds the existing isolated interpreter; `--simulator-python` overrides discovery.

## Run or resume

From the repository root, using the existing `ai` environment:

```powershell
conda activate ai
python scripts/experiments/run_agent_ablations.py
```

This runs the experiments sequentially, with the enabled condition first. It
uses the existing `.env` provider/model and credentials, temperature zero, bounded
planning turns, eight-second request pacing, no SDK transport retries, and a
40-second LLM timeout. Up to two identical-request retries for explicit per-minute
quota errors are recorded separately, including the server's retry delay. It does not
modify or copy credentials. Each actual API call and native tool call is counted.
Run `--probe` to check model connectivity only, `--experiment 7` to select a pair,
or `--offline` to run real deterministic controls and explicitly incomplete AI
conditions. `--output` selects another results directory. No live mode exists.

`--reevaluate-existing` freezes the saved agent conversations and tool calls and
applies one common independent evaluation policy without any new LLM calls. It
writes new timestamped evidence, preserves the original outcomes, and records
the evaluator source separately from each original agent cohort. An explicit
final validated-plan hash may identify an already generated, successfully
simulated agent tool plan; a chat summary need not repeat every scientific field.
The hash, stored candidate and actual successful tool result must agree. The
independent evaluator then rebuilds and simulates that same candidate against
the request-derived oracle. It never substitutes an expected answer.

The default `ablation_results/manifest.json` records configuration fingerprints,
all attempts, environment versions and artifact hashes. A repeated invocation
reuses intact successful trials and completed negative findings without changing
their outcomes. Incomplete or damaged trials get new timestamped directories.
`--retry-failed` explicitly appends new attempts for completed negative findings.
For experiment 7, an intact successful Part 1 is reused even if Part 2 needs to
be resumed. Never overwrite prior successful or failed evidence.

Directory names use the actual local execution time, `MMDDYY_HHMMSS`. Conditions
contain the request, full agent-facing conversation, final raw response, decoded
plan, tool call requests/results, validation, compilation and simulation evidence,
and `results.json`. Successful candidates have an exact matching `protocol.py`
and `config.yaml`. Failed candidates have a prominent
`NOT_VALIDATED_DO_NOT_RUN_ON_ROBOT.txt`; any model-written Python is retained as
untrusted text and never executed. Missing-context cases have no invented plan.

## What is controlled

Every pair has identical requests, hardware/handling, model, temperature, shared
context and independent evaluation. Only its named component flag changes.

| Pair | Intervention | Scope |
| --- | --- | --- |
| 4 | Final plan schema on/off | Typed Pydantic/provider structured output versus ordinary prose or loose JSON/YAML. Native tool argument schemas and downstream robot safety validation remain. |
| 5 | Named laboratory procedure on/off | Only `skills/ablation_procedures/nanodrop_mini_print.md` is withheld. Shared NanoDrop edit/language skills remain. No tool retrieves the withheld procedure. |
| 6 | Executable agent tools on/off | The enabled agent explicitly calls the repository planner/calculator, generator/simulator and history reader. Disabled agents get no tool or evaluator feedback before finalizing. |
| 7 | Persistent history access on/off | Fresh conversations; history is an isolated operator-specific store using the existing memory API. Both arms' evaluator retains its own Part 1 evidence. |

No default factors, wells or print positions are included in the agent's hardware
context. The common decoder accepts explicit scientific tables and repository
YAML/logical dilution references without a typed agent envelope. Other ordinary
prose uses a separate blinded evidence reader. That reader sees only the final response,
quotes every experimental fact, and cannot calculate or fill omissions. Its
calls are evaluator calls, not agent turns. Decoder failures are reported
separately from incorrect agent plans. A single fixed final typed-plan adapter
feeds the same independent scientific oracle and unchanged physical validators.

Stock/diluent calculations supplied by an agent are scored before the compiler
calculates transfers. The expected 2×/4×/8× stock amounts are 75/37.5/18.75 µL
and water amounts are 75/112.5/131.25 µL. An incorrect agent calculation stays
incorrect even if a safely compiled protocol calculates the correct amount.
Successful simulation of an incorrect scientific plan is not task success.

Simulation uses `dry_run: false` **inside the local simulator**, exercising all
liquid operations rather than only preflight. The harness has no path to physical
execution. Extra recording-fake checks establish command/plan parity and P20
limits; these are labeled additional checks, never digital-twin results.

Memory records use `mode: SIMULATION` and `completion: SIMULATED`. Retrieval checks
the recorded experiment ID, configuration hash, original validation/simulation
artifacts and their hashes. Simulation completion never creates a physical-state
claim. Unknown prior completion is reported as unknown, not as an instruction to
invent or duplicate Part 1. The continuation oracle requires only 8× in C11 → C1.

`ablation_summary.md` and `ablation_results.csv` distinguish agent/decoder errors,
validation, compilation, simulation and missing-context outcomes. They include
observed turns, calls and retries, with artifact locations. Three deterministic
controls exercise the full, initial and continuation workflows. These controls
are never substituted for LLM comparisons. These single paired examples support
illustration, not statistical claims of component superiority.

## Physical verification later — WORK robot laptop only

No command below is run by the harness. First review the exact exported config,
protocol, validation, simulation and `results.json`. Only conditions with
`status: success`, `ready_for_physical_verification: true`, intact hashes, and no
NOT_VALIDATED marker are physical-verification candidates. Review tip policy,
liquid loading, paper alignment, the calibrated setup and actual robot readiness.
The simulation cannot validate liquid accuracy, carryover, tip behavior or drop
deposition. The unchanged defaults reuse a single tip, return it to the rack,
and retain the documented 1.1 mm print height pending physical revalidation.

Copy the reviewed condition folder and use the repository on the real robot
laptop. Keep robot discovery in `configs/robot.yaml`. Use `conda activate llm`
and the existing Vertex AI/gcloud ADC configuration for real agent interactions.
For example, in a fresh PowerShell session, set the reviewed YAML path:

```powershell
conda activate llm
$reviewedConfig = 'C:\path\to\reviewed-condition\config.yaml'
python scripts/manual/run_vial_print_robot.py --config $reviewedConfig
```

That existing runner command contacts the physical robot, rebuilds and validates
the selected experiment, and defaults to **dry-run/preflight only**. It is not a
local simulator command. Do not substitute a different config or a manually
edited protocol. The runner rebuilds the v19 shared latest artifact from this
exact YAML rather than silently using the default eight-sample experiment.

Only after explicit operator confirmation of physical readiness and approval of
the reviewed experiment, the operator can deliberately enable liquid motion:

```powershell
python scripts/manual/run_vial_print_robot.py --config $reviewedConfig --live
```

Both commands retain the existing build/simulation/validation path; neither
uses skip flags. If the isolated simulator is not selected automatically, append
`--simulator-python 'C:\path\to\existing-api-2.15\python.exe'` using the real
laptop's installed path. Do not change instrument settings to make a check pass.
