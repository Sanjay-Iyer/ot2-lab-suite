# Vertex capacity findings and WORK checks

Investigation date: 2026-12-02. Configured WORK project: `afrl-il4-rch-polymer-lltl`; model:
`gemini-2.5-flash`; endpoint region: `us-central1`; existing ADC/REST authentication. No project settings,
credentials, IAM roles, APIs, network controls or experimental results were changed by this investigation.
No new live Cloud requests were made from HOME.

## Evidence and uncertainty

Google lists Gemini 2.5 Flash as eligible for Standard PayGo. Shared capacity can produce contention, latency and
429s. Published organization tier thresholds apply to the global endpoint and are not guarantees for this regional
project. Eligibility does not establish this project's tier or whether it purchased Provisioned Throughput.
[Standard PayGo](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/standard-paygo).

| Metric | Documented limit relevant here | Verified project limit | Empirically tested capacity |
|---|---|---|---|
| Requests/minute | No guaranteed fixed RPM inferred from shared-capacity eligibility | Unknown | User reports 27/27 successful calls over approximately 37s; about 44 RPM averaged over that short combined sample |
| Requests/hour | No separately established fixed hourly allowance | Unknown | Not tested for one hour |
| Requests/day | No separately established fixed daily allowance | Unknown | 13 historical successes do not establish a daily cap or absence of one |
| Input/output tokens/minute | Shared capacity; tier thresholds are not a regional guarantee | Unknown | User reports about 80,000 tokens/37s, approximately 130K TPM; input/output split not supplied |
| Tokens/day | No separately established fixed daily allowance | Unknown | Not tested |
| Concurrent requests | No applicable ceiling verified for these synchronous text calls | Unknown | Sequential calls only: concurrency 1, not a ceiling |

The reported benchmark had median latency 1.11s, p95 2.59s, input contexts up to 8,866 tokens/call and no observed
429/DNS/timeout failures. This supports reducing precautionary spacing for comparable sequential workloads.
It does not prove unrestricted or sustained throughput, absence of intermittent failures, or causation for every
previous hang. The reported 137s cold and 11s warm imports are separate from model response latency.

Provisioned Throughput reserves capacity; an observed `request_type=dedicated` metric can identify dedicated traffic.
Shared traffic does not prove that the organization has no PT reservation. Consumption option, organization spending
tier, project quota overrides, billing restrictions and corporate policies remain unverified without accessible
metadata. Do not apply batch-inference, Live API, evaluation-service or other-model quotas to these calls.
[Quota scope](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/quotas),
[429 interpretation and backoff](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/provisioned-throughput/error-code-429).

## Read-only WORK metadata check

```powershell
Set-Location 'C:\Code\opentrons_home\versions\git\ot2-lab-suite'
conda activate LLM
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
python scripts/maintenance/check_llm_quotas.py --provider vertexai --extended --summary --timeout 10 --output "C:\01_agents\quota_checks\$stamp.json"
```

This makes no generation requests. It retains the existing ADC/model countTokens check, Service Usage quotas and
historical service request counts. `--extended` also reads Cloud Quotas `quotaInfos`, model/region-specific invocation
and token metrics for 1h/24h, and quota-exceeded telemetry. Pagination is bounded and partial results are marked.
An absent metric is unknown, not fabricated zero. Service-wide counts can include countTokens and metadata calls.

Cloud Quotas requires the project number and `cloudquotas.quotas.get`; it can be inaccessible independently of
generation. Candidate quota rows retain their units, dimensions and applicable locations for review; they are not
automatically assigned to this model. Structured Google error reasons distinguish `SERVICE_DISABLED` from explicit
permission denial; generic HTTP 403 remains unresolved. Missing metadata never gates the ablation runner.
[Cloud Quotas list API](https://docs.cloud.google.com/docs/quotas/reference/rest/v1/projects.locations.services.quotaInfos/list),
[Monitoring metrics](https://docs.cloud.google.com/monitoring/api/metrics_gcp_a_b).

## Bounded empirical sample

Review a plan without network traffic:

```powershell
python scripts/maintenance/test_vertex_rate_limits.py --model gemini-2.5-flash --dry-run
```

Authorize one bounded, sequential schedule of tiny billable generations:

```powershell
python scripts/maintenance/test_vertex_rate_limits.py --model gemini-2.5-flash --rates 3 5 10 20 30 60 --seconds-per-rate 60 --max-requests 150 --max-tokens 6000 --max-output-tokens 16 --confirm-live
```

The default six windows take approximately six minutes plus setup/call overrun. A short screen can use
`--seconds-per-rate 20 --max-requests 50 --max-tokens 2000`; it is not a sustained-load result. Each call reserves
the server-counted prompt tokens plus the maximum output allowance before submission, including failed/unknown
attempts. One auxiliary countTokens request is separate from the generation-count cap. No retries or catch-up
bursts occur; any 429 stops escalation. Other provider/network failures also stop. Achieved rates can be lower than
targets when model latency is longer than the requested interval. No concurrent capacity is tested.

Results: `C:\01_agents\vertex_capacity\TIMESTAMP\SUMMARY.md`, `summary.json`, `requests.csv`, `plan.json`, and
`worker/events.jsonl`, `stages.json`, `token_budget.json`, `stop.json`; exceptions and diagnostics are retained there.
Raw HTTP response codes, retry hints and per-call usage are recorded. Optional `--input-usd-per-million` and
`--output-usd-per-million` produce a user-priced estimate; without known prices, costs remain null. Unknown billing
for failed calls, discounts/caching and metadata charges are not invented.

## Recommended experiment settings

These are operating choices, not proven safe ceilings. Keep one collection sequential and avoid competing jobs.
All use the persistent runtime and the existing bounded infrastructure recovery policy.

```powershell
$runArgs = @('--study','modular','--experiments','all','--profile','configs/work/agent.yaml','--output','C:\01_agents','--model','gemini-2.5-flash','--conditions','all','--allow-ablations','--trials','1','--temperature','0','--max-turns','20','--max-retries','3','--llm-timeout','180')
# Conservative: at most 12 starts/minute before processing/latency.
python scripts/experiments/run_standardized_ablation.py @runArgs --request-interval 5
# Balanced: at most 30 starts/minute before processing/latency.
python scripts/experiments/run_standardized_ablation.py @runArgs --request-interval 2
# Fastest sequential setting, now the WORK default: no deliberate pacing.
python scripts/experiments/run_standardized_ablation.py @runArgs --request-interval 0
```

Transient errors retain bounded 30/60/60-second backoff; permanent authentication/daily-quota rejection is not
repeated. Explicit CLI pacing remains available. A zero interval removes artificial waiting, not model/tool latency.
No sustained frequency can be guaranteed from the supplied short sample.

Estimated request-loop durations below assume every call takes 1.11s, no tool work/retries and minimum **start-to-start**
spacing: `(N-1) × max(interval,1.11) + 1.11`. They exclude startup, simulations and reporting and are not measurements.

| Calls | Old 25s spacing | Conservative 5s | Balanced 2s | Zero spacing |
|---|---|---|---|---|
| 100 | 41m16s | 8m16s | 3m19s | 1m51s |
| 500 | 3h27m56s | 41m36s | 16m39s | 9m15s |
| 1,000 | 6h56m16s | 1h23m16s | 33m19s | 18m30s |

The approximately 22.5× ideal request-loop ratio at 25s versus 1.11s is not an end-to-end experiment speedup.
See [persistent execution and transfer commands](PERSISTENT_ABLATION_RUNTIME.md) for initialization, isolation,
offline validation and the WORK command.
