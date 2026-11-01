# Archive

Historical material kept for reference. It does not describe the current
implementation, and archived programs are not recommended operating commands.

| Location | Contents |
| --- | --- |
| `documentation/superseded/` | Guides replaced by the current README, commands and architecture documents, including `ACTIVE_WORKFLOWS.md` |
| `documentation/plans_and_audits/` | Completed plans, proposals and audit reports |
| `documentation/architecture/` | Stage design records for the optional printing engine |
| `documentation/reviews/` | The earlier redesign plan, Task 0.x records and baseline test evidence. Its patches were never activated and its unfinished tasks did not pass |
| `documentation/*.before-agent-reorganization.md` | The former documentation index and agent overview |
| `legacy_agents/` | Four dated agent and stress-test programs from `src/agents/archive/` |
| `legacy_scripts/` | `audit_paths.py`, which targets paths the project no longer uses |
| `agent_nanodrop_strict_rules_20260929/` | Earlier NanoDrop strict-rules snapshot |
| Other folders | Earlier printing-workflow archive; see `ARCHIVE_MANIFEST.md` |

Links inside archived documents can point to their former locations. The test baseline
that later runs compare with is `documentation/reviews/task-0.4/evidence/full_r2/`.

Generated protocols, removed harnesses and pre-cleanup snapshots are outside the
repository, in the private archive described in
[the cleanup record](../docs/cleanup/README.md). Old protocol families that the registry
still uses are under `src/protocols/printing/legacy/`, not here.
