# V4 LLM diagnostics

`--debug-llm` enables sanitized diagnostic files without changing experimental
messages, tools, generation settings, retries, evaluation or control gates.
HOME verification uses mocks only. Run actual Vertex requests on WORK.

## Capture boundaries

The WORK versions inspected were `langchain-google-vertexai 3.2.4` and
`google-cloud-aiplatform 1.157.0`; matching wheels were inspected without installing
them on HOME. The synchronous ChatVertexAI path serializes a GenerateContentRequest,
calls the GAPIC prediction client, then converts candidates into a ChatResult and
AIMessage. Diagnostics observe each of these stages.

- **REST:** captures the actual prepared request and HTTP response in the existing
  AuthorizedSession `send` call, before GAPIC parses the response into protobuf.
  Includes endpoint, sanitized headers/body, status, candidate contents, prompt
  feedback, safety/block information, finish reasons, response IDs and usage.
- **gRPC:** captures the transport's decoded protobuf response before LangChain
  conversion. Encrypted wire bytes and unary status/trailers are not exposed by
  this observational hook; those fields are explicitly unavailable.
- **SDK and LangChain:** records the SDK response, candidate conversion result,
  ChatResult, converted AIMessage and persistent-IPC reconstruction.
- **Application:** records extracted text/tool calls, invalid calls, classifications,
  final-output parsing failures, tool results and exceptions with sanitized stacks.
- **Streaming:** observes lazily consumed REST chunks and their final assembled
  body, plus SDK/gRPC chunks and the assembled LangChain result. It never prefetches.
  Fragment payloads are withheld until assembly to prevent split-secret leakage.
  The runner uses synchronous calls; async clients are not instrumented.

Request IDs connect logs across the worker and persistent broker. Retried inputs
have separate IDs linked to the original request, input/provider fingerprints,
retry reasons and observed timing. No additional countTokens/model calls are made.
Missing values/defaults stay unavailable. Logging failures produce a warning and
do not replace the original result or exception.

## WORK commands

```powershell
Set-Location C:\code\opentrons_home\ot2-lab-suite
git switch 01_paper
git pull --ff-only origin 01_paper
conda activate llm
$env:LLM_PROVIDER = "vertexai"

# Carbon control followed by ablations if its control passes:
python scripts\experiments\run_synthesis_ablation_v4_models.py --models carbon --trials 1 --debug-llm --output-root C:\01_agents

# Carbon control only, preserving the sweep's generation/retry settings:
python scripts\experiments\run_synthesis_ablation_v4.py --profile configs/work/agent.yaml --experiments D --model carbon --location us --conditions 01_control --trials 1 --temperature 0 --max-turns 48 --max-retries 3 --request-interval 0 --llm-timeout 180 --initialization-timeout 300 --execution-mode persistent --debug-llm --output C:\01_agents\synthesis_v4_carbon_debug
```

Existing Vertex project and ADC configuration are retained. Opentrons remains
simulation-only. For other models use the same debug flag with the existing model
runner; no model-specific logging or generation exception is added.

## Output

Under each timestamped collection:

```text
startup/debug/                              # Existing readiness request
experiment_D/<condition>/trial_001/
  part1_initial_experiment/debug/
  part2_recalled_experiment/debug/
  debug/session_transition.json
  debug/request_comparison.json
  debug/diagnostic_report.md
```

Each session debug directory contains `environment.json`,
`session_initialization.json`, `llm_requests.jsonl`, `vertex_raw_responses.jsonl`,
`sdk_responses.jsonl`, `langchain_responses.jsonl`, `response_processing.jsonl`,
`tool_calls.jsonl`, `retry_events.jsonl`, `exceptions.jsonl`, `memory_events.jsonl`,
`diagnostic_summary.json` and a concise `diagnostic_report.md`.

Start with `diagnostic_summary.json` and follow the request ID into the raw response
and processing logs. Empty text with valid function calls is not classified as an
empty application response. A recorded block/limit/conversion failure is kept
separate from an unknown cause; no outage or safety reason is inferred from
missing metadata. A readable response can still fail the existing final schema.

Transition reports verify saved configuration/artifact hashes and record consumable
state without adding that information to Part 2's context. Memory-operation records
distinguish unavailable/not invoked, failed, retrieved and restored states. The
readable V3/V4 memory summary now counts actual reactions, prepared wells and print
positions; the stored configuration and memory architecture are unchanged.

Part-2-only replay is deferred: safely forking its verified memory/artifact paths
and consumable ledger needs separate handling. Run the control-only command for
the next diagnostic. Original runs, records and ledgers are never rewritten.

Debug artifacts remain outside Git under the existing ignored result roots.
Requests may contain complete scientific conversations and tool results; credentials,
authorization/cookies/API keys and authentication material are redacted.
