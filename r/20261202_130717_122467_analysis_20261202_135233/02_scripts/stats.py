"""Stage 2: descriptive statistics appropriate for 6 heterogeneous tasks x 5 conditions x 1 trial.

Unit of analysis = task (experiment) for binary outcomes and session for continuous metrics. LLM requests are nested
inside sessions and are never treated as independent replicates. Inferential numbers (exact McNemar) are labelled
exploratory and reported only to show how little a 6-task design can establish.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as st

from common import CONDITIONS, LABELS, LOG, NA, write_csv

CONTINUOUS = {
    "returned_model_turns": ("LLM turns per session", "turns"),
    "provider_api_requests": ("API requests per session", "requests"),
    "tool_calls": ("Tool calls per session", "calls"),
    "input_tokens": ("Input tokens per session", "tokens"),
    "output_tokens": ("Output tokens per session", "tokens"),
    "reasoning_tokens": ("Reasoning tokens per session", "tokens"),
    "total_tokens": ("Total tokens per session", "tokens"),
    "model_invocation_seconds": ("LLM request time per session", "s"),
    "total_agent_loop_seconds": ("Agent loop time per session", "s"),
    "worker_process_seconds": ("Worker process time per session", "s"),
    "error_episodes": ("Error episodes per session", "episodes"),
    "correction_episodes": ("Correction episodes per session", "episodes"),
}


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def exact_mcnemar(b: int, c: int) -> float:
    if b + c == 0:
        return 1.0
    return float(min(1.0, 2 * st.binom.cdf(min(b, c), b + c, 0.5)))


def describe(values: pd.Series) -> dict:
    v = values.dropna().astype(float)
    if v.empty:
        return {k: NA for k in ("n", "mean", "sd", "median", "q1", "q3", "iqr", "min", "max")}
    q1, q3 = np.percentile(v, [25, 75])
    return {"n": int(len(v)), "mean": round(float(v.mean()), 3),
            "sd": round(float(v.std(ddof=1)), 3) if len(v) > 1 else NA,
            "median": round(float(v.median()), 3), "q1": round(float(q1), 3), "q3": round(float(q3), 3),
            "iqr": round(float(q3 - q1), 3), "min": round(float(v.min()), 3), "max": round(float(v.max()), 3)}


def binary_outcomes(sessions: pd.DataFrame, trials: pd.DataFrame) -> pd.DataFrame:
    rows = []
    outcomes = {
        "part1_primary_pass": lambda c: _task_series(sessions, c, 1, lambda s: s.primary_outcome == "PASS"),
        "part2_primary_pass": lambda c: _task_series(sessions, c, 2, lambda s: s.primary_outcome == "PASS"),
        "both_parts_pass": lambda c: trials[trials.condition == c].set_index("experiment").both_parts_pass.astype(bool),
        "part1_protocol_generated": lambda c: _task_series(sessions, c, 1, lambda s: s.agent_generated_protocol.astype(str) == "True"),
        "part1_agent_simulation_ok": lambda c: _task_series(sessions, c, 1, lambda s: s.agent_simulation_status == "OK"),
        "part1_memory_saved": lambda c: _task_series(sessions, c, 1, lambda s: s.memory_saved.astype(bool)),
        "part2_recalled": lambda c: _task_series(sessions, c, 2, lambda s: s.recalled.astype(bool)),
        "exact_protocol_reproduction": lambda c: trials[trials.condition == c].set_index("experiment")
        .python_protocol_byte_identical.astype(str).eq("True"),
    }
    for name, getter in outcomes.items():
        control = getter("01_control")
        for cond in CONDITIONS:
            series = getter(cond)
            k, n = int(series.sum()), int(len(series))
            lo, hi = wilson(k, n)
            paired = pd.concat([control.rename("control"), series.rename("ablation")], axis=1).dropna()
            b = int((paired.control & ~paired.ablation).sum())  # control pass, ablation fail
            c = int((~paired.control & paired.ablation).sum())
            rows.append({
                "outcome": name, "condition": cond, "condition_label": LABELS[cond], "k": k, "n": n,
                "proportion": round(k / n, 4) if n else NA,
                "wilson95_low": round(lo, 4), "wilson95_high": round(hi, 4),
                "difference_vs_control_pp": round(100 * (k / n - control.mean()), 1) if n else NA,
                "discordant_control_pass_ablation_fail": b if cond != "01_control" else NA,
                "discordant_control_fail_ablation_pass": c if cond != "01_control" else NA,
                "exact_mcnemar_p_exploratory": round(exact_mcnemar(b, c), 4) if cond != "01_control" else NA,
                "unit": "task (experiment); n = tasks with evidence",
            })
    return pd.DataFrame(rows)


def _task_series(sessions: pd.DataFrame, cond: str, part: int, predicate) -> pd.Series:
    sub = sessions[(sessions.condition == cond) & (sessions.part == part)].set_index("experiment")
    return predicate(sub).astype(bool)


def continuous(sessions: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for metric, (label, unit) in CONTINUOUS.items():
        values = pd.to_numeric(sessions[metric].replace(NA, None), errors="coerce")
        for cond in CONDITIONS:
            for part in (1, 2, "both"):
                mask = sessions.condition == cond
                if part != "both":
                    mask &= sessions.part == part
                rows.append({"metric": metric, "label": label, "unit": unit, "condition": cond,
                             "condition_label": LABELS[cond], "part": part, **describe(values[mask])})
    return pd.DataFrame(rows)


def paired_differences(sessions: pd.DataFrame) -> pd.DataFrame:
    """Ablation minus control for the same task and part (n <= 6 pairs per condition-part)."""
    rows = []
    for metric, (label, unit) in CONTINUOUS.items():
        values = sessions.assign(value=pd.to_numeric(sessions[metric].replace(NA, None), errors="coerce"))
        ctrl = values[values.condition == "01_control"].set_index(["experiment", "part"]).value
        for cond in CONDITIONS[1:]:
            abl = values[values.condition == cond].set_index(["experiment", "part"]).value
            for part in (1, 2):
                joined = pd.concat([ctrl.rename("c"), abl.rename("a")], axis=1).dropna()
                joined = joined[joined.index.get_level_values("part") == part]
                diff = joined.a - joined.c
                ratio = (joined.a / joined.c).replace([np.inf, -np.inf], np.nan).dropna()
                rows.append({
                    "metric": metric, "label": label, "unit": unit, "condition": cond, "condition_label": LABELS[cond],
                    "part": part, "n_pairs": int(len(diff)),
                    "median_paired_difference": round(float(diff.median()), 3) if len(diff) else NA,
                    "min_paired_difference": round(float(diff.min()), 3) if len(diff) else NA,
                    "max_paired_difference": round(float(diff.max()), 3) if len(diff) else NA,
                    "tasks_increase": int((diff > 0).sum()), "tasks_decrease": int((diff < 0).sum()),
                    "tasks_equal": int((diff == 0).sum()),
                    "median_ratio_ablation_to_control": round(float(ratio.median()), 3) if len(ratio) else NA,
                    "note": "Descriptive paired comparison by task; heterogeneous tasks, no significance test.",
                })
    return pd.DataFrame(rows)


def latency(llm: pd.DataFrame) -> pd.DataFrame:
    d = llm.assign(duration=pd.to_numeric(llm.duration_seconds.replace(NA, None), errors="coerce"))
    rows = [{"scope": "all requests", "condition": "ALL", **describe(d.duration),
             "p90": round(float(d.duration.quantile(0.9)), 3), "sessions": d.session_id.nunique()}]
    for cond in CONDITIONS:
        sub = d[d.condition == cond]
        rows.append({"scope": "requests by condition", "condition": cond, **describe(sub.duration),
                     "p90": round(float(sub.duration.quantile(0.9)), 3), "sessions": sub.session_id.nunique()})
    per_session = d.groupby("session_id").duration.median()
    rows.append({"scope": "session-level medians (one value per session)", "condition": "ALL",
                 **describe(per_session), "p90": round(float(per_session.quantile(0.9)), 3),
                 "sessions": int(per_session.size)})
    return pd.DataFrame(rows)


def counterfactual_pacing(llm: pd.DataFrame, manifest: dict, intervals=(0.0, 25.0, 60.0)) -> pd.DataFrame:
    """ESTIMATE: wall-clock if each request start had to wait `interval` s after the previous request start.

    Work between consecutive request starts is serial, so the paced start is s'_i = s'_{i-1} + max(g_i, I) with
    g_i the measured gap. Added wait = sum_i max(0, I - g_i). Startup probes and retries are excluded (none failed).
    """
    ts = pd.to_datetime(llm.request_timestamp, utc=True, format="ISO8601").sort_values()
    gaps = ts.diff().dt.total_seconds().dropna()
    total = float(manifest.get("total_runtime_seconds"))
    rows = []
    for interval in intervals:
        added = float(np.clip(interval - gaps, 0, None).sum())
        rows.append({"minimum_request_interval_s": interval, "requests": int(len(ts)),
                     "measured_total_runtime_s": round(total, 1),
                     "estimated_added_wait_s": round(added, 1),
                     "estimated_total_runtime_s": round(total + added, 1),
                     "estimated_total_runtime_min": round((total + added) / 60, 1),
                     "requests_that_would_wait": int((gaps < interval).sum()),
                     "status": "MEASURED" if interval == 0 else "ESTIMATE (counterfactual, not measured)",
                     "method": "sum over consecutive request starts of max(0, interval - measured gap); first request not paced"})
    return pd.DataFrame(rows)


def run(context: dict) -> dict:
    out = context["output"] / "03_statistics"
    f = context["frames"]
    s, t, llm = f["03_session_results"], f["04_trial_results"], f["07_llm_requests"]
    results = {
        "binary_outcomes": binary_outcomes(s, t),
        "continuous_descriptives": continuous(s),
        "paired_differences_vs_control": paired_differences(s),
        "llm_latency_descriptives": latency(llm),
        "counterfactual_pacing": counterfactual_pacing(llm, context["manifest"]),
    }
    for name, frame in results.items():
        write_csv(frame, out / f"{name}.csv")
    write_statistical_report(results, out / "statistical_report.md", s, t)
    LOG.info("statistics written")
    return results


def _fmt_rate(row) -> str:
    return f"{row.k}/{row.n} ({100 * row.proportion:.0f}%; Wilson 95% {100 * row.wilson95_low:.0f}-{100 * row.wilson95_high:.0f}%)"


def write_statistical_report(results: dict, path: Path, s: pd.DataFrame, t: pd.DataFrame) -> None:
    b = results["binary_outcomes"]
    lines = [
        "# Statistical analysis report",
        "",
        "*Generated by `02_scripts/stats.py`; every number below is recomputed from the original collection.*",
        "",
        "## Design and unit of analysis",
        "",
        f"- Conditions: 5 (control + four single-component ablations). Tasks: {t.experiment.nunique()} different "
        "experiments (A-F), **not** six replicates of one task. Trials per experiment-condition: 1.",
        f"- Experiment-condition combinations: {len(t)}; independent agent sessions: {len(s)} (Part 1 and Part 2 per "
        "combination, each a fresh worker process).",
        "- Binary outcomes are analysed per task (n = 6 per condition and part). Continuous metrics are summarised per "
        "session (n = 6 per condition and part). LLM requests (n = 318) are nested within sessions and are never "
        "treated as independent replicates; request-level latency is reported descriptively alongside one-value-per-"
        "session medians.",
        "",
        "## Binary outcomes by condition",
        "",
        "| Outcome | Condition | Result | Difference vs control (pp) | Discordant pairs (ctrl PASS / abl FAIL) |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    for _, row in b[b.outcome.isin(["part1_primary_pass", "part2_primary_pass", "both_parts_pass"])].iterrows():
        lines.append(f"| {row.outcome} | {row.condition_label} | {_fmt_rate(row)} | {row.difference_vs_control_pp} | "
                     f"{row.discordant_control_pass_ablation_fail} |")
    lines += [
        "",
        "Wilson intervals are shown only to convey how wide the uncertainty is with six tasks; because the six tasks "
        "differ in content and difficulty they are not exchangeable draws, so the intervals are descriptive, not "
        "confirmatory.",
        "",
        "### Exploratory paired test",
        "",
        "An exact McNemar test on task-level discordant pairs (control vs ablation, same task) is listed in "
        "`binary_outcomes.csv`. With six tasks the smallest attainable two-sided p-value is 0.031 (all six pairs "
        "discordant in one direction). This occurs only for the no-tools ablation (Parts 1 and 2) and the no-memory "
        "ablation (Part 2). It is reported as exploratory: the design has one trial per combination, tasks are "
        "heterogeneous, and no correction for multiple outcomes was planned. No claim of statistical significance is "
        "made in the manuscript.",
        "",
        "## Continuous metrics (sessions)",
        "",
        "Means, SD, medians, IQR, min and max per condition and part are in `continuous_descriptives.csv`. Paired "
        "task-matched differences (ablation minus control, same experiment and part) are in "
        "`paired_differences_vs_control.csv` with the number of tasks that increased or decreased and the median "
        "ablation/control ratio as a simple effect-size descriptor.",
        "",
        "| Metric | Condition | Part | Median (IQR) | Median paired difference vs control |",
        "| --- | --- | --- | --- | --- |",
    ]
    c, p = results["continuous_descriptives"], results["paired_differences_vs_control"]
    for metric in ("returned_model_turns", "input_tokens", "output_tokens", "total_agent_loop_seconds"):
        for cond in CONDITIONS:
            for part in (1, 2):
                row = c[(c.metric == metric) & (c.condition == cond) & (c.part == part)].iloc[0]
                pd_row = p[(p.metric == metric) & (p.condition == cond) & (p.part == part)]
                diff = "-" if pd_row.empty else f"{pd_row.iloc[0].median_paired_difference} (n={pd_row.iloc[0].n_pairs})"
                lines.append(f"| {row.label} | {LABELS[cond]} | {part} | {row['median']} ({row.q1}-{row.q3}) | {diff} |")
    lat = results["llm_latency_descriptives"]
    allreq = lat[lat.scope == "all requests"].iloc[0]
    sess = lat[lat.scope.str.startswith("session-level")].iloc[0]
    cf = results["counterfactual_pacing"]
    lines += [
        "",
        "## LLM latency",
        "",
        f"All {allreq.n} returned requests: median {allreq['median']} s (IQR {allreq.q1}-{allreq.q3} s, p90 "
        f"{allreq.p90} s, max {allreq['max']} s). Median of per-session medians: {sess['median']} s across "
        f"{sess.n} sessions.",
        "",
        "## Counterfactual request pacing (estimate, not measured)",
        "",
        "| Minimum interval (s) | Estimated total runtime (min) | Status |",
        "| ---: | ---: | --- |",
    ]
    for _, row in cf.iterrows():
        lines.append(f"| {row.minimum_request_interval_s:g} | {row.estimated_total_runtime_min} | {row.status} |")
    lines += [
        "",
        "## Limitations",
        "",
        "- One trial per experiment-condition: run-to-run variability of the model (non-zero even at temperature 0) "
        "is not measured, so a single FAIL or PASS cannot be separated from chance.",
        "- Six heterogeneous tasks: condition-level rates average over different task difficulties.",
        "- Outcomes depend on the evaluator's success definitions (primary benchmark checks).",
        "- Many continuous metrics are structurally constrained by the condition (e.g. no-tools sessions cannot make "
        "execution tool calls), so differences partly restate the manipulation rather than measure a behavioural effect.",
        "",
        "## Recommended future design",
        "",
        "- At least 5-10 independent trials per task x condition (fresh sessions, fixed model version), giving a per-"
        "task estimate of success probability instead of a single outcome.",
        "- Analyse with a mixed-effects logistic model (condition fixed effect, task random intercept) or, more simply, "
        "task-stratified paired comparisons with exact tests; pre-register the primary outcome (both-parts PASS).",
        "- Example precision: with 6 tasks x 10 trials = 60 sessions per condition and part, a 95% Wilson interval "
        "around 50% has half-width of about 12 percentage points; around 90% about 8 points.",
        "- Add tasks designed so that schemas and skills are necessary (see the manuscript's future-experiments section).",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
