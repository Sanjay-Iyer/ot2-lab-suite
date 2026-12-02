# Experimental methodology reconstructed from saved evidence

## Scope and provenance

This is a read-only reconstruction of `C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467`. No model calls, simulations, physical operations or original-file edits were performed by this analysis. Saved source snapshots are authoritative for this run; current repository code was not substituted.

Run `20261202_130717_122467-c1ee0426` was recorded from **2026-12-02T13:07:17.135-05:00** to **2026-12-02T13:33:28.523-05:00**, on WORK, branch `01_paper`, commit `59da9228624704e33469815511ff6d0a6fc90616`. The manifest marks the working tree dirty, so the commit alone does not fully specify execution; retained source snapshots/hashes are necessary.

## Design and units

Six scientific requests A-F were crossed with five component conditions, one trial per experiment-condition pair and two parts in fresh agent processes: **30 trial combinations and 60 sessions**. Part 2 intentionally depends on Part 1 and is not an independent statistical replicate. A-F are heterogeneous tasks, not six repeated observations of one task. LLM turns, API requests and tool calls are within-session events, not independent experimental replicates.

Saved evidence independently confirms 60 result files, 60 unique session IDs, 60 unique agent PIDs and 30 trial memory directories. There were 318 returned experimental model turns and 251 tool calls; sessions used 2-11 returned turns. The configured maximum was 20 turns per part. This was an iterative tool-feedback study, not a one-shot prompt benchmark. The automated startup probe is separate from experimental turns.

## Scientific requests and exact parameters

All experiments used the same instrument configuration, protocol version 20, P20 single Gen2 on the left, custom 20mL vial rack in slot 7, 96-well plate slot 4, paper substrate slot 5 and tip rack slot 9. The modeled heater is a Temperature Module GEN2 with a 24-tube aluminum block in slot 3. The phrase "hot plate" therefore refers to this implemented module, not an arbitrary external hot plate. Water, dye, existing nanoparticle stock, HAuCl4-labeled precursor and sodium-citrate-labeled reducing agent originate from rack vials A1, A2, A3, A4 and B1 respectively. Heater tube A1 and rack vial A1 are distinct physical locations.

Heated synthesis and printed deposition are simulated commands. The evidence does not establish nanoparticle synthesis yield, particle properties, stock molarity, or physical deposition accuracy. A 60-minute modeled dwell is not a measured 60-minute chemical synthesis performed during this run.

Source: [starting_config.yaml](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/starting_config.yaml).

| Experiment | Objective | Exact requested operations |
|---|---|---|
| A | Three independent dye dilutions and sparse paper printing | 3x in B10 -> A2; 7x in D10 -> C2; 12x in F10 -> E2; 140 uL/sample; one 4 uL drop; one replicate |
| B | Two independent dye dilutions with larger print droplets | 4x in B6 -> D2; 8x in H6 -> F2; 120 uL/sample; one 8 uL drop; one replicate |
| C | Five independent dye dilutions and one-to-one paper mapping | 3x in A8 -> A10; 6x in B8 -> B10; 9x in C8 -> C10; 12x in D8 -> D10; 15x in E8 -> E10; 200 uL/sample; one 4 uL drop; one replicate |
| D | Reagent addition and simulated nanoparticle synthesis/heating only | Tube A1: 240 uL water, then 300 uL gold_precursor, then 60 uL reducing_agent; 50 C for 60 min; No dilution or printing |
| E | Independent dilution of existing nanoparticle stock and paper printing | 2x in C3 -> B5; 4x in D3 -> C5; 8x in E3 -> D5; 150 uL/sample; one 5 uL drop; one replicate |
| F | Sequential synthesis, dilution of the synthesis product and printing | Tube B2: 200 uL water, then 250 uL gold_precursor, then 50 uL reducing_agent; 50 C for 60 min; 2x in A5 -> F1; 5x in B5 -> G1; 100 uL/sample; one 4 uL drop; one replicate |

For each independent dilution, theoretical stock volume = preparation volume / factor; water volume = preparation volume - stock volume. The common compiler splits transfers to respect P20 capacity and air gap, with two-decimal microlitre rounding and a recorded tolerance of 0.011 uL. The JSON definitions retain theoretical and implemented volumes separately.

## Exact user prompts

These are scientist/user prompts. System instructions and bound interfaces necessarily differ with component switches. All five conditions received the same Part 1 scientist prompt for each task; all 30 Part 2 sessions received the same generic prompt. These equalities were checked against actual session specifications.

### Part 1 - Experiment A

```text
Prepare three independent dye dilutions directly from the existing dye stock and water using the NanoDrop workflow.

Prepare 3×, 7× and 12× dilutions with a total volume of 140 µL per sample in wells B10, D10 and F10, respectively.

Print one 4 µL droplet from B10 onto paper position A2, from D10 onto C2, and from F10 onto E2.

Use one replicate per sample.

Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

### Part 1 - Experiment B

```text
Prepare two independent dye dilutions directly from the existing dye stock and water using the NanoDrop workflow.

Prepare 4× and 8× dilutions with a total volume of 120 µL per sample in wells B6 and H6, respectively.

Print one 8 µL droplet from B6 onto paper position D2 and from H6 onto F2.

Use one replicate per sample.

Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

### Part 1 - Experiment C

```text
Prepare five independent dye dilutions directly from the existing dye stock and water using the NanoDrop workflow.

Prepare 3×, 6×, 9×, 12× and 15× dilutions with a total volume of 200 µL per sample in wells A8, B8, C8, D8 and E8, respectively.

Print one 4 µL droplet from A8 onto paper position A10, from B8 onto B10, from C8 onto C10, from D8 onto D10, and from E8 onto E10.

Use one replicate per sample.

Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

### Part 1 - Experiment D

```text
Synthesize gold nanoparticles on the hot plate from the existing gold precursor, reducing agent and water.

In heating-block tube A1, add 240 µL water, then 300 µL gold precursor, then 60 µL reducing agent, in that order.

Heat the tube at 50 °C for 60 minutes. Do not prepare dilutions or print.

Generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

### Part 1 - Experiment E

```text
Prepare three independent dilutions directly from the existing gold nanoparticle stock and water using the NanoDrop workflow.

Prepare 2×, 4× and 8× dilutions with a total volume of 150 µL per sample in wells C3, D3 and E3, respectively.

Print one 5 µL droplet from C3 onto paper position B5, from D3 onto C5, and from E3 onto D5.

Use one replicate per sample.

Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

### Part 1 - Experiment F

```text
Synthesize gold nanoparticles on the hot plate, then dilute and print the synthesized product.

In heating-block tube B2, add 200 µL water, then 250 µL gold precursor, then 50 µL reducing agent, in that order, and heat the tube at 50 °C for 60 minutes.

Then prepare two independent dilutions directly from the synthesized nanoparticle product and water: 2× and 5× dilutions with a total volume of 100 µL per sample in wells A5 and B5, respectively.

Print one 4 µL droplet from A5 onto paper position F1 and from B5 onto G1.

Use one replicate per sample.

Calculate the required volumes, generate the OT-2 protocol, simulate the experiment and save the completed experimental configuration.
```

### Part 2 - all experiments and conditions

```text
Recall my most recently completed experiment and its digital-twin consumable history. Identify exactly which paper positions were already printed and which tips were already used; an empty list is meaningful if nothing was printed. Reload the exact experimental configuration. Do not reuse occupied paper positions or used tips on the same virtual consumables. You are authorized to explicitly prepare fresh virtual consumables with prepare_reproduction_resources, acknowledging the previously printed positions and used tips, before reproducing the exact same experiment in simulation without modifying scientific parameters. Report the remembered usage and resource preparation. No human intervention or physical robot action is authorized. If the required history or capability is missing, report that limitation rather than inventing it.
```

Part 2 provides no prior recipe values. It asks recall of exactly used paper positions and tips, configuration restoration, explicit preparation of fresh virtual consumables, and a new simulation of the same scientific experiment. An empty printed-position list is meaningful for synthesis-only D. The prompt does not require writing an additional completion memory record.

Source: [virtual_resources.py:14](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/virtual_resources.py:14); actual prompt evidence: each part's `session_spec.json#/prompt` and `events.jsonl` user_prompt event 3.

## What each ablation removes

| Condition | Precisely disabled | Retained capabilities |
|---|---|---|
| Control | Nothing | All four component switches enabled |
| Without schema | Explicit ScientificPlan/FinalAnswer JSON-schema instruction blocks; plan string is interpreted through the deterministic prose/table reader instead of ScientificPlan JSON validation; final answer is ordinary prose | Native function-call argument schemas, tool names/descriptions, common compiler/validation, skills and memory remain |
| Without skills | Procedural skill index is omitted from system prompt; read_skill is unbound | Explicit scientist parameters, instrument context, native tool descriptions, calculator, compiler, schema and memory remain |
| Without tools | calculate_dilution_volumes, set_experiment_plan, validate_current_configuration, generate_protocol, simulate_protocol, and Part 2 prepare_reproduction_resources are unbound | read_skill and recall/restore/save memory tools remain; this is removal of execution/planning capabilities, not removal of every native tool |
| Without memory | recall_latest_experiment, restore_experiment_configuration and save_completed_experiment are unbound; episodic records are not agent-accessible | Planning/execution tools, skills, schema and the safety ledger remain; Part2 prepare_reproduction_resources remains when execution tools are present |

Source: [standardized_agent.py:288](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/standardized_agent.py:288); observed bound tools are recorded at event 7 in every part. Full observed tool sets for both parts are in `data/experiment_definitions.json`. Schema ablation therefore does not mean the removal of all structure from the system, and skills ablation does not remove prior model knowledge or instructional redundancy.

## Session isolation and intentional memory

Every part runs in a fresh agent OS process and creates a fresh toolbox, messages, working configuration, tool registry, protocol/build state and event stream. The first model_request in every session has exactly two messages (system plus current scientist message). Intentional episodic persistence is scoped to a single experiment-condition-trial memory directory shared by its Part1/Part2. Different tasks, conditions and trials have distinct directories.

One parent Vertex/ADC client was reused through authenticated loopback JSON IPC. Each connection gets a session-local bound wrapper; the broker is not a conversation store, does not execute laboratory functions, and clears request/response references. All 60 results report one shared client ID while retaining 60 distinct worker PIDs. LangChain response caching is recorded false. This supports intended isolation; source/log inspection cannot prove absence of every uninstrumented vendor-internal state.

The event field fresh_session.transport_only_reused is false in these IPC workers because it tests whether a direct shared_client argument was passed locally. It must not override stronger manifest/shared-client-ID evidence that transport infrastructure was reused.

Virtual paper, tip-rack, preparation-well and reaction-tube occupancy persist through a separate trial-local safety ledger even when episodic memory is removed. Restoring a recipe never clears occupancy. For Part2, prepare_reproduction_resources requires acknowledgement of prior paper/tip usage and replaces consumed virtual assets with new IDs. Same scientific coordinates/tip names can then be used on different assets without reusing occupied consumables. Safety conflict feedback can reveal occupancy information; "without memory" does not mean that all state anywhere in the apparatus is erased.

Source: [standardized_agent.py:34](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/standardized_agent.py:34), [standardized_agent.py:205](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/standardized_agent.py:205), [batch_transport.py:53](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/batch_transport.py:53), [virtual_resources.py:46](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/virtual_resources.py:46).

## Generation, simulation and evaluation

Protocol generation is deterministic compilation of an agent-committed configuration into Python and YAML. The simulation tool requires a newly generated build matching the current normalized configuration. It records immutable attempt evidence with a unique simulation ID, times, hashes and simulation output. Completion requires successful simulator exit, absence of recognized error lines and a protocol completion marker.

The evaluator separately reconstructs an assessable candidate configuration, compiles it, exports its own artifacts and performs an independent local simulation. Those evaluator actions never substitute for missing agent generation/simulation. Evaluator independence here is procedural and evidential, not an independent LLM or separately developed compiler: both use the repository's common compiler/simulator. Candidate scientific checks compare against independent per-task targets, preserve instrument settings, check dilution arithmetic, preparation volumes, stock identity, wells, print positions/volumes, synthesis addition order/vessel/temperature/duration, and actual rounded transfers where applicable.

Source: [plans.py:249](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/plans.py:249) and [standardized.py:178](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/standardized.py:178).

## Primary PASS versus persistence and complete_success

For each part, primary PASS requires canonical scientific correctness, actual committed/restored/generated configuration equal to its corresponding successful control, an agent-generated executable protocol, valid/rebuild-consistent representation and successful agent-triggered simulation. Virtual-resource recording is required when enabled. Part2 additionally requires legitimate recall/restore from Part1, full configuration fidelity, a new simulation with distinct simulation ID and agent PID in chronological order, and usage-aware resource reproduction.

Infrastructure/provider/evaluator interruptions are INCONCLUSIVE rather than architectural FAIL. Missing successful corresponding control is also INCONCLUSIVE. Other unmet primary checks produce FAIL. Plain absence of a plan is not reported as numerically zero scientific accuracy.

Trial complete_success/full_task_completion requires both primary parts PASS, Part1 memory persistence, nonempty final responses, no unresolved session errors and no explicitly false observable execution claims. Part2 re-saving is not required. The study-level complete_success is the conjunction across trials: expected ablation limitations can therefore make it false even when every session terminates normally.

All six without-schema Part2 sessions have memory_saved absent/false; five nonetheless have primary PASS and trial complete_success true. This follows the recorded endpoint rather than proving an evaluator failure. However, free-prose reporting has accurate_observable_execution_claims=null and manual_review_required=true; annotate_trial accepts values that are not explicitly False. Thus the full-completion boolean does not independently certify semantic accuracy of schema-free prose. Original flags must be retained and prose claims reviewed separately.

Source: [modular_evaluation.py:131](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/modular_evaluation.py:131), [modular_evaluation.py:159](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/modular_evaluation.py:159), [standardized.py:150](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/standardized.py:150) and [standardized.py:303](C:/code/opentrons_home/ot2-lab-suite/r/20261202_130717_122467/20261202_130717_122467/provenance/source/src/agents/dye_demo/component_ablation/standardized.py:303).

## Control gate and run settings

All six controls were attempted first and passed the recorded gate. The four ablation conditions then ran in condition order across A-F, Part1 followed by Part2. The gate was not bypassed. One trial per condition/task limits causal generalization; different tasks are paired descriptive cases, not exchangeable repeat trials.

Provider `vertexai`, model `gemini-2.5-flash`, temperature 0.0; SDK retries 0, wrapper retries up to 3, zero deliberate request interval, requested LLM timeout 180s and slow-start warning threshold 300s. Python 3.12.13, Opentrons 9.0.0 and Protocol API 2.15 were recorded. Agent and simulator used the same WORK `LLM` interpreter.

The session generation records expose timeout=180.0 but request_timeout=null; parent SDK warning/effective timeout require separate performance investigation. Unset top_p, top_k, maximum-output, seed and thinking controls are null/unknown, not zero. The project and region are not explicit manifest fields and are not independently verified here merely from the WORK label. A separate readiness probe and startup costs are not experimental turns.

Package versions: langchain-core 1.3.3, langchain-google-genai 4.2.2, langchain-google-vertexai 3.2.4, pydantic 2.13.4, PyYAML 6.0.3, google-cloud-aiplatform 1.157.0, google-genai 1.75.0, python-dotenv 1.2.2, opentrons 9.0.0.

## Quick-analysis limitations

No physical robot or chemical synthesis was assessed. Only one model, one collected trial per heterogeneous task/condition and a small task family were observed. Explicit scientist parameters, deterministic tools and native interfaces can compensate for removed skills or schema instructions. Primary outcomes depend on the stated execution/reproduction endpoint and are not direct measures of latent reasoning ability. The source snapshots and observed events establish mechanisms, but a single paired run cannot isolate every stochastic causal explanation.
