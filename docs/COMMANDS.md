# Operating commands

For the current automated A-F ablation sweep, use [the persistent WORK runtime guide](ai_dye_demo/PERSISTENT_ABLATION_RUNTIME.md):
one client/readiness phase, fresh session state, zero default Vertex pacing, and no confirmation prompts.
See [capacity findings](ai_dye_demo/VERTEX_RATE_LIMIT_FINDINGS.md) for read-only quotas and bounded throughput diagnostics.

HOME examples were checked offline. WORK network/physical commands require the
WORK laptop and remain unverified here. Start in the repository:

```powershell
cd C:\code\opentrons_home\ot2-lab-suite
conda activate ai
```

## NiceGUI and the AI agent

HOME defaults to no model or robot connection:

```powershell
python scripts/launch_agent.py --config configs/home/agent.yaml
python scripts/launch_agent.py --config configs/home/agent.yaml --terminal
```

Enter `quit` to leave the terminal. NiceGUI serves `http://127.0.0.1:8080`.
For AI-assisted simulation, copy the HOME launcher YAML, set `offline: false`
and retain `simulate: true`. Use the existing `.env` API-key setup
(`LLM_PROVIDER=api-key`, `GOOGLE_API_KEY`). No credentials belong in YAML.
`model: null` retains `.env` model selection; an explicit model overrides it for
this launcher process. `temperature` is also configurable.

Original entry points remain available:

```powershell
python scripts/ai_dye_demo_gui.py --simulate --offline --config configs/workflows/defaults/ai_agent_dilution_print_demo.yaml
python scripts/ai_dye_demo.py --simulate --offline --operator Tester --config configs/experiments/dilution/example.yaml
```

Launcher `--config` selects a **launcher profile**; its `workflow_config` selects
the experiment. Direct GUI/agent/manual `--config` selects **experiment YAML**.

## Manual dilution and paper printing

Preview without an LLM, internet, protocol write or robot contact:

```powershell
python scripts/run_dilution.py --config configs/experiments/dilution/example.yaml
python scripts/run_paper_printing.py --config configs/experiments/paper_printing/example.yaml
```

Build a standalone protocol and resolved YAML into a new `runs/manual/` directory:

```powershell
python scripts/run_dilution.py --config configs/experiments/dilution/example.yaml --build
python scripts/run_paper_printing.py --config configs/experiments/paper_printing/example.yaml --build
```

Local simulation with the existing pinned API-2.15 environment (both checked):

```powershell
python scripts/run_dilution.py --config configs/experiments/dilution/example.yaml --simulate --simulator-python .venv/ot2-api-2.15-py310/python.exe
python scripts/run_paper_printing.py --config configs/experiments/paper_printing/example.yaml --simulate --simulator-python .venv/ot2-api-2.15-py310/python.exe
```

If that interpreter is unavailable, omit `--simulator-python` to use the active
environment's simulator; this is not an exact version-equivalence claim.
Logs are saved beside `protocol.py` and `config.yaml`. `--output` selects a new
artifact directory; existing directories are not overwritten.

Either manual script also accepts the existing combined dilution-and-print YAML:

```powershell
python scripts/run_dilution.py --config configs/workflows/defaults/ai_agent_dilution_print_demo.yaml
```

Existing standard/four-clover engines retain their schemas and scripts (both
summary commands checked):

```powershell
python scripts/manual/run_printing_workflow.py standard --config configs/experiments/paper_printing/01_printing_standard.yaml --summary
python scripts/manual/run_printing_workflow.py four-clover --config configs/experiments/paper_printing/02_printing_four_clover.yaml --summary
```

Omitting `--summary` builds and simulates with those existing engines, including
their existing shared latest-artifact updates. New NanoDrop manual scripts use
separate run directories instead.

## Create another experiment

```powershell
Copy-Item configs/experiments/dilution/example.yaml configs/experiments/dilution/my_experiment.yaml
notepad configs/experiments/dilution/my_experiment.yaml
python scripts/run_dilution.py --config configs/experiments/dilution/my_experiment.yaml
```

Change factors, volume, wells and enabled steps. For printing, copy its example
and change sources, positions, droplet volumes/counts and replicates. Examples
use one `base_config`; section mappings merge, lists replace. See
[configuration](../configs/README.md). NanoDrop factors are independent dilutions
from stock, not serial well-to-well transfers. The printing-only example assumes
its declared sample wells are already filled.

## Specialized printing methods

Each method is a YAML under `configs/experiments/specialized/`. Its header names the
build and robot commands. Build and simulate offline with, for example:

```powershell
python scripts/manual/build_print_from_vial.py --config configs/experiments/specialized/30_a11_paper5_column12_height_sweep.yaml
python scripts/experiments/run_sers_experiment.py --config configs/experiments/sers/sers_exp1_np_cv.yaml --plan
```

`scripts/experiments/run_printing_experiment_robot.py` selects these by workflow name
and contacts the robot: WORK only, see the known behaviour below.

Four-clover builds and offline layout plots (v12 shown; v13 is `four_clover_spacing_v13.yaml`):

```powershell
python scripts/manual/build_vial_dilution_print.py --config configs/printing/four_clover_v12.yaml --simulator-python .venv/ot2-api-2.15-py310/python.exe
python scripts/developer/plot_four_clover_layout.py --config configs/printing/four_clover_v12.yaml
```

The coordinate model is in `src/protocols/printing/12_four_clover_paper_print.py` and packing
in `configs/printing/four_clover_grid_locations.yaml`. Deck slots are in each YAML; for
`four_clover_v12.yaml`, source 7, paper 5 and P20 tips 9.

## Instrument and one-well checks

Both commands are offline and checked on HOME:

```powershell
python scripts/check_ot2.py --config configs/checks/ot2.yaml
python scripts/manual/test_single_dilution_c12.py --config configs/checks/single_dilution.yaml --preview
```

The one-well YAML exposes the former Python transfer, mixing, flow, labware and
tip settings. Default parameters and the existing protocol motion are retained.

## WORK laptop only

Retain WORK's `.env`, ADC, robot configuration and machine profiles. Do not copy
HOME credentials or settings over them.

```powershell
conda activate llm
python scripts/check_ot2.py --config configs/checks/ot2.yaml --check
python scripts/launch_agent.py --config configs/work/agent.yaml
```

Diagnostics use existing network/SSH checks without rewriting robot settings.
The WORK profile launches the existing live-capable GUI. Its arguments were
checked with `--preview` here; connectivity, Vertex AI and physical execution
were not tested. WORK agent authentication remains `LLM_PROVIDER=vertexai` with
its existing cloud project/location and gcloud ADC.

After explicit physical-readiness confirmation, the existing one-well command is:

```powershell
python scripts/manual/test_single_dilution_c12.py --config configs/checks/single_dilution.yaml
```

It retains its `LIVE` prompt before connection. For full experiments, use the
established GUI run controls or existing runner procedure in
[the demo guide](ai_dye_demo/README.md). No physical runner or deployment switch
is replaced. Raman commands remain in [raman/README.md](../raman/README.md).

## Known robot behaviour (WORK VALIDATION PENDING)

These predate the cleanup and are recorded, not changed. Read them before a WORK run.

- `run_printing_experiment_robot.py` refuses to start without `--live` only for a fixed
  list of workflows. Others, including height sweeps and nanoparticle layering, **start
  a real run without `--live`**. `--no-start` still uploads and creates a run on the
  robot; it only skips pressing play.
- `run_vial_print_robot.py --skip-build`: API 2.15 protocols bake their run mode at build
  time, so the printed mode can be wrong in both directions. With a v19 `--config` and no
  `--live` it prints "DRY RUN", but the NanoDrop snapshot has `DEFAULT_DRY_RUN = False`, so
  **liquid moves**. With `--live` on a snapshot baked dry, it prints "LIVE" and runs dry.
  Without `--config`, ID 1 takes the mode at run time and honours it.
- The AGENTS.md live command runs deprecated ID 1, which declares API 2.28, while
  `configs/robot.yaml` records a maximum of 2.15. NanoDrop uses ID 19.
- Files in `generated/protocols/current/` hold their last build, not the current YAML.
- Reprinting a position already printed in the session only warns. Printed positions
  are held in memory, so after a restart there is no warning at all.
- NanoDrop applies a waiting proposal when the model labels a message as approval, which is
  broader than the explicit approval words in `ai_dye_demo/known_limitations.md`.
- Paper dispense height differs by method: 1.1 mm in the standard profile (including
  layering 13 and 16) and NanoDrop, with 0.5 mm last physically confirmed; 0.5 mm in the
  clover, plate and SERS profiles; 1.0 mm for ID 1; `z_mm: 4.0` in v9 and v10a; 0.8–1.5 mm
  in sweep 30. The standard and NanoDrop value needs a WORK decision.
- `run_column1_layers_then_dye.py` plays configs 16 then 17. Its text says E1/F1 while
  the YAML targets E2/F2, and config 16 already overprints CV dye after 7,200 s before 17
  repeats it. Config 17 calls tip E1 clean, yet it appears to be the CV tip 16 returned.
  The intended method is the operator's decision: review before running.
