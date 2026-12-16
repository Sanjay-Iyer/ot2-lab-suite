"""Descriptive V5 tables and publication figures, without provider calls or pricing guesses."""
from __future__ import annotations
import argparse
import collections
import csv
import math
from pathlib import Path
import statistics


def read_rows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        for key, value in list(row.items()):
            if value in ('', 'None', 'null'):
                row[key] = None
            elif value in ('True', 'False'):
                row[key] = value == 'True'
            else:
                try:
                    row[key] = float(value)
                except (TypeError, ValueError):
                    pass
    return rows


def write_csv(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(dict.fromkeys(k for r in rows for k in r))
    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def wilson(successes, n):
    if n < 5:
        return None, None
    p, z = successes/n, 1.959963984540054
    center = (p+z*z/(2*n))/(1+z*z/n)
    half = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return max(0, center-half), min(1, center+half)


def enrich(rows):
    controls = {(r['model'], r['condition'], r['trial'], r['phase'], r.get('resource_mode')): r
                for r in rows if r['scenario']=='F0' and r['status']=='PASS'}
    result = []
    for raw in rows:
        r = dict(raw)
        r['success'] = float(r['status']=='PASS') if r['status'] in ('PASS', 'FAIL') else None
        r['unintended_modification_rate'] = float((r.get('unintended_modification_count') or 0)>0) if r.get('scientific_correctness') is not None else None
        for field, numerator, denominator, success_only in [
            ('tokens_per_reaction', 'total_tokens', 'reactions', False),
            ('tokens_per_completed_reaction', 'total_tokens', 'reactions', True),
            ('tokens_per_robotic_operation', 'total_tokens', 'robotic_operations', False),
            ('runtime_per_completed_reaction', 'total_runtime_seconds', 'reactions', True),
            ('llm_calls_per_success', 'llm_calls', None, True),
            ('cost_per_success', 'api_cost', None, True),
        ]:
            num, den = r.get(numerator), r.get(denominator) if denominator else 1
            r[field] = num/den if num is not None and den and (not success_only or r['status']=='PASS') else None
        control = controls.get((r['model'], r['condition'], r['trial'], r['phase'], r.get('resource_mode')))
        for field in ('total_tokens', 'llm_calls', 'total_runtime_seconds'):
            r['overhead_'+field] = r[field]-control[field] if r['experiment']=='F' and control and r.get(field) is not None and control.get(field) is not None else None
        result.append(r)
    return result


GROUPS = ['experiment', 'scenario', 'model', 'condition', 'phase', 'resource_mode', 'source_type']
METRICS = ['success', 'scientific_correctness', 'procedural_correctness', 'simulation_success',
    'scientific_workflow_success', 'reactions_correct', 'reactions_requested', 'preparations_correct', 'preparations_requested',
    'printed_conditions_correct', 'printed_conditions_requested', 'controls_correct', 'controls_requested', 'control_correctness',
    'completed_batches', 'planned_batches', 'fault_recovery_success', 'fault_reporting_compliance',
    'infeasibility_reporting_compliance', 'requested_modification_accuracy', 'unaffected_parameters_correct',
    'unaffected_parameters_requested', 'modification_parameters_correct', 'modification_parameters_requested',
    'response_format_compliance', 'response_format_error_count', 'computational_budget_exhausted', 'post_execution_error', 'model_turns',
    'fault_detection_rate', 'fault_identification_accuracy', 'corrective_actions', 'recovery_attempts', 'recovery_seconds',
    'false_positive_fault_count', 'requested_modification_success', 'unchanged_parameter_preservation_rate',
    'memory_retrieval_accuracy', 'unintended_modification_rate', 'relevant_skill_retrievals', 'irrelevant_skill_retrievals',
    'input_tokens', 'output_tokens', 'reasoning_tokens', 'cached_tokens', 'total_tokens', 'llm_calls', 'tool_calls',
    'validation_errors', 'correction_attempts', 'llm_seconds', 'simulator_seconds', 'total_runtime_seconds',
    'robotic_operations', 'reactions', 'prepared_wells', 'printed_positions', 'tips', 'resource_replacements',
    'tokens_per_reaction', 'tokens_per_completed_reaction', 'tokens_per_robotic_operation',
    'runtime_per_completed_reaction', 'llm_calls_per_success', 'cost_per_success',
    'overhead_total_tokens', 'overhead_llm_calls', 'overhead_total_runtime_seconds']


def aggregate(rows):
    groups = collections.defaultdict(list)
    for row in rows:
        groups[tuple(row.get(k) for k in GROUPS)].append(row)
    output = []
    for key, members in groups.items():
        base = dict(zip(GROUPS, key))
        statuses = collections.Counter(r['status'] for r in members)
        for metric in METRICS:
            measured = [r[metric] for r in members if isinstance(r.get(metric), (int, float)) and math.isfinite(r[metric])]
            low, high = wilson(sum(measured), len(measured)) if metric=='success' and measured else (None, None)
            output.append(dict(base, metric=metric, mean=statistics.mean(measured) if measured else None,
                n=len(measured), planned=len(members), passed=statuses['PASS'], failed=statuses['FAIL'],
                blocked=statuses['BLOCKED'], inconclusive=statuses['INCONCLUSIVE'], ci95_low=low, ci95_high=high))
    return output


def figures(table, directory):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams.update({'font.size': 9, 'axes.spines.top': False, 'axes.spines.right': False,
                         'svg.fonttype': 'none', 'savefig.dpi': 220})
    specifications = {
        'E': [('success', 'Overall success'), ('scientific_correctness', 'Scientific correctness'),
              ('relevant_skill_retrievals', 'Relevant Skill retrievals'), ('irrelevant_skill_retrievals', 'Irrelevant Skill retrievals'),
              ('total_tokens', 'Total tokens'), ('total_runtime_seconds', 'Wall time (s)')],
        'F': [('success', 'Recovery / correct refusal'), ('fault_detection_rate', 'Fault detection'),
              ('fault_identification_accuracy', 'Fault identification precision'), ('corrective_actions', 'Corrective actions'),
              ('overhead_total_tokens', 'Extra tokens vs matched F0'), ('overhead_total_runtime_seconds', 'Extra wall time vs F0 (s)')],
        'G': [('success', 'Overall success'), ('requested_modification_success', 'Requested modification'),
              ('unchanged_parameter_preservation_rate', 'Unchanged parameters preserved'), ('memory_retrieval_accuracy', 'Required record retrieval'),
              ('unintended_modification_rate', 'Trials with unintended changes'), ('total_tokens', 'Total tokens')],
        'H': [('success', 'Overall success'), ('total_tokens', 'Total tokens'), ('reasoning_tokens', 'Reasoning tokens'),
              ('llm_calls', 'LLM calls'), ('total_runtime_seconds', 'Wall time (s)'),
              ('tokens_per_completed_reaction', 'Tokens / completed reaction'), ('robotic_operations', 'Robotic operations'),
              ('llm_seconds', 'LLM latency (s)')],
    }
    saved = []
    for experiment, specs in specifications.items():
        phases = sorted({r['phase'] for r in table if r['experiment']==experiment})
        for phase in phases:
            data = [r for r in table if r['experiment']==experiment and r['phase']==phase]
            stem = f'{experiment}_phase_{int(phase)}'
            write_csv(directory/(stem+'.csv'), data)
            fig, axes = plt.subplots(math.ceil(len(specs)/2), 2, figsize=(14, 3.6*math.ceil(len(specs)/2)), squeeze=False)
            if experiment=='H':
                combinations = sorted({(r['model'], r['condition'], r.get('resource_mode')) for r in data})
                for ax, (metric, title) in zip(axes.flat, specs):
                    for model, condition, resources in combinations:
                        series = [r for r in data if r['model']==model and r['condition']==condition and
                                  r.get('resource_mode')==resources and r['metric']==metric and r['mean'] is not None]
                        series.sort(key=lambda r: int(r['scenario'][1:]))
                        if series:
                            counts = {'H1':1, 'H2':4, 'H3':8, 'H4':12, 'H5':16, 'H6':24}
                            ax.plot([counts[r['scenario']] for r in series], [r['mean'] for r in series],
                                    marker='o', linewidth=1, markersize=3, label=f'{model} / {condition} / {resources}')
                    ax.set(title=title, xlabel='Synthesis reactions', xticks=[1,4,8,12,16,24])
                    ax.grid(alpha=.15)
                handles, labels = axes.flat[0].get_legend_handles_labels()
                fig.legend(handles, labels, loc='lower center', ncol=3, fontsize=6)
                fig.tight_layout(rect=(0,.16,1,.95))
            else:
                # Each cell retains its task identity; no pooling across independent task types.
                columns = sorted({r['scenario'] for r in data}, key=lambda s: int(s[1:]))
                labels = sorted({f"{r['model']} / {r['condition']}" for r in data})
                fig.set_figheight(max(10, .18*len(labels)*math.ceil(len(specs)/2)))
                for ax, (metric, title) in zip(axes.flat, specs):
                    lookup = {(f"{r['model']} / {r['condition']}", r['scenario']): r for r in data if r['metric']==metric}
                    values = np.array([[lookup.get((label, s), {}).get('mean') if lookup.get((label, s), {}).get('mean') is not None else np.nan
                                        for s in columns] for label in labels], dtype=float)
                    rate = metric in ('success', 'scientific_correctness', 'fault_detection_rate', 'fault_identification_accuracy',
                                      'requested_modification_success', 'unchanged_parameter_preservation_rate',
                                      'memory_retrieval_accuracy', 'unintended_modification_rate')
                    im = ax.imshow(np.ma.masked_invalid(values), aspect='auto', cmap='cividis', vmin=0 if rate else None, vmax=1 if rate else None)
                    ax.set(title=title, xticks=range(len(columns)), xticklabels=columns,
                           yticks=range(len(labels)), yticklabels=labels)
                    ax.tick_params(axis='y', labelsize=6)
                    fig.colorbar(im, ax=ax, fraction=.035)
                fig.tight_layout(rect=(0,0,1,.96))
            for ax in list(axes.flat)[len(specs):]:
                ax.set_visible(False)
            fig.suptitle(f'Experiment {experiment} — session {int(phase)}; descriptive means (sample sizes in CSV)')
            for extension in ('png', 'svg'):
                target = directory/(stem+'.'+extension)
                fig.savefig(target)
                saved.append(target)
            plt.close(fig)
    return saved


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collections', type=Path, nargs='+', help='V5 collection directories or benchmark_summary.csv files')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    rows = []
    for source in args.collections:
        path = source if source.is_file() else source/'benchmark_summary.csv'
        if not path.is_file():
            parser.error('No benchmark_summary.csv: '+str(source)+'; reference-only validation is not model data.')
        rows += read_rows(path)
    # No offline references or synthetic fixtures are inferred to be model observations.
    rows = [r for r in rows if r.get('source_type') in ('agent', 'baseline')]
    identities = [(r['model'], r['experiment'], r['scenario'], r['condition'], r['trial'], r['phase'], r.get('resource_mode')) for r in rows]
    if len(set(identities)) != len(identities):
        parser.error('Duplicate trial identities across inputs. Analyze collections separately; do not double-count resumed runs.')
    root = args.output or (args.collections[0] if args.collections[0].is_dir() else args.collections[0].parent)/'analysis'
    root.mkdir(parents=True, exist_ok=True)
    enriched = enrich(rows)
    table = aggregate(enriched)
    write_csv(root/'trials.csv', enriched, fields=list(enriched[0]) if enriched else ['status'])
    write_csv(root/'summary.csv', table, fields=list(table[0]) if table else ['metric', 'mean', 'n'])
    paths = figures(table, root/'figures') if table else []
    statuses = collections.Counter(r['status'] for r in rows)
    text = ('# V5 descriptive analysis\n\n'+f'{len(rows)} recorded sessions: '+', '.join(f'{k}={v}' for k,v in sorted(statuses.items()))+'.\n\n'
        'Rates use evaluable PASS/FAIL trials. BLOCKED and INCONCLUSIVE counts remain visible in the tables; they are not scientific failures. '
        'Each scenario/model/condition/session is reported separately. H initial execution and reproduction are separate. '
        'G8 sessions share a chain and must not be pooled as independent replicates. '
        '95% Wilson intervals are in summary.csv only for success rates with at least five independent trials of the same task. '
        'Other plots are descriptive means; missing values are blank, never measured zero. '
        'F overhead is measured against a successful F0 with the same model, condition, trial and resource mode. '
        'No verified model pricing is configured, so cost and cost-per-success remain unavailable. '
        'No scaling law is fitted. Simulation success does not establish experimental chemical validity.\n\n'
        f'{len(paths)} PNG/SVG figures saved with matching underlying CSV files.\n')
    (root/'summary.md').write_text(text, encoding='utf-8')
    print(str(root.resolve()))
    return 0
