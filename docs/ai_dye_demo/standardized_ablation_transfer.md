The existing remote is `origin`, `git@github.com:Sanjay-Iyer/ot2-lab-suite.git`.
The current branch is `01_paper`. Existing commit `44df3a2` (`ablation experiments`,
2026-11-29 18:42:15 -05:00) already contains the runtime, procedures, schemas,
shared dependencies and tests. That commit appeared during this task; this agent
did not create it, stage it or push it. Collection-time source snapshots preserve
the exact code even where the original manifest records the preceding base commit.
The remaining proposed commit contains the post-collection 1.3.1 evaluator
correction, its regression tests and documentation. No branch or remote was
changed by this agent. The correction changes no scientific parameter, tool,
generation setting or original result.

### HOME: inspect, selectively stage, review, commit and push

Run these manually after reviewing this report:

```powershell
Set-Location -LiteralPath 'C:\code\opentrons_home\ot2-lab-suite' -ErrorAction Stop
git branch --show-current
git status --short
git remote -v
git diff --stat
git diff --cached --name-only
git ls-files --others --exclude-standard
if ((git branch --show-current).Trim() -ne '01_paper') {
    throw 'Review the current branch before continuing; expected 01_paper.'
}

$ablationPaths = @(
    'docs/ai_dye_demo/README.md'
    'docs/ai_dye_demo/standardized_ablation.md'
    'docs/ai_dye_demo/standardized_ablation_transfer.md'
    'src/agents/dye_demo/component_ablation/standardized.py'
    'src/agents/dye_demo/component_ablation/standardized_support.py'
    'tests/test_standardized_ablation.py'
)

git diff -- $ablationPaths
git ls-files --others --exclude-standard -- $ablationPaths
git add -- $ablationPaths
if ($LASTEXITCODE -ne 0) { throw 'Staging failed; review Git output.' }
git diff --cached --stat -- $ablationPaths
git diff --cached --check -- $ablationPaths
if ($LASTEXITCODE -ne 0) { throw 'Staged whitespace validation failed.' }
git diff --cached -- $ablationPaths
git status --short

# Review the preceding output before running the next two commands.
# Keep the working copies unchanged after staging/review.
git diff --quiet -- $ablationPaths
if ($LASTEXITCODE -ne 0) { throw 'A selected file changed since staging; review it again.' }
git commit --only -m "Correct reproduction reporting and document verified ablation transfer" -- $ablationPaths
if ($LASTEXITCODE -ne 0) { throw 'Commit failed; nothing will be pushed.' }
git push origin 01_paper
if ($LASTEXITCODE -ne 0) { throw 'Push failed; resolve Git output before pulling on WORK.' }
```

The already committed component directory includes shared dependencies:
`__init__.py`, `agent.py`, `plans.py`, `text_plan.py`, `evaluate.py`,
`experiments.py`, `report.py`, and the three standardized modules. The older
entry points, procedures and tests are already tracked in `44df3a2`. Existing
`configs/home/agent.yaml`, `configs/work/agent.yaml`, requirements and `src/core/config.py`
are tracked; no source dependency remains untracked. No new packages are required.

Do not stage `.env`, ADC/service-account credentials, `keys/`, `.venv/`, user
experiment histories or entire experimental-output directories with a blanket
`git add .`. Historical datasets are outside the documentation commit. New
standardized evidence is ignored and must be archived separately.

There were no staged changes at the latest inspection. The earlier staged
cleanup work is now part of existing commit `44df3a2`; these commands neither
discard it nor rewrite that commit. Recheck the displayed status before committing.

### WORK: pull into the existing repository and verify existing ADC

The WORK repository's local path cannot be verified from HOME. This copyable
sequence asks for that existing path rather than assuming HOME's directory:

```powershell
$workRepo = Read-Host 'Full path to the existing WORK ot2-lab-suite repository'
Set-Location -LiteralPath $workRepo -ErrorAction Stop
git branch --show-current
git status --short
if (git status --porcelain) {
    throw 'Review local WORK changes before switching or pulling; nothing has been stashed or discarded.'
}
git fetch origin
if ($LASTEXITCODE -ne 0) { throw 'Fetch failed; do not continue with stale references.' }
git switch 01_paper
if ($LASTEXITCODE -ne 0) { throw 'Branch switch failed.' }
git pull --ff-only origin 01_paper
if ($LASTEXITCODE -ne 0) { throw 'Pull failed; do not run stale WORK code.' }
conda activate llm
if (-not $?) { throw 'Could not activate the existing WORK llm environment.' }

# Verify the already configured ADC without printing an access token.
gcloud auth list --filter="status:ACTIVE" --format="value(account)"
gcloud auth application-default print-access-token | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Existing ADC verification failed; resolve it using the existing WORK authentication setup.' }
python -c "from src.core.config import Config; print(Config.describe_llm_auth())"
python -c "from src.core.config import Config; assert Config.get_llm_provider() == 'vertexai', 'WORK must use its existing Vertex AI configuration'; assert Config.get_google_cloud_project(), 'WORK project is missing'"
if ($LASTEXITCODE -ne 0) { throw 'Review existing WORK provider configuration before running the study.' }

# Use the model already selected in WORK's existing environment.
$workModel = (python -c "from src.core.config import Config; print(Config.get_gemini_model())").Trim()
if ($LASTEXITCODE -ne 0 -or -not $workModel) { throw 'Could not read the configured WORK model.' }
Write-Output "Configured WORK model: $workModel"
# If needed, select another model already available to the same WORK project:
# $workModel = 'YOUR-AVAILABLE-GEMINI-MODEL-ID'
```

WORK must retain its existing `LLM_PROVIDER=vertexai`, Google Cloud project and
location, and ADC. Do not copy HOME's `.env` or API key onto WORK. A configured
model name is not proof of project access: the following control is the actual
model/authentication smoke test. WORK authentication was not tested from HOME.

### WORK: control, complete study and future independent trials

```powershell
# One control, two fresh sessions; local simulation only.
python scripts/experiments/run_standardized_ablation.py --profile configs/work/agent.yaml --model $workModel --temperature 0 --llm-timeout 120 --request-interval 15
if ($LASTEXITCODE -ne 0) { throw 'Control did not pass; review its evidence before collecting ablations.' }
```

Review that control before starting the complete collection:

```powershell

# After reviewing the WORK control, one trial of each condition.
# This starts a NEW control first and stops before ablations if that control fails.
python scripts/experiments/run_standardized_ablation.py --profile configs/work/agent.yaml --model $workModel --temperature 0 --allow-ablations --conditions all --llm-timeout 120 --request-interval 15

# Locate the most recently created evidence directory.
$latestStudy = Get-ChildItem -LiteralPath ablation_results_standardized -Directory |
    Sort-Object Name -Descending | Select-Object -First 1
$latestStudy.FullName
Get-Content -LiteralPath (Join-Path $latestStudy.FullName 'ablation_summary.md')
Import-Csv -LiteralPath (Join-Path $latestStudy.FullName 'ablation_results.csv') | Format-Table -AutoSize
Get-Content -LiteralPath (Join-Path $latestStudy.FullName 'experiment_manifest.json')
```

Future collection only, after freezing the manuscript design: this is a separate
example of three independent trials per condition, not part of the preceding
single-trial workflow:

```powershell
python scripts/experiments/run_standardized_ablation.py --profile configs/work/agent.yaml --model $workModel --temperature 0 --allow-ablations --conditions all --trials 3 --llm-timeout 120 --request-interval 15
```

An all-condition run can exit 1 because an ablated task is incomplete or reporting
review is pending. Inspect the recorded outcomes; do not treat that exit alone as
a software crash or repeatedly rerun it to force success.

`--model <model-id>` is a process-local override; select only a model available
to the existing WORK project. `--temperature`, `--trials`, `--max-turns`,
`--max-retries`, `--request-interval` and `--llm-timeout` are supported. Keep them
fixed within a collection. `--simulator-python <existing-interpreter>` can select
WORK's existing API-2.15 simulator if automatic discovery fails. No physical
robot command is part of these instructions.

The runner generates the automated summary/CSV, not an automatically authored
`FINAL_ABLATION_REPORT.md` for each future collection. The comprehensive report
in this HOME package includes additional evidence review, annotations and
verification; future manuscript reports should apply the same review process
without launching extra LLM trials solely to write them.

### Archive experimental evidence separately

`ablation_results_standardized/` is ignored by Git. Preserve the entire timestamped
collection, including this report, verification records, source snapshots, memory,
independent evaluator outputs and excluded attempts. A portable evidence archive
can be created outside the repository without overwriting an existing archive:

```powershell
$evidenceFolder = Read-Host 'Full path to the reviewed timestamped collection'
$archivePath = Read-Host 'Full destination path for a NEW evidence ZIP outside the repository'
if (Test-Path -LiteralPath $archivePath) { throw 'Choose a new archive filename; existing evidence will not be overwritten.' }
Compress-Archive -LiteralPath $evidenceFolder -DestinationPath $archivePath
Get-FileHash -LiteralPath $archivePath -Algorithm SHA256
```

The implementation, schemas and procedure transfer through Git; historical and
new experimental evidence transfer through the separately reviewed archive.
Machine-local `session_spec.json` transport paths are provenance, not instructions
to overwrite WORK's environment. Running the portable parent runner creates new
WORK-local paths and isolated stores.
