# Experiment E

Prospective autonomous LLM collection; see actual saved sessions

## Session results

| condition | trial_id | session_id | part | primary_outcome | scientific_correctness | first_plan_outcome | first_attempt_accuracy | decision_coverage | llm_invocations | total_tokens | wall_clock_seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01_control | 20261202_130717_122467-c1ee0426/E/01_control/trial_001 | f2a7aa901705452bbafa9224390bc415 | 1 | PASS | True | FIRST PLAN CORRECT | 0.7778 | 1.0000 | 6 | 27633 | 16.9136 |
| 01_control | 20261202_130717_122467-c1ee0426/E/01_control/trial_001 | a3c3697b578249f7ae881d491ed814a8 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 46219 | 15.0090 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/E/02_without_schema/trial_001 | 031faf8936984cb0af5dab683b6da4e8 | 1 | PASS | True | FIRST PLAN NOT CORRECT, SUBSEQUENTLY CORRECTED | 1.0000 | 1.0000 | 10 | 46077 | 29.0289 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/E/02_without_schema/trial_001 | fd845d0f78c74c43a9b9121a8124c646 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 36060 | 15.5521 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/E/03_without_skills/trial_001 | de801cb5698b4169bf622240d9a2c0c9 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 1.0000 | 6 | 25693 | 23.1392 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/E/03_without_skills/trial_001 | 5b78048aae4c418faafa6fa8ff7e912a | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 8 | 52550 | 26.1149 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/E/04_without_tools/trial_001 | d1869133b398454997beba17e3fb7061 | 1 | FAIL | UNAVAILABLE | FIRST PLAN CORRECT | 1.0000 | 0.6667 | 3 | 19242 | 13.2374 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/E/04_without_tools/trial_001 | 303a42906338428bab361c4e40fbdef8 | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0500 | 2 | 5840 | 7.3289 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/E/05_without_memory/trial_001 | b62fe97e0e7d43b5a7a986632610f1d8 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 0.9444 | 6 | 27712 | 24.0865 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/E/05_without_memory/trial_001 | e8f31e1cb3394fde94b248d4adc7fb2b | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0000 | 2 | 6435 | 8.8324 |
