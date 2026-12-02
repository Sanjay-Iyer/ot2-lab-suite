# Experiment B

Prospective autonomous LLM collection; see actual saved sessions

## Session results

| condition | trial_id | session_id | part | primary_outcome | scientific_correctness | first_plan_outcome | first_attempt_accuracy | decision_coverage | llm_invocations | total_tokens | wall_clock_seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01_control | 20261202_130717_122467-c1ee0426/B/01_control/trial_001 | 74f5c8714f714a1eb22b3596bd87c31d | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 1.0000 | 6 | 24609 | 25.0270 |
| 01_control | 20261202_130717_122467-c1ee0426/B/01_control/trial_001 | 22ae701d7d5c4a62a49d96bbb4180fd2 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 46902 | 22.3124 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/B/02_without_schema/trial_001 | d1c42fe38f8f4747bd79d4657f08f0b6 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 1.0000 | 7 | 37492 | 17.1212 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/B/02_without_schema/trial_001 | 907286b0dc22482c87aed1f1e248f3c8 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 34781 | 15.4196 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/B/03_without_skills/trial_001 | 1f02572e7f67440c8d22c3dceb900aef | 1 | PASS | True | FIRST PLAN CORRECT | 0.7778 | 1.0000 | 6 | 22053 | 12.9735 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/B/03_without_skills/trial_001 | f58b9001f8c448debf6c0b5c4612f3f2 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 43976 | 21.8086 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/B/04_without_tools/trial_001 | 9ce5375a1621490baf6c38aee56f791e | 1 | FAIL | UNAVAILABLE | FIRST PLAN CORRECT | 1.0000 | 0.6667 | 4 | 23507 | 12.4814 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/B/04_without_tools/trial_001 | e8c8078112fb470fa25ba201d7981791 | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0500 | 2 | 5840 | 6.7241 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/B/05_without_memory/trial_001 | 8fcbd612bc764594b6442dc7429e03d3 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 0.9444 | 5 | 19598 | 20.0427 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/B/05_without_memory/trial_001 | ae39c8d31d554431ad02fe9fe19b50d9 | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0000 | 2 | 6435 | 8.0891 |
