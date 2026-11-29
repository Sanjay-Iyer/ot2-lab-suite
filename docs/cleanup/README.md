# Repository cleanup — 2026-10-31

Only `01_paper` is developed. This is HOME: offline software work and simulations
only. No hardware, cloud calls, new branches or new worktrees.

Baseline: HEAD `0129290`, 48 top-level Python scripts, 430 local generated Python
protocols (36 tracked), 11 registered worktrees. `inventory.csv` is the manifest;
`reviews.md` holds batch evidence, independent reviews and corrections.

Private external archive: `C:\code\opentrons_home\ot2-lab-suite-archive\20261031`, on
this laptop only. Each batch has `files.zip` and `manifest.private.json` with original
paths, source commit, SHA-256, sizes and restoration instructions. The baseline batch
holds credentials and scientific data: never publish its manifest. Restore selected
members to a new directory and verify hashes before use.

| Phase | Status |
| --- | --- |
| C0 baseline and inventory | PASS/PASS; external snapshot verified |
| C1 scripts | PASS/PASS; 48 → 6 top-level scripts; 41 grouped; 1 archived |
| C2 agent families | PASS/PASS; 13 optional modules grouped, 2 historical harnesses archived; skills index complete |
| C3 protocols/configs | PASS/PASS; 7 legacy templates and 47 YAMLs grouped with values unchanged |
| C4 generated artifacts | PASS/PASS; 430 → 0 in source; 32 snapshots tracked in `generated/protocols/current/`, 3 checks in `src/protocols/checks/`, 395 archived |
| C5 documentation | PASS/PASS; `docs/` Markdown 94 → 43; superseded guides, plans, audits and reviews archived; WORK recovery tools kept in `docs/recovery/` |
| C6 worktrees and temporary files | PASS/PASS; 11 → 1 worktree; 13 branches kept; 94 `.test_tmp` entries moved to the archive; 76 permission-locked scratch folders left in place |
| C7 final audit | PASS/PASS on `73f0823`: 2340 passed, 27 failed, 5 skipped, with no regression against the baseline; 40/40 documented commands; evidence in `evidence/final/` |

`run_suite.py` runs the guarded test suite on a `git archive` export, with no worktree, and
compares a full run with the recorded baseline. `run_commands.py` runs the documented offline
commands in that export, and `checks.py` is the quick offline check. None of them establishes
physical validity.

## Retired, recoverable and locked

Retired worktrees and scratch content were moved rather than deleted. In the external archive:

- `C6-retired-worktrees/`: eight `b04-*` baseline worktrees and `ot2-wt-1-2`, as they were.
- `C6-worktree-preservation/`: each worktree's HEAD, status, patch, changed and untracked
  files with hashes, plus the ignored `experiment_history` of `ot2-wt-phase1`.
- `C6-test-tmp/`: 94 former `.test_tmp` entries and `session-evidence/`, the logs of this
  work's test exports. **The `.test_tmp/C*` and `cleanup-checks-*` paths cited in `reviews.md`
  are now here.**

`ot2-wt-phase1` was clean and was removed with `git worktree remove`. Its commit `1838b3a`
remains on `codex/task-1-1-deterministic-approval` and `codex/task-1-2-run-gate`.

Deleted, with nothing unique in them: 52 regenerable cache folders, this work's 13 disposable
test exports, and the `ot2-wt-phase1` copies of the three tracked photos (hashes matched).

**Deferred:** 76 scratch folders in `.test_tmp/` and six in `raman/results/` deny access to
this account. They were not forced. Git ignores them, and they do not affect the application.

## Deliberately kept

- **41 grouped scripts.** 24 have a test or YAML that names them. The other 17 are
  standalone operator or developer tools that could not be shown to be obsolete.
- **Older agents, as optional.** The modules in `src/agents/optional/` have tests, apart
  from two auth diagnostics. The launchers in `scripts/experiments/` have no tests of their
  own. None could be shown to be redundant with NanoDrop.
- **Deprecated protocol IDs 1, 2, 3, 4, 6, 7, 8**, under `legacy/`, because the registry
  and documented configs still reach them.
- **All skills.** Each is indexed in `skills/README.md`.
- **Old paths in protocol source comments**, so protocol bytes stay identical.
- **`configs/robot.yaml`, machine, labware and constraint YAML comments**, which WORK may
  have edited locally, so a pull cannot conflict with them.

## Not done here

Consolidating the three registries and the copy-pasted runner helpers (12 names, 50
definitions) would be refactoring. `src/printing/experiment_configs.py` still writes new
YAML to the flat `configs/experiments/` root. `requirements.txt` omits some directly
imported packages (`requests`, `langgraph`, PIL, `zeroconf`, `jsonschema`).

## Open questions — WORK VALIDATION PENDING

Each predates the cleanup, and none was changed. Current behaviour is listed in
[commands](../COMMANDS.md#known-robot-behaviour-work-validation-pending).

- Paper dispense height: 0.5 mm last physically confirmed, 1.1 mm configured for the
  standard profile and NanoDrop; other methods use other values.
- Clover engine: modified `02` against instrument-validated `12`.
- Plate aspiration and dispense heights differ between profile and demo.
- Configs 16 and 17 run together read as 8 CV deposits and 40 uL with two holds, against 4
  documented. The intended method is the operator's decision.
- Robot software and API: `robot.yaml` records 7.0.2 and API 2.15, while IDs 1 and 2,
  `plate_waste_disposal.py` and `p300_single_nozzle_smoke_test.py` declare 2.28.
- Reused paper: `second_run_avoids_printed_positions` expects avoidance, but occupied
  positions are reprinted with only a warning (`validation.py`). This needs a decision.
- Pinned analysis has never exercised a dry run: the trace recorder forces it off.
- Older reader: a request for different drop counts per column loses the second count, and
  `drops_at` can add an extra print. See `task-0.4/baseline_report.md` in the archive.
- Recorded motion details: blow-out at Opentrons' default 7.56 uL/s, not the configured
  3 uL/s; air gap at 5 mm above the well; a shared mixing tip returns to the stock vial.
- Approval path: `session.py` applies a waiting proposal when the model labels a message as
  approval, while `known_limitations.md` says only explicit words approve. The deterministic
  approval and run-gate candidates remain unmerged, in `reviews/task-R0/recovered/` in the archive.
- Stop latency, tip and plate state after a stop, custom-labware upload, labware offsets and
  calibration evidence, clover placement accuracy and dried-ring diameter, the new example
  YAMLs, and the `llm` environment. See the
  [physical validation checklist](../printing/WORK_LAPTOP_PHYSICAL_VALIDATION.md).

## Updating the WORK laptop

**Do not pull `f8882f7` by itself.** It deletes the tracked snapshots and gives no
replacement, so the AGENTS.md live command fails before upload. Wait until the later
commits are pushed. On WORK, before pulling:

1. Copy the whole checkout folder somewhere private and outside it. This is the full-state
   backup, including `.env`, `experiment_history`, `runs` and local robot settings.
2. Run `git status`. Copy any modified tracked files, such as
   `src/protocols/generated/*_latest.py` or edited YAML; they may record what ran. Then
   restore them, because a pull aborts on local changes to files it updates.
3. Compare hashes of local `visualization/*.jpg` and any files already in `generated/`.
   Git silently overwrites ignored files that a pull now tracks.
4. Record settings using the incoming tool:

   ```powershell
   New-Item -ItemType Directory -Force C:\private-backup
   git fetch origin
   git archive origin/01_paper docs/recovery -o C:\private-backup\recovery.zip
   Expand-Archive C:\private-backup\recovery.zip C:\private-backup\recovery
   python -B C:\private-backup\recovery\docs\recovery\settings_evidence.py collect --role WORK --root (Get-Location).Path --output C:\private-backup\work-before.json
   ```

   Run these from the WORK checkout folder.

After pulling, follow [WORK preservation](../recovery/work_preservation.md): compare
settings, then run `python scripts/check_ot2.py --config configs/checks/ot2.yaml --check`,
and confirm the pinned simulator is present if you use it.
