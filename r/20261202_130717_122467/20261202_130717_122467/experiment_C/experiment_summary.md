# Experiment C

Prospective autonomous LLM collection; see actual saved sessions

## Session results

| condition | trial_id | session_id | part | primary_outcome | scientific_correctness | first_plan_outcome | first_attempt_accuracy | decision_coverage | llm_invocations | total_tokens | wall_clock_seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01_control | 20261202_130717_122467-c1ee0426/C/01_control/trial_001 | fd2ea9b7cae74dc4bb976f2d685c58b7 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 1.0000 | 6 | 31107 | 19.5953 |
| 01_control | 20261202_130717_122467-c1ee0426/C/01_control/trial_001 | 4b6a56b5d53d446fb8fb6e2a193f444f | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 50200 | 17.4255 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/C/02_without_schema/trial_001 | 976aa8c800e84cb59db01b99d5cc2883 | 1 | FAIL | False | NEVER PRODUCED AN ASSESSABLE CORRECT PLAN | 0.7778 | 1.0000 | 6 | 20210 | 17.4652 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/C/02_without_schema/trial_001 | cfd7fb6c1ab14a41857b2219df211f79 | 2 | FAIL | False | NO ASSESSABLE PLAN | 0.5789 | 1.0000 | 7 | 37741 | 15.8719 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/C/03_without_skills/trial_001 | 876ebba97bd84153bfa7f3b521f3b193 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 1.0000 | 6 | 28756 | 22.3677 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/C/03_without_skills/trial_001 | 064ccee1a07e4801bd918552c2df91b7 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 46771 | 25.7823 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/C/04_without_tools/trial_001 | 156fe6b81e7640afbd31bae73a0f9957 | 1 | FAIL | UNAVAILABLE | FIRST PLAN CORRECT | 1.0000 | 0.6667 | 4 | 26340 | 14.8043 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/C/04_without_tools/trial_001 | 256022c142924cedb9e66af51c83151b | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0500 | 2 | 5840 | 6.8940 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/C/05_without_memory/trial_001 | e411fb61860744d6b88f627a7b313715 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 0.9444 | 5 | 24908 | 26.8933 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/C/05_without_memory/trial_001 | 2f8433d851604211b507879971de4847 | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0000 | 2 | 6435 | 7.6269 |
