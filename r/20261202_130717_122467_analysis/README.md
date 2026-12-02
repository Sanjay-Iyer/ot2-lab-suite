# Initial ablation analysis

Start with [the summary report](reports/INITIAL_ANALYSIS.md), [independent review](reports/INDEPENDENT_REVIEW.md),
[methodology](reports/METHODOLOGY.md), [component failures](reports/COMPONENT_FAILURE_ANALYSIS.md) and
[performance](reports/PERFORMANCE_ANALYSIS.md). Raw evidence is read-only; output is this separate analysis directory.

## Reproduce the core datasets, eleven plots and summary

```powershell
Set-Location 'C:\code\opentrons_home\ot2-lab-suite'
conda activate ai
python 'r/20261202_130717_122467_analysis/scripts/run_analysis.py' --input 'r/20261202_130717_122467' --output 'r/20261202_130717_122467_analysis'
```

Dependencies: Python3.10+, numpy, matplotlib, PyYAML. No model credentials, robot, simulation execution or network
is needed. Existing output files are deterministically regenerated; original source files are never modified.
The baseline hash inventory is checked before processing and again at completion. Choose a different output directory
to make a fresh copy, outside the original source directory. `--no-plots` regenerates data/report without rendering.

To also rebuild the methodology and detailed numeric/component audits, run these before the core command above:

```powershell
python 'r/20261202_130717_122467_analysis/scripts/reconstruct_methodology.py' --input 'r/20261202_130717_122467' --output 'r/20261202_130717_122467_analysis'
python 'r/20261202_130717_122467_analysis/scripts/analyze_performance.py' --input 'r/20261202_130717_122467' --output 'r/20261202_130717_122467_analysis/data'
python 'r/20261202_130717_122467_analysis/scripts/component_failure_audit.py' --collection 'r/20261202_130717_122467/20261202_130717_122467' --output 'r/20261202_130717_122467_analysis'
```

For a new output directory, change every `--output` consistently (the performance command targets its `data` subfolder).
Keep these scripts and `schema_c_parser/` together. The contributor scripts read existing parser evidence, never rerun an
experiment. The performance and independent-review prose documents are curated records of this original analysis;
their numerical evidence is reproducible, but visual review is a separately documented human/model inspection.
The root summary and plots use only source records and static, reviewed interpretations. See [dictionary](reports/DATA_DICTIONARY.md).

## Contents

- `data/`: outcomes, design, raw request/tool/memory/event extracts, usage, timing, descriptive/paired comparisons,
  inventory/hash checks, contributor audits and verification JSON.
- `plots/`: eleven PNGs and SVGs, eleven source CSVs and captions.
- `scripts/`: reproducible Python extraction/plotting/reporting plus the frozen schema-C parser reproduction.
- `reports/`: concise interpretation and specialist/independent audits.

Principal limitations: one trial per task-condition, different tasks, fixed run order, simulation-only results,
schema/parser confound, no control skill retrieval, unrecorded SDK warning text/effective parent timeout.
No new LLM trials or physical operations were conducted for this analysis.
