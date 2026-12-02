# Fast WORK Vertex call diagnostic

Use `scripts/maintenance/probe_vertex_calls.py` to isolate LLM connectivity and latency from the ablation's agents,
experiments, simulations, memory and intentional 25-second pacing. Use WORK's existing **LLM** environment and
Vertex/ADC setup. No installation, credential changes, Service Usage API or `gcloud.CMD` token command is needed.
The configured project and region are retained; there is no global-endpoint fallback, TLS bypass or network change.

## Run the short test

```powershell
Set-Location 'C:\Code\opentrons_home\versions\git\ot2-lab-suite'
conda activate LLM
python scripts/maintenance/probe_vertex_calls.py --model gemini-2.5-flash --mode both --requests 2 --interval 0 --timeout 30
```

This plans **four tiny generation calls**: two direct Vertex REST requests followed by two requests through the exact
`Config.get_llm(temperature=0, max_retries=0)` factory used by the ablation harness. Each backend reuses its client for
its two calls, exposing cold/warm timing. These are ordinary billable generations. No laboratory tool or robot is used.

There are no scripted model retries or ablation pacing delays. `--timeout 30` is a **per-stage wall-clock limit**, not
a whole-command promise. The parent process stops a worker stalled in credential loading, authorization, client
initialization or model invocation even if the SDK ignores its own timeout field. Shutdown also has a bound. Network
checks have a separate 20-second budget; failure diagnostics have a separate bound. Progress is shown every five
seconds while a call is pending. A timed-out request may still have run at the provider; it is not automatically repeated.
On timeout, only the probe's owned worker process tree is stopped, including any stalled helper it started.

ADC loading can call `gcloud config get project` in some `google-auth` versions when the ADC file has no project ID.
The probe records that existing lookup as `gcloud_project_lookup` without changing its result or credentials. This
is a possible explanation for a credential-loading stall, not a confirmed cause on WORK. The hard deadline also
contains this lookup. A working ADC token does not establish that every fresh credential/client initialization is fast.

## Compare the likely causes

DNS/TCP/HTTPS/ADC only, **zero model generations**:

```powershell
python scripts/maintenance/probe_vertex_calls.py --network-only
```

Fresh Python/ADC/client for each call, to investigate fresh-session failures:

```powershell
python scripts/maintenance/probe_vertex_calls.py --model gemini-2.5-flash --mode both --requests 2 --fresh-process --interval 0 --timeout 30
```

More representative input size and a harmless native tool schema, without any agent loop/tool execution:

```powershell
python scripts/maintenance/probe_vertex_calls.py --model gemini-2.5-flash --mode adapter --requests 2 --tool-call --input-chars 20000 --max-output-tokens 2048 --timeout 60
```

To compare SDK transports, use `--mode adapter --transport rest`, then `--mode adapter --transport grpc`. This override
is limited to the diagnostic worker and does not edit `.env`. Keep the configured region and corporate controls.
Use `--interval 5` for a spaced comparison, with all other test settings unchanged. Requests are sequential, not a
high-throughput burst test. The request count is capped at ten per backend.

## What is logged

Default output: **`C:\01_agents\llm_diagnostics\TIMESTAMP`**, printed in the terminal. Override with `--output PATH`.

- `SUMMARY.md`, `summary.json`: measured timings, failures, interpretation and empty-response warnings.
- `requests.csv`: completed/failed requests, observed HTTP status (REST), duration, ADC authorization time, finish
  reason and provider usage. The adapter's HTTP status is **unknown** unless the SDK exposes it in an exception.
- `environment.json`: Python, package versions, configured model/region/transport, output/input limits and retry policy.
- `network_preflight.json`: Windows/Python DNS, configured DNS servers, active adapters, TCP 443, verified HTTPS,
  sanitized proxy configuration and ADC refresh status for OAuth and the configured Vertex endpoint.
- `rest_01\` / `adapter_01\`: `events.jsonl`, `console.txt`, current `stage.json`, `results.json`, settings in `spec.json`,
  sanitized worker stdout/stderr, and `failure.json` or `hard_timeout.json` when applicable.
- Failure `network_diagnostics.jsonl` / `.txt`: original exception chain, diagnostic interpretation, in-process versus
  fresh-process DNS evidence, exact timestamps and check durations. Permanent authentication/daily-quota failures
  stop further backend jobs. A generic 429 is not automatically classified as daily exhaustion.

Access tokens, credentials, HTTP authorization headers, private keys and proxy passwords are not written. HTTP wire
debugging is not enabled. Complete exception chains/tracebacks are sanitized without recording traceback locals.
The prompt contains only synthetic padding and a request for OK/a dummy tool call, not experimental data.

## Reading the result

| Observation | Supported next step |
|---|---|
| DNS/ADC fails or is slow | Inspect host-specific DNS, OAuth and credential stages. Increasing a model request interval does not repair a resolver failure. |
| REST is quick; adapter stalls | Compare adapter transport, endpoint, timeout fields, initialization and SDK versions. This demonstrates a stack difference, not one proven root cause. |
| Both are quick | Investigate ablation pacing, growing context/token counts, tool execution, local simulation and recovery loops. Tiny calls do not rule out larger-workload/provider failures. |
| Fresh-process tests fail but reused clients work | Inspect fresh credential/client initialization and process-specific resolver evidence. |
| `gcloud_project_lookup` stalls | ADC attempted SDK project discovery through the CLI. Inspect the timeout and installed `google-auth` version; this is distinct from a model request. |
| 429 | Read the provider message: quota and shared-capacity exhaustion are different possibilities. |
| 503/504 | Investigate provider availability/deadlines together with measured client timing. |
| HTTP 200 but no visible answer/tool call | Inspect finish reason and usage. Output/thinking limits or response handling can cause repeated formatting recovery without a network failure. |
| Hard timeout | The named stage exceeded the limit. This alone does not identify a DNS, quota or provider cause. |

A few successful requests do not establish unrestricted throughput. Google documents shared-pool contention,
higher latency and 429s even below prioritized throughput thresholds. Its tier thresholds are not a guaranteed
regional project allowance. Service Usage metadata being unavailable does not prove unlimited quotas or the
administrator's intent. A working ADC is also independent of the active `gcloud auth login` account; an inactive
CLI account alone does not establish why `gcloud config list` timed out.

Sources: [Standard PayGo](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/standard-paygo),
[API errors](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/api-errors).

## Transfer this focused addition

HOME commands (no automatic commit/push):

```powershell
git add -- scripts/maintenance/probe_vertex_calls.py tests/test_probe_vertex_calls.py docs/ai_dye_demo/VERTEX_CALL_DIAGNOSTICS.md
git diff --cached --check
git commit --only -m 'Add bounded Vertex call timing and network diagnostic probe' -- scripts/maintenance/probe_vertex_calls.py tests/test_probe_vertex_calls.py docs/ai_dye_demo/VERTEX_CALL_DIAGNOSTICS.md
git push origin 01_paper
```

WORK, after pushing:

```powershell
git pull --ff-only origin 01_paper
```

Verified on HOME with **23 focused offline tests**. All network calls, credentials, model invocations and processes
were mocked; no live Vertex request or ablation experiment was run for this implementation. The tests exercise
redaction, original exception chains, HTTP errors, hard deadlines including shutdown, fresh-process pacing,
empty responses and permanent-failure stopping. Existing ablation implementation and authentication are unchanged.
