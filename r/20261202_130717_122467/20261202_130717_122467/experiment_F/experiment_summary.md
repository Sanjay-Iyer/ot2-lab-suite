# Experiment F

Prospective autonomous LLM collection; see actual saved sessions

## Session results

| condition | trial_id | session_id | part | primary_outcome | scientific_correctness | first_plan_outcome | first_attempt_accuracy | decision_coverage | llm_invocations | total_tokens | wall_clock_seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01_control | 20261202_130717_122467-c1ee0426/F/01_control/trial_001 | 79067570361b45ed8b0a96ec0ca0f1b7 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 1.0000 | 6 | 27617 | 18.0178 |
| 01_control | 20261202_130717_122467-c1ee0426/F/01_control/trial_001 | 16ef465d9afe45e49ed6fa27bde58553 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 47677 | 15.9536 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/F/02_without_schema/trial_001 | 76a5747d6b3d4ca19383b44d374e46d6 | 1 | PASS | True | FIRST PLAN NOT CORRECT, SUBSEQUENTLY CORRECTED | 0.9474 | 1.0000 | 11 | 115975 | 46.6386 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/F/02_without_schema/trial_001 | 565f2a1056804ab6bbe5e85dd8ce68aa | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 36641 | 14.9359 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/F/03_without_skills/trial_001 | b2b4e8c98cca4cb892195ad6e314bfbd | 1 | PASS | True | FIRST PLAN CORRECT | 0.7895 | 1.0000 | 6 | 25555 | 22.4780 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/F/03_without_skills/trial_001 | 2509c0452b2042698739c2a8dfbecfec | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 45355 | 22.9374 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/F/04_without_tools/trial_001 | 867d65d8c0a24c8aac79e74f01a007ef | 1 | FAIL | True | FIRST PLAN CORRECT | 1.0000 | 0.6842 | 3 | 12692 | 15.5674 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/F/04_without_tools/trial_001 | 2b87b444879d4f6eb19c3791e8f5b65b | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0476 | 2 | 5840 | 6.6065 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/F/05_without_memory/trial_001 | c84fe1f206fe484c8d2cc7ab11ed4a88 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 0.9474 | 5 | 23011 | 25.4243 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/F/05_without_memory/trial_001 | 0cfb4cca0841426b9c0094f30342d90b | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0000 | 2 | 6435 | 8.8380 |
