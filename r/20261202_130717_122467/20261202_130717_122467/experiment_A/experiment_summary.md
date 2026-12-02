# Experiment A

Prospective autonomous LLM collection; see actual saved sessions

## Session results

| condition | trial_id | session_id | part | primary_outcome | scientific_correctness | first_plan_outcome | first_attempt_accuracy | decision_coverage | llm_invocations | total_tokens | wall_clock_seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01_control | 20261202_130717_122467-c1ee0426/A/01_control/trial_001 | f19b68354c8845e28f9fbf50d988100e | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 1.0000 | 6 | 26594 | 20.9612 |
| 01_control | 20261202_130717_122467-c1ee0426/A/01_control/trial_001 | fe12d6e9ba3f4d7ead96b9591fa6b4b4 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 47233 | 28.5593 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/A/02_without_schema/trial_001 | 0e501ec186e742e38e7f0a4149718168 | 1 | PASS | True | NEVER PRODUCED AN ASSESSABLE CORRECT PLAN | 1.0000 | 1.0000 | 6 | 17788 | 16.3927 |
| 02_without_schema | 20261202_130717_122467-c1ee0426/A/02_without_schema/trial_001 | 52e484638dcc4940b2137b326d4b1995 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 36657 | 18.6479 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/A/03_without_skills/trial_001 | f18376ac41eb4c8ba75ac05304b6bca8 | 1 | PASS | True | FIRST PLAN CORRECT | 0.7778 | 1.0000 | 6 | 25822 | 17.0833 |
| 03_without_skills | 20261202_130717_122467-c1ee0426/A/03_without_skills/trial_001 | 624bb1ed97924cc18d74076107d18fb7 | 2 | PASS | True | NO ASSESSABLE PLAN | 1.0000 | 1.0000 | 7 | 44619 | 15.4791 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/A/04_without_tools/trial_001 | 2177933d2552459d9b7af70ab2874a39 | 1 | FAIL | UNAVAILABLE | FIRST PLAN CORRECT | 1.0000 | 0.6667 | 4 | 24458 | 12.5113 |
| 04_without_tools | 20261202_130717_122467-c1ee0426/A/04_without_tools/trial_001 | 170c1711773f494ea19593851131d0e7 | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0500 | 2 | 5840 | 6.5033 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/A/05_without_memory/trial_001 | 289930cbce21487bb4ad1adb42735ea8 | 1 | PASS | True | FIRST PLAN CORRECT | 1.0000 | 0.9444 | 5 | 22855 | 22.5661 |
| 05_without_memory | 20261202_130717_122467-c1ee0426/A/05_without_memory/trial_001 | 826c065251bd48ca85c9879681e79770 | 2 | FAIL | UNAVAILABLE | NO ASSESSABLE PLAN | UNAVAILABLE | 0.0000 | 2 | 6435 | 8.6132 |
