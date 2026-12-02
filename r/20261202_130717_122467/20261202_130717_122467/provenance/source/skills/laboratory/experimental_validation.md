# Experimental validation

**Name:** experimental-validation

## Purpose and applicability
Check a proposed experiment against the scientist's actual request and the configured instrument before execution, independently of whether its representation compiles.

## Required information
The scientist's request, complete proposed plan, deterministic calculation results, resolved configuration and instrument constraints. No hidden evaluation fixture or expected-result file is available through this skill.

## Scientific principles
Scientific correctness means agreement with the requested experiment. Executable correctness means compatibility with the compiler/instrument. Successful compilation or simulation alone does not establish correct scientific interpretation.

## Procedural guidance
Compare sample count, factors, preparation volumes, stock/diluent totals, dilution wells, paper mappings, droplet volumes, drops per position, independence and replicates directly with the request. Inspect theoretical and implemented stock/diluent volumes and documented rounding. Call validate_current_configuration and compare its resolved experiment with those requested associations. Correct discrepancies through the ordinary plan interface before generating a protocol. After generation and simulation, report actual evidence rather than intended actions.

## Relevant tools and dependencies
calculate_dilution_volumes; set_experiment_plan; validate_current_configuration; generate_protocol; simulate_protocol. Compose with the skills relevant to the requested scientific operations.

## Constraints and error handling
Do not access an independent evaluator, silently replace the plan with a hidden answer, infer correctness from a familiar startup recipe or claim physical completion. If a required capability or parameter is absent, explain the unresolved stage accurately. Validation failures are feedback to inspect and correct, not permission to bypass constraints.
