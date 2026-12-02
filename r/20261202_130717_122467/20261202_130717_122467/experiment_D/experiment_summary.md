# Experiment D

Prospective autonomous LLM collection; see actual saved sessions

## Session results

| condition | trial_id | session_id | part | primary_outcome | scientific_correctness | first_plan_outcome | first_attempt_accuracy | decision_coverage | llm_invocations | total_tokens | wall_clock_seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01_control | 20261202_130717_122467-c1ee0426/D/01_control/trial_001 | 08eb57b810ed4a7ba96280bb70494be6 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 1.0000 | 5 | 18617 | 13.1336 |
| 01_control | 20261202_130717_122467-c1ee0426/D/01_control/trial_001 | 7121a536c197462293066c75dc099432 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 46491 | 17.0043 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/D/02_without_schema/trial_001 | b2902bb4121b47fb9efbe3edef681136 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 1.0000 | 5 | 11903 | 14.2792 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/D/02_without_schema/trial_001 | 6121d52b8d6e46cb97eb3258f6f75c59 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 35579 | 16.7359 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/D/03_without_skills/trial_001 | c49a91275c674da4ab1588900eafa3ea | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 1.0000 | 5 | 16340 | 18.9302 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/D/03_without_skills/trial_001 | 4781a0fdb6b14434b915ca1744e07b74 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 44121 | 21.3652 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/D/04_without_tools/trial_001 | d037187320a84578b073a0452062aa67 | 1 | FAIL | UNAVAILABLE | FIRST PLAN CORRECT | 1.0000 | 0.1250 | 3 | 9975 | 10.4263 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/D/04_without_tools/trial_001 | 45ea3e16e76a4261bc24a4dc8b96b956 | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.1000 | 2 | 5840 | 6.9635 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/D/05_without_memory/trial_001 | 7acaf2014ab349f9a404c341fcef3686 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 0.8750 | 5 | 20033 | 22.7158 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/D/05_without_memory/trial_001 | ac86178b81144053a5846c1bb968a75c | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0000 | 2 | 6435 | 8.8001 |
