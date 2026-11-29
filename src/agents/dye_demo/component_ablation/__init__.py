"""Component ablations of Agent NanoDrop (schema, skills, tools, memory) on the OT-2 digital twin.

    scripts/experiments/run_component_ablations.py      the command (simulation only; it has no physical mode)
      experiments.py   Experiments 4-7, paired conditions, manifest and resume, reference controls
      agent.py         the agent with four switchable components (prompt assembly, functions, the model loop)
      plans.py         reading a plan, the repo's proposal checks, compiler, v19 generator and local simulator
      text_plan.py     the deterministic reader for a plan written without a schema
      evaluate.py      the independent evaluator and the result folder
      report.py        ablation_summary.md and ablation_results.csv

Production code (DemoSession, the NiceGUI page, the terminal agent, protocols, configs) is only imported, never
changed. Results go to ablation_results_claude/.
"""
