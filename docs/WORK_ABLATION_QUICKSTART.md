# WORK ablation quickstart

The maintained instructions are [the persistent runtime guide](ai_dye_demo/PERSISTENT_ABLATION_RUNTIME.md).
It includes transfer, the cached API 2.15 setting, initialization policy, logs and isolation evidence.

```powershell
Set-Location 'C:\Code\opentrons_home\versions\git\ot2-lab-suite'
conda activate LLM
python scripts/experiments/run_standardized_ablation.py --study modular --experiments all --profile configs/work/agent.yaml --output 'C:\01_agents' --model gemini-2.5-flash --allow-ablations --conditions all --trials 1 --temperature 0 --max-turns 20 --max-retries 3 --request-interval 0 --llm-timeout 180 --initialization-timeout 300
```

No confirmations are requested. Existing WORK Vertex/ADC authentication and the single LLM environment are retained.
