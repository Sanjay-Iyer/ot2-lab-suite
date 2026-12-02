"""Stage 3: publication figures (PDF, SVG, PNG 300/600 dpi, TIFF 600 dpi) + per-figure source data + captions.

Main-text figures go to 04_figures/main, supporting figures to 04_figures/supplementary. Every figure folder holds
the five exports and `<name>_source_data.csv`; 04_figures/figure_index.csv and figure_captions.md list them all.
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Patch  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

from common import (ABLATED, COLORS, CONDITIONS, FAIL_COLOR, LABELS, LOG, NA, NA_COLOR, PASS_COLOR,  # noqa: E402
                    write_csv)

SINGLE, DOUBLE = 3.35, 6.9  # inches (RSC single / double column)
MAIN = ["fig01_workflow_architecture", "fig02_outcome_heatmap", "fig05_reasoning_vs_execution",
        "fig09_memory_chain", "fig18_component_summary"]
TASK_SHORT = {"A": "Dye dilution + print", "B": "Dye dilution + print", "C": "Dye dilution + print",
              "D": "NP synthesis only", "E": "NP stock dilution + print", "F": "Synthesis → dilution + print"}

plt.rcParams.update({
    "font.family": ["Arial", "DejaVu Sans"], "font.size": 7.5, "axes.titlesize": 8, "axes.labelsize": 8,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 6.8, "legend.frameon": False,
    "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.6,
    "xtick.major.width": 0.6, "ytick.major.width": 0.6, "xtick.major.size": 2.5, "ytick.major.size": 2.5,
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
    "svg.fonttype": "none", "pdf.fonttype": 42, "axes.titleweight": "bold", "axes.titlelocation": "left",
})


class Saver:
    def __init__(self, out: Path, skip_tiff: bool):
        self.out = out
        self.skip_tiff = skip_tiff
        self.index: list[dict] = []
        self.captions: dict[str, str] = {}

    def __call__(self, fig, name: str, number: int, title: str, data: pd.DataFrame, caption: str) -> None:
        group = "main" if name in MAIN else "supplementary"
        folder = self.out / group / name
        folder.mkdir(parents=True, exist_ok=True)
        fig.savefig(folder / f"{name}.pdf", bbox_inches="tight")
        fig.savefig(folder / f"{name}.svg", bbox_inches="tight")
        fig.savefig(folder / f"{name}_300dpi.png", dpi=300, bbox_inches="tight")
        fig.savefig(folder / f"{name}_600dpi.png", dpi=600, bbox_inches="tight")
        if not self.skip_tiff:
            fig.savefig(folder / f"{name}_600dpi.tiff", dpi=600, bbox_inches="tight",
                        pil_kwargs={"compression": "tiff_lzw"})
        plt.close(fig)
        write_csv(data, folder / f"{name}_source_data.csv")
        self.captions[name] = caption
        self.index.append({"requested_figure": number, "name": name, "title": title, "collection": group,
                           "folder": f"04_figures/{group}/{name}", "source_data": f"{name}_source_data.csv",
                           "formats": "pdf;svg;png300;png600" + ("" if self.skip_tiff else ";tiff600")})
        LOG.info("figure %s -> %s", name, group)


def _cond_ticks(ax, conds=CONDITIONS, rotation=0):
    ax.set_xticks(range(len(conds)))
    ax.set_xticklabels([LABELS[c] for c in conds], rotation=rotation)


def _box(ax, x, y, w, h, text, fc="#FFFFFF", ec="#333333", fs=6.8, weight="normal", lw=0.7):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fc, ec=ec, lw=lw))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, weight=weight, wrap=True)


def _arrow(ax, start, end, color="#333333", style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch(start, end, arrowstyle=style, mutation_scale=7, lw=0.8, color=color, linestyle=ls))


# --------------------------------------------------------------------------------------------- figures
def fig01(ctx, save):
    s = ctx["frames"]["03_session_results"]
    rows = []
    for cond in CONDITIONS:
        sub = s[s.condition == cond]
        rows.append({"condition": cond, "label": LABELS[cond],
                     **{comp: bool(sub[comp].iloc[0]) for comp in ("schema", "skills", "tools", "memory")},
                     "tools_bound_part1": sub[sub.part == 1].tools_bound.iloc[0],
                     "n_tools_bound_part1": sub[sub.part == 1].n_tools_bound.iloc[0]})
    data = pd.DataFrame(rows)
    fig, ax = plt.subplots(figsize=(DOUBLE, 4.0))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6.75)
    ax.axis("off")
    purple = COLORS["05_without_memory"]
    ax.text(0.05, 6.55, "Part 1  (fresh worker process)", fontsize=7.5, weight="bold")
    _box(ax, 0.05, 4.75, 1.6, 1.3, "Scientist request\n(task A\u2013F:\nvolumes, wells,\npositions, synthesis)",
         fc="#F2F2F2", fs=6.3)
    _box(ax, 1.95, 4.45, 2.4, 1.85, "", fc="#FFFFFF")
    ax.text(3.15, 5.98, "LLM agent\nGemini 2.5 Flash, T = 0", ha="center", va="center", fontsize=6.6, weight="bold")
    for i, (comp, key) in enumerate((("Schema", "02_without_schema"), ("Skills", "03_without_skills"),
                                     ("Tools", "04_without_tools"), ("Memory", "05_without_memory"))):
        x = 2.07 + (i % 2) * 1.12
        y = 5.0 - (i // 2) * 0.47
        _box(ax, x, y, 1.02, 0.38, comp, fc=COLORS[key], ec="none", fs=6.4, weight="bold")
    _box(ax, 4.65, 4.75, 2.45, 1.3,
         "Experiment tools\ncalculate volumes \u00b7 set plan\nvalidate \u00b7 generate protocol\nsimulate",
         fc="#F2F2F2", fs=6.3)
    _box(ax, 7.35, 4.8, 1.4, 1.2, "OT-2\ndigital twin\n(API 2.15\nsimulator)", fc="#F2F2F2", fs=6.3)
    _arrow(ax, (1.65, 5.4), (1.95, 5.4))
    _arrow(ax, (4.35, 5.4), (4.65, 5.4))
    _arrow(ax, (7.1, 5.4), (7.35, 5.4))
    _box(ax, 4.2, 3.45, 2.6, 0.75, "Persistent memory store\nrun record: configuration, protocol,\nresource usage",
         fc="#FBEAF3", ec=purple, fs=6.2)
    _arrow(ax, (3.6, 4.45), (4.6, 4.2), color=purple)
    ax.text(3.7, 4.12, "save", fontsize=6.2, color=purple, ha="right")
    ax.text(0.05, 3.05, "Part 2  (new worker process)", fontsize=7.5, weight="bold")
    _box(ax, 0.05, 1.15, 1.6, 1.3, "Part 2 prompt:\n\u201cReproduce the\nprevious\nexperiment\u201d",
         fc="#F2F2F2", fs=6.3)
    _box(ax, 1.95, 1.0, 2.4, 1.6, "New LLM agent session\n(same condition, no history)\nrecall \u2192 restore \u2192\nprepare fresh consumables",
         fc="#FFFFFF", fs=6.3)
    _box(ax, 4.65, 1.15, 2.45, 1.3, "Experiment tools\ngenerate protocol \u00b7 simulate", fc="#F2F2F2", fs=6.3)
    _box(ax, 7.35, 1.2, 1.4, 1.2, "OT-2\ndigital twin\n(re-simulation)", fc="#F2F2F2", fs=6.3)
    _arrow(ax, (1.65, 1.8), (1.95, 1.8))
    _arrow(ax, (4.35, 1.8), (4.65, 1.8))
    _arrow(ax, (7.1, 1.8), (7.35, 1.8))
    _arrow(ax, (5.2, 3.45), (3.7, 2.6), color=purple)
    ax.text(4.62, 2.98, "recall", fontsize=6.2, color=purple)
    _box(ax, 8.95, 1.0, 1.0, 5.3,
         "Independent\nevaluator\n(parent\nprocess)\n\ncanonical\nscience\n\nsame config\nas control\n\nexecutable\n"
         "protocol\n\nagent\nsimulation\n\nrecall +\nrestoration\n\n\u2192 PASS /\nFAIL",
         fc="#EAF2FA", ec=PASS_COLOR, fs=5.9)
    _arrow(ax, (8.75, 5.4), (8.95, 5.4), color=PASS_COLOR)
    _arrow(ax, (8.75, 1.8), (8.95, 1.8), color=PASS_COLOR)
    ax.text(0.05, 0.48, "Conditions\n(Sc Sk T M)", fontsize=6.4, weight="bold", va="center")
    for j, cond in enumerate(CONDITIONS):
        r = data.iloc[j]
        flags = " ".join(("\u2713" if r[c] else "\u2717") for c in ("schema", "skills", "tools", "memory"))
        ax.text(1.55 + j * 1.72, 0.66, LABELS[cond], fontsize=6.4, color=COLORS[cond], weight="bold", va="center")
        ax.text(1.55 + j * 1.72, 0.3, flags, fontsize=6.4, family="DejaVu Sans", va="center")
    caption = ("**Figure 1. Experimental workflow and ablation architecture.** Each of six standardized tasks (A–F) "
               "was run in two independent agent sessions. Part 1: the agent receives the scientist's request, plans, "
               "generates an OT-2 protocol, simulates it on the digital twin and saves a run record. Part 2: a new "
               "worker process with no conversation history receives a generic request to reproduce the previous "
               "experiment and must recall and restore the saved record, prepare fresh virtual consumables and "
               "re-simulate. An independent evaluator in the parent process assigns PASS/FAIL. Five conditions: "
               "control (all components) and four single-component ablations (Sc schema, Sk skills, T experiment "
               "tools, M memory; ✓ present, ✗ removed). Under the no-tools ablation the agent keeps "
               "read_skill and the memory tools; under the no-skills ablation read_skill is not bound.")
    save(fig, "fig01_workflow_architecture", 1, "Experimental workflow and ablation study architecture", data, caption)


def fig02(ctx, save):
    m = ctx["frames"]["20_primary_outcome_matrix"].copy()
    exps = sorted(m.experiment.unique())
    cols = [(c, p) for c in CONDITIONS for p in (1, 2)]
    fig, ax = plt.subplots(figsize=(DOUBLE, 2.75))
    for i, exp in enumerate(exps):
        for j, (cond, part) in enumerate(cols):
            row = m[(m.experiment == exp) & (m.condition == cond) & (m.part == part)].iloc[0]
            ok = row.primary_outcome == "PASS"
            ax.add_patch(plt.Rectangle((j, i), 0.94, 0.9, color=PASS_COLOR if ok else FAIL_COLOR, lw=0))
            sci = str(row.scientific_correctness)
            mark = {"True": "sci ✓", "False": "sci ✗"}.get(sci, "sci –")
            ax.text(j + 0.47, i + 0.36, row.primary_outcome, ha="center", va="center", color="white", fontsize=6.6, weight="bold")
            ax.text(j + 0.47, i + 0.66, mark, ha="center", va="center", color="white", fontsize=5.6)
    ax.set_xlim(-0.05, len(cols))
    ax.set_ylim(len(exps), -0.75)
    ax.set_yticks([i + 0.45 for i in range(len(exps))])
    ax.set_yticklabels([f"{e}  {TASK_SHORT.get(e, '')}" for e in exps])
    ax.set_xticks([j + 0.47 for j in range(len(cols))])
    ax.set_xticklabels([f"P{p}" for _, p in cols])
    for k, cond in enumerate(CONDITIONS):
        ax.text(2 * k + 0.97, -0.38, LABELS[cond], ha="center", va="center", fontsize=7, weight="bold", color=COLORS[cond])
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.legend(handles=[Patch(color=PASS_COLOR, label="Primary PASS"), Patch(color=FAIL_COLOR, label="Primary FAIL")],
              loc="upper left", bbox_to_anchor=(1.0, 1.0))
    p = m.groupby(["condition", "part"]).primary_outcome.apply(lambda x: f"{(x == 'PASS').sum()}/{len(x)}")
    caption = ("**Figure 2. Primary outcome of all 60 agent sessions.** Rows are the six tasks (A–C dye "
               "dilution and printing; D nanoparticle (NP) synthesis; E dilution and printing of an NP stock; F "
               "synthesis followed by dilution and printing of the product); columns are condition × part "
               "(P1 run and save; P2 recall and reproduce in a new session). Cell colour is the evaluator's primary "
               "verdict; the second line marks whether the session's experimental plan matched the canonical target "
               "(✓/✗) or no assessable plan existed (–). Part 1 / Part 2 PASS counts: "
               + "; ".join(f"{LABELS[c]} {p[(c, 1)]} / {p[(c, 2)]}" for c in CONDITIONS)
               + ". One trial per cell; temperature 0.")
    save(fig, "fig02_outcome_heatmap", 2, "Complete experimental success/failure heatmap", m, caption)


def fig03(ctx, save):
    cs = ctx["frames"]["05_condition_summary"]
    data = cs[["condition", "condition_label", "n_tasks", "part1_pass_n", "part1_pass_rate", "part2_pass_n", "part2_pass_rate"]]
    fig, ax = plt.subplots(figsize=(SINGLE, 2.4))
    x = np.arange(len(CONDITIONS))
    w = 0.36
    for k, cond in enumerate(CONDITIONS):
        r = data[data.condition == cond].iloc[0]
        for off, part, hatch in ((-w / 2, 1, None), (w / 2, 2, "////")):
            v = 100 * r[f"part{part}_pass_rate"]
            ax.bar(k + off, v, w, color=COLORS[cond], edgecolor=COLORS[cond], hatch=hatch,
                   alpha=1 if part == 1 else 0.45, lw=0.6)
            ax.text(k + off, v + 2, f"{r[f'part{part}_pass_n']}/{r.n_tasks}", ha="center", va="bottom", fontsize=6)
    _cond_ticks(ax, rotation=25)
    ax.set_ylabel("Primary success (% of tasks)")
    ax.set_ylim(0, 112)
    ax.legend(handles=[Patch(fc="#777777", label="Part 1"), Patch(fc="#BBBBBB", hatch="////", label="Part 2")],
              loc="upper right", ncol=2, bbox_to_anchor=(1.0, 1.12))
    caption = ("**Figure 3. Part 1 and Part 2 primary success by condition.** Bars show the percentage of the six "
               "tasks with an evaluator PASS; labels give k/n (n = 6 tasks, one trial each). Solid: Part 1 (run and "
               "save); hatched: Part 2 (recall and reproduce in a new session). The six tasks differ in content, so "
               "rates are descriptive.")
    save(fig, "fig03_part_success_rates", 3, "Part 1 and Part 2 success rates by condition", data, caption)


def fig04(ctx, save):
    b = ctx["stats"]["binary_outcomes"]
    data = b[b.outcome.isin(["part1_primary_pass", "part2_primary_pass", "both_parts_pass"]) & (b.condition != "01_control")]
    fig, ax = plt.subplots(figsize=(SINGLE, 2.4))
    outs = [("part1_primary_pass", "Part 1", None, 1.0), ("part2_primary_pass", "Part 2", "////", 0.55),
            ("both_parts_pass", "Both parts", "....", 0.3)]
    conds = CONDITIONS[1:]
    h = 0.25
    for i, cond in enumerate(conds):
        for j, (out, _, hatch, alpha) in enumerate(outs):
            v = data[(data.condition == cond) & (data.outcome == out)].difference_vs_control_pp.iloc[0]
            y = i + (j - 1) * h
            ax.barh(y, v, h * 0.92, color=COLORS[cond], alpha=alpha, hatch=hatch, edgecolor=COLORS[cond], lw=0.5)
            ax.text(v - 2 if v < 0 else 2, y, f"{v:+.0f}", va="center", ha="right" if v < 0 else "left", fontsize=5.8)
    ax.axvline(0, color="#333333", lw=0.6)
    ax.set_yticks(range(len(conds)))
    ax.set_yticklabels([LABELS[c] for c in conds])
    ax.invert_yaxis()
    ax.set_xlim(-118, 15)
    ax.set_xlabel("Change in primary success vs control (percentage points)")
    ax.legend(handles=[Patch(fc="#555555", label="Part 1"), Patch(fc="#999999", hatch="////", label="Part 2"),
                       Patch(fc="#CCCCCC", hatch="....", label="Both parts")], loc="lower left", fontsize=6)
    caption = ("**Figure 4. Contribution of each component relative to the control.** Difference in the share of "
               "tasks passing (ablation minus control, percentage points; n = 6 tasks per condition, control 6/6 in "
               "both parts). Removing experiment tools abolished success in both parts (−100 pp); removing memory "
               "left Part 1 intact but abolished Part 2 (−100 pp); removing the schema cost one task (C) in both "
               "parts (−17 pp); removing skills produced no change in binary success.")
    save(fig, "fig04_delta_vs_control", 4, "Individual component contribution relative to control", data, caption)


def _matrix(ax, values: np.ndarray, labels: np.ndarray, rows: list[str], cols: list[str], cmap="Blues", vmax=1.0):
    ax.imshow(values, cmap=cmap, vmin=0, vmax=vmax, aspect="auto")
    for i in range(values.shape[0]):
        for j in range(values.shape[1]):
            v = values[i, j]
            ax.text(j, i, labels[i, j], ha="center", va="center", fontsize=6.4,
                    color="white" if (not np.isnan(v) and v > 0.6 * vmax) else "#222222")
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels(rows)
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels(cols)
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)


def fig05(ctx, save):
    s = ctx["frames"]["03_session_results"]
    tc = ctx["frames"]["09_tool_calls"]
    p1 = s[s.part == 1]
    plan_calls = tc[(tc.tool == "set_experiment_plan") & (tc.part == 1)]
    rated = (plan_calls.assign(ok=plan_calls.scientific_arguments_assessment == "CORRECT")
             .groupby(["condition", "experiment"]).ok.any())

    def proposed(d):
        return pd.Series([bool(rated.get((r.condition, r.experiment), False)) for r in d.itertuples()], index=d.index)

    crit = [("Correct plan proposed\n(≥1 plan call, analyzer)", proposed, False),
            ("Evaluator: canonical science\n(assessable sessions)", None, True),
            ("Protocol generated by agent", lambda d: d.agent_generated_protocol.astype(str) == "True", False),
            ("Agent simulation succeeded", lambda d: d.agent_simulation_status == "OK", False),
            ("Run record saved to memory", lambda d: d.memory_saved.astype(bool), False),
            ("Primary PASS", lambda d: d.primary_outcome == "PASS", False)]
    rows, vals, labs = [], [], []
    for name, fn, assessable_only in crit:
        vr, lr = [], []
        for cond in CONDITIONS:
            d = p1[p1.condition == cond]
            if assessable_only:
                sc = d.scientific_correctness.astype(str)
                n_na = int((~sc.isin(["True", "False"])).sum())
                k, n = int((sc == "True").sum()), len(d) - n_na
                label = f"{k}/{n}" + (f"\n({n_na} NA)" if n_na else "")
            else:
                k, n, n_na = int(fn(d).sum()), len(d), 0
                label = f"{k}/{n}"
            rows.append({"criterion": name.replace("\n", " "), "condition": cond, "k": k, "n": n,
                         "n_not_assessable": n_na, "rate": k / n if n else np.nan})
            vr.append(k / n if n else np.nan)
            lr.append(label)
        vals.append(vr)
        labs.append(lr)
    data = pd.DataFrame(rows)
    fig, ax = plt.subplots(figsize=(SINGLE + 0.8, 2.35))
    _matrix(ax, np.array(vals, dtype=float), np.array(labs), [c for c, _, _ in crit], [LABELS[c] for c in CONDITIONS])
    for t, cond in zip(ax.get_xticklabels(), CONDITIONS):
        t.set_color(COLORS[cond])
        t.set_weight("bold")
    ax.set_title("Part 1 (n = 6 tasks per condition)", fontsize=7.5)
    caption = ("**Figure 5. Scientific reasoning versus executable completion in Part 1.** Each cell gives the number "
               "of tasks meeting the criterion; shading is proportional to the fraction. Row 1: at least one "
               "set_experiment_plan call whose arguments the harness's retrospective analyzer rated CORRECT "
               "(tool_invocations.csv). Row 2: the independent evaluator's canonical-science check, counted only over "
               "sessions where it could assess a plan (NA = not assessable, never counted as failure). Without "
               "experiment tools the agent still wrote correct plans in all six tasks, but as calls to the unbound "
               "set_experiment_plan tool, which the harness rejected; only task F also put the plan in its final "
               "answer, so the evaluator could assess only F (correct). No protocol, simulation or saved record "
               "followed. Without the schema, task C's plan text listed all five dilutions correctly, but the "
               "deterministic text reader dropped well A8 (it read the list label “Dilution 1: 3x” as a 1:3 "
               "ratio). Both the analyzer and the evaluator counted C as incorrect, and the resolved plan held only four "
               "dilutions; the resulting protocol simulated successfully but was scientifically wrong. Removing memory "
               "stopped only the save step, and removing skills changed no Part 1 criterion.")
    save(fig, "fig05_reasoning_vs_execution", 5, "Scientific correctness versus simulation and artifact completion", data, caption)


def _strip(ax, s, metric, scale=1.0, ylabel=""):
    rng = np.random.default_rng(7)
    rows = []
    for k, cond in enumerate(CONDITIONS):
        for part, off in ((1, -0.18), (2, 0.18)):
            d = s[(s.condition == cond) & (s.part == part)]
            vals = pd.to_numeric(d[metric], errors="coerce") / scale
            xs = k + off + rng.uniform(-0.06, 0.06, len(d))
            ok = (d.primary_outcome == "PASS").values
            ax.scatter(xs[ok], vals[ok], s=12, color=COLORS[cond], marker="o" if part == 1 else "s", lw=0.5, zorder=3)
            ax.scatter(xs[~ok], vals[~ok], s=12, facecolor="white", edgecolor=COLORS[cond],
                       marker="o" if part == 1 else "s", lw=0.8, zorder=3)
            med = float(vals.median())
            ax.plot([k + off - 0.12, k + off + 0.12], [med, med], color="#222222", lw=1.0, zorder=4)
            for (_, r), v in zip(d.iterrows(), vals):
                rows.append({"experiment": r.experiment, "condition": cond, "part": part,
                             "primary_outcome": r.primary_outcome, metric: v * scale})
    _cond_ticks(ax, rotation=25)
    ax.set_ylabel(ylabel)
    return pd.DataFrame(rows)


_STRIP_LEGEND = [Line2D([], [], marker="o", ls="", color="#555555", ms=4, label="Part 1"),
                 Line2D([], [], marker="s", ls="", color="#555555", ms=4, label="Part 2"),
                 Line2D([], [], marker="o", ls="", mfc="white", mec="#555555", ms=4, label="Primary FAIL (open)"),
                 Line2D([], [], color="#222222", lw=1, label="Median")]


def fig06(ctx, save):
    s = ctx["frames"]["03_session_results"]
    fig, ax = plt.subplots(figsize=(SINGLE, 2.4))
    data = _strip(ax, s, "returned_model_turns", ylabel="LLM turns per session")
    ax.legend(handles=_STRIP_LEGEND, loc="upper right", fontsize=5.8, ncol=2)
    ax.set_ylim(0, None)
    same = (pd.to_numeric(s.returned_model_turns) == pd.to_numeric(s.provider_api_requests)).all()
    caption = ("**Figure 6. LLM turns per session.** Each point is one agent session (n = 6 per condition and part); "
               "circles Part 1, squares Part 2; open symbols are primary FAILs; bars are medians. A turn is one "
               "returned model response; "
               + ("in every session the number of turns equalled the number of provider API requests because no "
                  "request was retried. " if same else "")
               + "Fewer turns in the no-tools and no-memory conditions reflect fewer available actions, not greater "
               "efficiency.")
    save(fig, "fig06_llm_turns", 6, "LLM turns required per experimental session", data, caption)


def fig07(ctx, save):
    s = ctx["frames"]["03_session_results"]
    fig, axes = plt.subplots(1, 2, figsize=(DOUBLE, 2.4))
    d1 = _strip(axes[0], s, "input_tokens", scale=1000, ylabel="Input tokens per session (thousands)")
    d2 = _strip(axes[1], s, "output_tokens", ylabel="Output tokens per session")
    axes[0].set_title("a", loc="left")
    axes[1].set_title("b", loc="left")
    axes[1].legend(handles=_STRIP_LEGEND, loc="upper right", fontsize=5.8, ncol=2)
    for a in axes:
        a.set_ylim(0, None)
    data = d1.merge(d2, on=["experiment", "condition", "part", "primary_outcome"])
    tot = ctx["frames"]["19_performance_summary"]
    allrow = tot[tot.scope == "all_sessions"].iloc[0]
    caption = ("**Figure 7. Token consumption by condition.** (a) Input (prompt) tokens and (b) output tokens per "
               "session, as reported by the provider for each request and summed per session (n = 6 sessions per "
               "condition and part; symbols as in Fig. 6). Across all 60 sessions: "
               f"{int(allrow.sum_input_tokens):,} input and {int(allrow.sum_output_tokens):,} output tokens. Input "
               "tokens grow with the number of turns because the full conversation is resent each turn; part of the "
               "input was served from the provider's implicit cache (cached_tokens, see 08_token_usage.csv).")
    save(fig, "fig07_token_consumption", 7, "Input and output token consumption by condition", data, caption)


def fig08(ctx, save):
    tc = ctx["frames"]["09_tool_calls"]
    classes = ctx.get("tool_classes") or {}
    order = sorted(tc.tool.unique(), key=lambda t: ({"skill_retrieval": 0, "experiment_execution": 1, "memory": 2}.get(classes.get(t), 3), t))
    rows, vals, labs = [], [], []
    for tool in order:
        vr, lr = [], []
        for cond in CONDITIONS:
            d = tc[(tc.tool == tool) & (tc.condition == cond)]
            n = len(d)
            f = int((d.success.astype(str) == "False").sum())
            rows.append({"tool": tool, "tool_class": classes.get(tool, "other"), "condition": cond, "calls": n, "failed": f})
            vr.append(n)
            lr.append("" if n == 0 else (f"{n}" + (f" ({f}✗)" if f else "")))
        vals.append(vr)
        labs.append(lr)
    data = pd.DataFrame(rows)
    fig, ax = plt.subplots(figsize=(SINGLE + 1.2, 2.9))
    v = np.array(vals, dtype=float)
    _matrix(ax, v, np.array(labs), [f"{t}" for t in order], [LABELS[c] for c in CONDITIONS], cmap="Greys", vmax=max(1, v.max()) * 1.6)
    for t, tool in zip(ax.get_yticklabels(), order):
        t.set_color({"skill_retrieval": COLORS["03_without_skills"], "memory": COLORS["05_without_memory"],
                     "experiment_execution": COLORS["04_without_tools"]}.get(classes.get(tool), "#222222"))
    tot = data.calls.sum()
    fails = data.failed.sum()
    caption = ("**Figure 8. Tool calls and failures by condition.** Number of calls per tool summed over the 12 "
               "sessions of each condition (both parts); (n✗) = calls that returned an error. Tool names are "
               "coloured by class: experiment tools (green; removed in the no-tools ablation), memory tools (purple) "
               f"and skill retrieval (blue). In total {tot} tool calls were logged, {fails} of which returned an "
               "error. Under the no-schema condition, failed set_experiment_plan calls are free-text plans the text "
               "reader refused (9 in tasks E and F), and failed simulate_protocol calls are Part 2 simulations "
               "attempted before generation (6). Under the no-tools condition, failed set_experiment_plan calls "
               "request a tool that was not bound (6), and failed recall calls find no saved record (6). "
               "read_skill was bound in every condition except no-skills, but the control never called it. It was "
               "called only without the schema (tasks B and F) and without tools (tasks A, B, C and E).")
    save(fig, "fig08_tool_calls", 8, "Tool execution frequency and success", data, caption)


def fig09(ctx, save):
    s = ctx["frames"]["03_session_results"]
    t = ctx["frames"]["04_trial_results"]
    stages = [
        ("P1 run record saved", lambda c: s[(s.condition == c) & (s.part == 1)].memory_saved.astype(bool)),
        ("P2 record recalled", lambda c: s[(s.condition == c) & (s.part == 2)].recalled.astype(bool)),
        ("P2 configuration restored", lambda c: s[(s.condition == c) & (s.part == 2)].restored.astype(bool)),
        ("P2 protocol byte-identical", lambda c: t[t.condition == c].python_protocol_byte_identical.astype(str) == "True"),
        ("Legitimate reproduction", lambda c: t[t.condition == c].legitimate_reproduction.astype(str) == "True"),
        ("Part 2 primary PASS", lambda c: s[(s.condition == c) & (s.part == 2)].primary_outcome == "PASS"),
        ("P2 new run record saved\n(not required by benchmark)", lambda c: s[(s.condition == c) & (s.part == 2)].memory_saved.astype(bool)),
    ]
    rows, vals, labs = [], [], []
    for name, fn in stages:
        vr, lr = [], []
        for cond in CONDITIONS:
            series = fn(cond)
            k, n = int(series.sum()), len(series)
            rows.append({"stage": name.replace("\n", " "), "condition": cond, "k": k, "n": n, "rate": k / n})
            vr.append(k / n)
            lr.append(f"{k}/{n}")
        vals.append(vr)
        labs.append(lr)
    data = pd.DataFrame(rows)
    fig, ax = plt.subplots(figsize=(SINGLE + 0.8, 2.55))
    _matrix(ax, np.array(vals), np.array(labs), [x for x, _ in stages], [LABELS[c] for c in CONDITIONS], cmap="Purples")
    ax.axhline(len(stages) - 1.5, color="white", lw=2.5)
    for tl, cond in zip(ax.get_xticklabels(), CONDITIONS):
        tl.set_color(COLORS[cond])
        tl.set_weight("bold")
    caption = ("**Figure 9. Memory persistence and cross-session reproduction.** The chain from saving a run record in "
               "Part 1 to a legitimate reproduction in the new Part 2 session (n = 6 tasks per condition). Without "
               "memory, Part 1 still completed but nothing was saved or recalled, so no Part 2 session reproduced the "
               "experiment. Without experiment tools, no Part 1 record existed to recall. In the control, no-schema "
               "and no-skills conditions every saved record was recalled and restored and every Part 2 protocol was "
               "byte-identical to Part 1; the no-schema task C reproduced its own, scientifically incorrect Part 1 "
               "configuration and therefore still failed. The last row is a secondary observation outside the primary "
               "benchmark: no no-schema Part 2 session saved a new run record (0/6), against 6/6 in the control and "
               "no-skills conditions. The no-schema sessions also called simulate before generate in all six. The "
               "Part 2 prompt does not ask for a save, so this does not affect the primary PASS. The six Part 2 "
               "sessions per condition received byte-identical prompts at temperature 0 and are not independent.")
    save(fig, "fig09_memory_chain", 9, "Memory persistence and retrieval outcomes", data, caption)


OBS_GROUP_COLORS = {"Plan refused by text reader": "#E69F00", "Simulate before generate": "#F0E442",
                    "Unavailable tool requested": "#009E73", "Recall found no record": "#CC79A7",
                    "Validation after resource use": "#56B4E9", "Final-answer format recovery": "#999999"}


def observable_errors(ctx) -> pd.DataFrame:
    """Failed tool calls + format recoveries per condition, with within-session recovery status."""
    tc = ctx["frames"]["09_tool_calls"]
    s = ctx["frames"]["03_session_results"]
    rows = []
    for (sid, tool), d in tc.groupby(["session_id", "tool"]):
        d = d.sort_values("invocation_order")
        ok = d.success.astype(str) == "True"
        for idx, r in d[~ok].iterrows():
            later_ok = bool(ok[d.invocation_order > r.invocation_order].any())
            if str(r.available) == "False":
                group = "Unavailable tool requested"
            elif tool == "set_experiment_plan":
                group = "Plan refused by text reader"
            elif tool == "simulate_protocol":
                group = "Simulate before generate"
            elif tool == "recall_latest_experiment":
                group = "Recall found no record"
            elif tool == "validate_current_configuration":
                group = "Validation after resource use"
            else:
                group = f"Other failed tool call ({tool})"
            rows.append({"condition": r.condition, "experiment": r.experiment, "part": r.part, "session_id": sid,
                         "group": group, "status": "corrected" if later_ok else "unresolved", "tool": tool})
    for r in s.itertuples():
        n = int(pd.to_numeric(r.format_correction_attempts, errors="coerce") or 0)
        for _ in range(n):
            rows.append({"condition": r.condition, "experiment": r.experiment, "part": r.part,
                         "session_id": r.session_id, "group": "Final-answer format recovery", "status": "corrected",
                         "tool": NA})
    ev = pd.DataFrame(rows)
    return (ev.groupby(["condition", "group", "status"]).size().reset_index(name="errors")
            .merge(ev.groupby(["condition", "group", "status"]).experiment.apply(lambda x: ";".join(sorted(set(x))))
                   .reset_index(name="experiments"), on=["condition", "group", "status"]))


def fig10(ctx, save):
    f = ctx["frames"]["15_failure_events"]
    data = observable_errors(ctx)
    groups = list(OBS_GROUP_COLORS)
    gcol = OBS_GROUP_COLORS
    fig, ax = plt.subplots(figsize=(SINGLE + 0.2, 2.4))
    bottom = np.zeros(len(CONDITIONS))
    for g in groups:
        for status, hatch, alpha in (("corrected", None, 1.0), ("unresolved", "////", 0.45)):
            v = np.array([int(data[(data.condition == c) & (data.group == g) & (data.status == status)].errors.sum())
                          for c in CONDITIONS])
            if v.sum() == 0:
                continue
            ax.bar(range(len(CONDITIONS)), v, 0.6, bottom=bottom, color=gcol[g], alpha=alpha, hatch=hatch,
                   edgecolor=gcol[g], lw=0.5)
            bottom += v
    for k, tot in enumerate(bottom):
        ax.text(k, tot + 0.4, f"{int(tot)}", ha="center", fontsize=6)
    _cond_ticks(ax, rotation=25)
    ax.set_ylabel("Observable errors (sum of 12 sessions)")
    ax.set_ylim(0, max(bottom) + 2)
    handles = [Patch(fc=gcol[g], label=g) for g in groups if data[data.group == g].errors.sum()]
    handles += [Patch(fc="white", ec="#555555", hatch="////", label="Not recovered in session")]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.0, 1.0), fontsize=5.6)
    caption = ("**Figure 10. Observable errors and recovery by condition.** Observable errors are failed tool calls "
               "(tool_invocations.csv, success = false) and final-answer format recoveries (results.json metrics, "
               "format_correction_attempts), summed over the 12 sessions of each condition. Solid bars were recovered "
               "later in the same session: the same tool later succeeded, or the harness accepted the re-formatted "
               "answer. Hatched bars were not recovered. The control had none. Without the schema, 9 free-text plans "
               "were refused by the text reader (tasks E and F; all recovered) and all six Part 2 sessions called "
               "simulate before generate (all recovered). The task C misparse produced no error at all: the reader "
               "accepted the plan. Without tools, the agent requested the unbound set_experiment_plan tool (6) and "
               "Part 2 recall found no record (6). Without memory, the Part 2 prose answers needed format recovery (6). "
               "The harness's retrospective error-episode counts (15_failure_events.csv, event_type = error_episode) "
               "are not plotted, because they also count per-factor calculator calls as 'incorrect parameters', "
               "which is an analysis artifact.")
    save(fig, "fig10_errors_recovery", 10, "Schema errors and recovery behavior", data, caption)


MECH_LABEL = {
    "missing_executable_capabilities": "Missing execution capability",
    "missing_persistent_memory": "Missing persistent memory",
    "memory_persistence_incomplete": "Memory record not persisted",
    "no_completed_source_or_restoration": "No completed record to restore",
    "virtual_consumable_history_or_replacement_incomplete": "Resource history not reproduced",
    "appropriate_clarification_or_abstention": "Agent abstained / asked to clarify",
    "validation_or_representation_error_inspect_tool_feedback": "Interface validation errors",
    "incorrect_scientific_parameters_inspect_submitted_and_decoded_plan": "Incorrect scientific parameters",
}


def fig11(ctx, save):
    f = ctx["frames"]["15_failure_events"]
    t = f[f.event_type == "trial_failure_mechanism"]
    data = t.groupby(["category", "condition"]).size().reset_index(name="trials")
    order = data.groupby("category").trials.sum().sort_values().index.tolist()
    fig, ax = plt.subplots(figsize=(DOUBLE * 0.72, 2.6))
    left = np.zeros(len(order))
    for cond in CONDITIONS:
        v = np.array([int(data[(data.category == m) & (data.condition == cond)].trials.sum()) for m in order])
        if v.sum():
            ax.barh(range(len(order)), v, left=left, color=COLORS[cond], label=LABELS[cond], height=0.62)
            left += v
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels([MECH_LABEL.get(m, m) for m in order])
    ax.set_xlabel("Experiment-condition combinations (trials) with the mechanism")
    ax.legend(loc="lower right")
    caption = ("**Figure 11. Evaluator failure taxonomy.** Failure mechanisms assigned by the independent evaluator "
               "(comparison.json, failure_mechanisms) to the 30 experiment-condition combinations, coloured by "
               "condition. A combination can carry several mechanisms, so bars do not sum to the number of failed "
               "combinations. Mechanisms are evaluator labels, not independently verified root causes; see the case "
               "studies in 05_failure_analysis for the evidence behind each.")
    save(fig, "fig11_failure_taxonomy", 11, "Experimental failure taxonomy", data, caption)


def fig12(ctx, save):
    llm = ctx["frames"]["07_llm_requests"].copy()
    llm["duration"] = pd.to_numeric(llm.duration_seconds, errors="coerce")
    fig, axes = plt.subplots(1, 2, figsize=(DOUBLE, 2.3))
    d = llm.duration.dropna()
    axes[0].hist(d, bins=np.arange(0, d.max() + 0.25, 0.25), color="#777777", edgecolor="white", lw=0.3)
    axes[0].axvline(d.median(), color="#222222", lw=0.8, ls="--")
    axes[0].text(d.median() + 0.1, axes[0].get_ylim()[1] * 0.9, f"median {d.median():.2f} s", fontsize=6.2)
    axes[0].set_xlabel("LLM request latency (s)")
    axes[0].set_ylabel("Requests")
    axes[0].set_title("a", loc="left")
    for cond in CONDITIONS:
        v = np.sort(llm[llm.condition == cond].duration.dropna())
        axes[1].step(v, np.arange(1, len(v) + 1) / len(v), where="post", color=COLORS[cond],
                     label=f"{LABELS[cond]} (n={len(v)})", lw=1.0)
    axes[1].set_xlabel("LLM request latency (s)")
    axes[1].set_ylabel("Cumulative fraction of requests")
    axes[1].set_title("b", loc="left")
    axes[1].legend(loc="lower right", fontsize=5.8)
    data = llm[["experiment", "condition", "part", "session_id", "invocation", "duration_seconds", "input_tokens", "output_tokens"]]
    caption = (f"**Figure 12. LLM request latency.** (a) Distribution of the {len(d)} returned Gemini 2.5 Flash "
               f"requests (median {d.median():.2f} s, p90 {d.quantile(0.9):.2f} s, max {d.max():.2f} s); (b) "
               "empirical cumulative distribution by condition. Latency is the wall time from request to response "
               "recorded by the harness; requests are nested within 60 sessions and are not independent samples. "
               "All requests returned on the first attempt (no retries, no rate-limit errors).")
    save(fig, "fig12_llm_latency", 12, "LLM request latency distribution", data, caption)


def fig13(ctx, save):
    st = ctx["frames"]["17_startup_timing"].copy()
    st["seconds"] = pd.to_numeric(st.seconds, errors="coerce")
    checks = st[st.record_type == "readiness_check"].copy()
    total = float(st[(st.record_type == "readiness_summary") & (st.name == "total_seconds")].seconds.iloc[0])
    big = checks[checks.seconds >= 1.0].sort_values("seconds")
    small = checks[checks.seconds < 1.0]
    labels = list(big.name.str.replace("import:", "import ", regex=False))
    values = list(big.seconds)
    if len(small):
        labels.insert(0, f"{len(small)} other checks (<1 s each)")
        values.insert(0, float(small.seconds.sum()))
    other = total - sum(values)
    labels.insert(0, "Unattributed readiness time")
    values.insert(0, other)
    data = pd.DataFrame({"component": labels, "seconds": values})
    fig, ax = plt.subplots(figsize=(SINGLE + 0.9, 2.3))
    ax.barh(range(len(values)), values, color=["#BBBBBB"] + ["#777777"] * (len(values) - 1), height=0.6)
    for i, v in enumerate(values):
        ax.text(v + 1.5, i, f"{v:.1f} s", va="center", fontsize=6)
    ax.set_yticks(range(len(values)))
    ax.set_yticklabels(labels)
    ax.set_xlabel("Seconds")
    ax.set_xlim(0, max(values) * 1.22)
    ax.set_title(f"One-time startup: {total:.1f} s ({total / 60:.2f} min)", fontsize=7.5)
    caption = ("**Figure 13. One-time startup initialization.** Duration of the readiness checks run once before any "
               f"scientific session (total {total:.1f} s = {total / 60:.2f} min). Importing langchain_google_vertexai "
               "dominated, followed by the OT-2 simulator readiness protocol and Application Default Credentials "
               "authentication; one Gemini test request confirmed connectivity. 'Unattributed' is the difference "
               "between the recorded total and the sum of the individual checks. These costs are paid once per "
               "collection in persistent mode.")
    save(fig, "fig13_startup_timing", 13, "Startup initialization timing breakdown", data, caption)


def fig14(ctx, save):
    tm = ctx["frames"]["18_session_timing"].copy()
    # Neutral blue/grey ramp: these are runtime components, not conditions, so condition colours are not reused.
    comp = [("model_initialization_seconds", "Model client setup", "#E6E6E6"),
            ("model_invocation_seconds", "LLM requests", "#08306B"),
            ("simulation_seconds", "Agent-triggered simulation", "#2171B5"),
            ("other_tool_seconds", "Other tool execution", "#9ECAE1"),
            ("other_loop_overhead_seconds", "Other loop overhead", "#BDBDBD"),
            ("process_startup_teardown_and_import_overhead_seconds", "Worker start/teardown", "#7F7F7F"),
            ("independent_evaluation_seconds", "Independent evaluation", "#3A3A3A")]
    for c in [c for c in tm.columns if c.endswith("_seconds")]:
        tm[c] = pd.to_numeric(tm[c], errors="coerce")
    tm["other_tool_seconds"] = tm.tool_execution_seconds - tm.simulation_seconds
    data = tm.groupby("condition")[[c for c, _, _ in comp] + ["wall_clock_seconds", "pacing_seconds"]].sum().reindex(CONDITIONS).reset_index()
    fig, ax = plt.subplots(figsize=(SINGLE + 0.6, 2.5))
    bottom = np.zeros(len(CONDITIONS))
    for col, lab, colr in comp:
        v = data[col].values / 60
        ax.bar(range(len(CONDITIONS)), v, 0.6, bottom=bottom, color=colr, label=lab)
        bottom += v
    for k, tot in enumerate(bottom):
        ax.text(k, tot + 0.05, f"{tot:.1f}", ha="center", fontsize=6)
    _cond_ticks(ax, rotation=25)
    ax.set_ylabel("Minutes (sum of 12 sessions)")
    handles, labels = ax.get_legend_handles_labels()
    ax.legend(handles[::-1], labels[::-1], loc="upper left", bbox_to_anchor=(1.0, 1.0), fontsize=5.6)
    caption = ("**Figure 14. Runtime composition by condition.** Session time summed over the 12 sessions of each "
               "condition, from timing_breakdown.json. Agent-loop components (client setup, LLM requests, simulation, "
               "other tools, loop overhead) plus worker process start/teardown and the parent-side independent "
               "evaluation; request pacing was 0 s in all sessions. Conditions with fewer available actions (no tools, "
               "no memory) used less time because they performed less work, not because they were faster. One-time "
               "startup (Fig. 13) and final reporting are excluded.")
    save(fig, "fig14_runtime_breakdown", 14, "Runtime breakdown by experimental condition", data, caption)


def fig15(ctx, save):
    cf = ctx["stats"]["counterfactual_pacing"]
    fig, ax = plt.subplots(figsize=(SINGLE, 2.3))
    for i, r in cf.reset_index(drop=True).iterrows():
        est = r.minimum_request_interval_s > 0
        ax.bar(i, r.estimated_total_runtime_min, 0.6, color="#FFFFFF" if est else "#0072B2",
               edgecolor="#0072B2", hatch="////" if est else None, lw=0.8)
        ax.text(i, r.estimated_total_runtime_min + 6, f"{r.estimated_total_runtime_min:.0f} min" + ("\n(estimate)" if est else "\n(measured)"),
                ha="center", fontsize=6)
    ax.set_xticks(range(len(cf)))
    ax.set_xticklabels([f"{x:g} s" for x in cf.minimum_request_interval_s])
    ax.set_xlabel("Minimum interval between LLM request starts")
    ax.set_ylabel("Collection runtime (min)")
    ax.set_ylim(0, cf.estimated_total_runtime_min.max() * 1.25)
    caption = ("**Figure 15. Measured runtime with zero request pacing versus estimated runtime under earlier pacing "
               "settings.** The solid bar is the measured collection runtime (start to finish, including startup and "
               f"reporting) with no minimum interval. Hatched bars are counterfactual estimates for the same "
               f"{int(cf.requests.iloc[0])} requests if each request start had to wait 25 s or 60 s after the "
               "previous one: estimated added wait = Σ max(0, interval − measured gap between consecutive "
               "request starts). They are not measurements, and they assume all other work durations unchanged.")
    save(fig, "fig15_pacing_counterfactual", 15, "Persistent runtime versus estimated previous pacing configurations", cf, caption)


def fig16(ctx, save):
    tm = ctx["frames"]["18_session_timing"].copy()
    s = ctx["frames"]["03_session_results"][["session_id", "primary_outcome"]]
    tm = tm.merge(s, on="session_id")
    man = ctx["manifest"]
    t0 = pd.Timestamp(man["started_at"])
    t_end = pd.Timestamp(man["finished_at"])
    tm["start_min"] = (pd.to_datetime(tm.started_at, format="ISO8601") - t0).dt.total_seconds() / 60
    tm["end_min"] = (pd.to_datetime(tm.finished_at, format="ISO8601") - t0).dt.total_seconds() / 60
    tm = tm.sort_values("start_min").reset_index(drop=True)
    tm["order"] = np.arange(1, len(tm) + 1)
    first = tm.start_min.min()
    last = tm.end_min.max()
    fig, ax = plt.subplots(figsize=(DOUBLE, 3.0))
    ax.barh(0, first, left=0, height=0.8, color="#BBBBBB")
    ax.text(first / 2, 0, "startup / readiness", ha="center", va="center", fontsize=6)
    for _, r in tm.iterrows():
        ax.barh(r.order, r.end_min - r.start_min, left=r.start_min, height=0.8, color=COLORS[r.condition],
                alpha=1 if r.part == 1 else 0.55, lw=0)
        if r.primary_outcome != "PASS":
            ax.plot(r.end_min + 0.12, r.order, marker="x", color=FAIL_COLOR, ms=2.6, mew=0.8)
    end_total = (t_end - t0).total_seconds() / 60
    ax.barh(len(tm) + 1, end_total - last, left=last, height=0.8, color="#BBBBBB")
    ax.text(last - 0.2, len(tm) + 1, "final reporting", ha="right", va="center", fontsize=6)
    ax.set_ylim(len(tm) + 2, -1)
    ax.set_xlim(0, end_total * 1.01)
    ax.set_xlabel("Minutes since collection start")
    ax.set_ylabel("Session (execution order)")
    handles = [Patch(color=COLORS[c], label=LABELS[c]) for c in CONDITIONS] + [
        Patch(color="#777777", alpha=0.55, label="Part 2 (lighter)"),
        Line2D([], [], marker="x", ls="", color=FAIL_COLOR, label="Primary FAIL")]
    ax.legend(handles=handles, loc="lower left", ncol=2, fontsize=5.8)
    data = tm[["order", "experiment", "condition", "part", "session_id", "started_at", "finished_at", "start_min",
               "end_min", "primary_outcome"]]
    caption = ("**Figure 16. Execution timeline of the complete batch.** Each bar is one agent session in execution "
               "order (controls for A–F first, then each ablation for A–F), from worker start to finish; "
               f"Part 2 sessions are lighter; × marks a primary FAIL. The collection ran {end_total:.1f} min "
               f"in total: {first:.1f} min of one-time startup before the first session, {last - first:.1f} min of "
               "sessions and evaluation, and the remainder for final reporting. Gaps between bars are parent-side "
               "evaluation and bookkeeping.")
    save(fig, "fig16_batch_timeline", 16, "Complete experimental batch execution timeline", data, caption)


def fig17(ctx, save):
    s = ctx["frames"]["03_session_results"].copy()
    for c in ("total_tokens", "model_invocation_seconds"):
        s[c] = pd.to_numeric(s[c], errors="coerce")
    fig, ax = plt.subplots(figsize=(SINGLE, 2.5))
    for cond in CONDITIONS:
        for part, marker in ((1, "o"), (2, "s")):
            d = s[(s.condition == cond) & (s.part == part)]
            ok = d.primary_outcome == "PASS"
            ax.scatter(d[ok].total_tokens / 1000, d[ok].model_invocation_seconds, s=13, marker=marker, color=COLORS[cond], lw=0.4)
            ax.scatter(d[~ok].total_tokens / 1000, d[~ok].model_invocation_seconds, s=13, marker=marker,
                       facecolor="white", edgecolor=COLORS[cond], lw=0.8)
    rho = s[["total_tokens", "model_invocation_seconds"]].corr(method="spearman").iloc[0, 1]
    ax.set_xlabel("Total tokens per session (thousands)")
    ax.set_ylabel("LLM request time per session (s)")
    handles = [Patch(color=COLORS[c], label=LABELS[c]) for c in CONDITIONS] + _STRIP_LEGEND[:3]
    ax.legend(handles=handles, fontsize=5.4, loc="upper left", ncol=2)
    data = s[["experiment", "condition", "part", "primary_outcome", "total_tokens", "model_invocation_seconds", "returned_model_turns"]]
    caption = ("**Figure 17. Token consumption, LLM time and outcome per session.** Each point is one session "
               "(colour = condition, circle/square = Part 1/2, open = primary FAIL). LLM time rises with tokens "
               f"because both scale with the number of turns (Spearman ρ = {rho:.2f}, n = 60 sessions; "
               "descriptive). Failures cluster at low token use (no-tools, no-memory Part 2 sessions that stop early) "
               "except the no-schema task C sessions, which used tokens comparable to successful sessions.")
    save(fig, "fig17_tokens_latency_outcome", 17, "Relationship between token consumption, latency and outcome", data, caption)


def fig18(ctx, save):
    b = ctx["stats"]["binary_outcomes"]
    p = ctx["stats"]["paired_differences_vs_control"]
    comps = CONDITIONS[1:]
    cols = [("Δ Part 1 success\n(pp)", lambda c: b[(b.outcome == "part1_primary_pass") & (b.condition == c)].difference_vs_control_pp.iloc[0], 100),
            ("Δ Part 2 success\n(pp)", lambda c: b[(b.outcome == "part2_primary_pass") & (b.condition == c)].difference_vs_control_pp.iloc[0], 100),
            ("Part 1 turns\n(median ratio)", lambda c: p[(p.metric == "returned_model_turns") & (p.condition == c) & (p.part == 1)].median_ratio_ablation_to_control.iloc[0], None),
            ("Part 1 input tokens\n(median ratio)", lambda c: p[(p.metric == "input_tokens") & (p.condition == c) & (p.part == 1)].median_ratio_ablation_to_control.iloc[0], None),
            ("Part 1 agent time\n(median ratio)", lambda c: p[(p.metric == "total_agent_loop_seconds") & (p.condition == c) & (p.part == 1)].median_ratio_ablation_to_control.iloc[0], None)]
    rows = []
    vals = np.zeros((len(comps), len(cols)))
    labs = np.empty((len(comps), len(cols)), dtype=object)
    for i, c in enumerate(comps):
        for j, (name, fn, scale) in enumerate(cols):
            v = float(fn(c))
            rows.append({"ablation": c, "measure": name.replace("\n", " "), "value": v})
            vals[i, j] = v / scale if scale else (v - 1)  # signed effect for colour: pp/100 or ratio-1
            labs[i, j] = f"{v:+.0f}" if scale else f"{v:.2f}×"
    data = pd.DataFrame(rows)
    fig, ax = plt.subplots(figsize=(DOUBLE * 0.8, 1.9))
    # Success columns: red scale for loss. Efficiency ratios: neutral grey scale by |log2 ratio| (direction is not
    # a quality judgement: fewer turns without tools means fewer available actions, not better efficiency).
    from matplotlib import cm
    rgba = np.zeros((len(comps), len(cols), 4))
    for i in range(len(comps)):
        for j, (_, _, scale) in enumerate(cols):
            if scale:
                rgba[i, j] = cm.Reds(min(1.0, abs(vals[i, j])) * 0.85 + (0.05 if vals[i, j] else 0.0))
            else:
                rgba[i, j] = cm.Greys(min(1.0, abs(np.log2(vals[i, j] + 1))) * 0.8 + 0.05)
    ax.imshow(rgba, aspect="auto")
    for i in range(len(comps)):
        for j, (_, _, scale) in enumerate(cols):
            dark = abs(vals[i, j]) > 0.6 if scale else abs(np.log2(vals[i, j] + 1)) > 0.65
            ax.text(j, i, labs[i, j], ha="center", va="center", fontsize=6.6, color="white" if dark else "#222222")
    ax.axvline(1.5, color="white", lw=3)
    ax.set_yticks(range(len(comps)))
    ax.set_yticklabels([f"Without {ABLATED[c]}" for c in comps])
    for tl, c in zip(ax.get_yticklabels(), comps):
        tl.set_color(COLORS[c])
        tl.set_weight("bold")
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels([n for n, _, _ in cols], fontsize=6.4)
    ax.xaxis.tick_top()
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    caption = ("**Figure 18. Summary of component contributions.** Rows: single-component ablations; columns: change "
               "in primary success relative to the control (percentage points, n = 6 tasks) and median task-matched "
               "ratios (ablation/control) of Part 1 LLM turns, input tokens and agent-loop time (n = 6 pairs). Red "
               "shading shows lost success; grey shading shows how far a ratio lies from 1 in either direction and "
               "implies no judgement of better or worse. Fewer turns without tools reflect fewer available actions. "
               "Tools are needed to execute the task and memory to reproduce it across sessions. Removing the schema "
               "lost one task (C) through a text-reader misparse. Its Part 1 medians are close to 1, but the overhead "
               "is concentrated in tasks E and F, where 4 and 5 plans were refused (up to 4.2× input tokens). "
               "Removing skills changed neither success nor the normalized configurations, because the control "
               "never called read_skill. Agent-loop time includes simulator runtime and is a single noisy "
               "measurement. One trial per cell; descriptive only.")
    save(fig, "fig18_component_summary", 18, "Component-specific scientific contribution summary", data, caption)


FIGURES = [fig01, fig02, fig03, fig04, fig05, fig06, fig07, fig08, fig09, fig10, fig11, fig12, fig13, fig14, fig15,
           fig16, fig17, fig18]


def run(ctx: dict, only: list[str] | None = None) -> dict:
    out = ctx["output"] / "04_figures"
    save = Saver(out, ctx.get("skip_tiff", False))
    errors = {}
    for fn in FIGURES:
        if only and fn.__name__ not in only:
            continue
        try:
            fn(ctx, save)
        except Exception as exc:  # keep going; record the omission
            LOG.exception("figure %s failed", fn.__name__)
            errors[fn.__name__] = repr(exc)
            plt.close("all")
    index = pd.DataFrame(save.index).sort_values("requested_figure") if save.index else pd.DataFrame()
    if not only:
        write_csv(index, out / "figure_index.csv")
        lines = ["# Figure captions", "",
                 "Main-text figures: " + ", ".join(MAIN) + ". All others are supplementary.", ""]
        for _, r in index.iterrows():
            lines += [f"## {r['name']} ({r.collection})", "", save.captions[r["name"]], ""]
        if errors:
            lines += ["## Figures not generated", ""] + [f"- {k}: {v}" for k, v in errors.items()]
        (out / "figure_captions.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"index": index, "captions": save.captions, "errors": errors}
