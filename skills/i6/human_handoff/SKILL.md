---
name: human_handoff
description: Hand a physical task to a human (simulated operator in I6-D) with a HumanTask, pause and persist the workflow, validate the returned HumanTaskResult, then proceed, rescale, ask again or abort.
domain: i6_variants
scopes: [purification]
---

# Human hand-off

## HumanTask (what you write)
- `task_id`, `variant`, `stage`
- `instructions_markdown`: a numbered, plain-language procedure a real researcher could follow, including where to
  collect each sample, the spin/wash/resuspend recipe, and where to return the product.
- `samples[]`: labware, well, volume_uL, contents (use the ledger's actual locations and volumes).
- `procedure_params`: the purification recipe (rpm, minutes per spin, cycles, medium, resuspension target, rotor).
- `safety_notes[]`: include the deck safety notes that apply.
- `required_return_fields[]`: what the human must send back.
The tool builds the task from the purification plan and the ledger; review it.

## While waiting
The workflow is paused and its state (ledger, labware contents, clock, segment status) is persisted to disk.
Segment 2 resumes only after you accept a valid result.

## HumanTaskResult (what comes back)
`task_id`, `status` (completed / partial / failed), `performed_by: simulated_operator`, simulated start and finish
times, `recovered[]` (labware, well, volume_uL), `deviations[]`, `notes`.

## Validate before you resume
1. Every required field is present and the task_id matches.
2. Status is completed. Partial or failed work is not accepted as-is.
3. Recovered entries match the expected return locations and sample IDs.
4. Volumes are plausible (not above the target, not far below it).
Then decide and record the reason:
- `proceed`: valid result, recovered volume is enough for the planned coating.
- `rescale`: valid result but less volume than planned; re-plan coating for the recovered volume.
- `ask_again`: missing fields, partial or failed status, or mismatched locations; re-issue the task.
- `abort`: the workflow cannot continue safely.
The operator's numbers come from a seeded model (simulation assumption); they are not measurements.
