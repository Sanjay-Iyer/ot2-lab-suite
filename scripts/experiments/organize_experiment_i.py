"""Split a finished Experiment I collection into a full debug archive and portable paper data."""
import argparse
import csv
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.agents.dye_demo.benchmark_v5.analysis import write_csv


# Explicit lists keep new provider traces, build files and worker logs out of paper exports.
DESIGN = ('design_space.json', 'design_space.md', 'objectives.json', 'requests.json',
          'conventional_comparison.csv', 'measurement_notes.md', 'i6_design_space.json', 'i6_frozen.json')
VARIANTS = ('i6_variants_objectives.json', 'i6_variants_requests.json', 'i6_variants_frozen.json')
SESSION = ('evaluation.json', 'variant_metrics.json', 'configuration.json', 'run_record.json',
           'config.json', 'workflow.json', 'products.json', 'processes.json', 'edges.json',
           'paper.json', 'stages.json', 'segment_submission_seconds.json')
USAGE = ('input_tokens', 'output_tokens', 'cached_tokens', 'reasoning_tokens', 'total_tokens',
         'model_turns', 'api_retries', 'llm_seconds', 'simulator_seconds', 'total_runtime_seconds')


def copy_files(source, target, names):
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        if (source/name).is_file():
            shutil.copy2(source/name, target/name)


def export_paper(raw, paper):
    """Export only completed collections. Keep failed and inconclusive rows, including startup failures."""
    if paper.exists():
        raise FileExistsError(f'Paper folder already exists: {paper}')
    manifest = json.loads((raw/'run_manifest.json').read_text(encoding='utf-8'))
    if not manifest.get('finished_at') or not manifest.get('version', '').startswith('nanodrop-I'):
        raise ValueError('Select a finished Experiment I collection.')
    with (raw/'benchmark_summary.csv').open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    if not rows or len(rows) != manifest['planned_sessions']:
        raise ValueError('Incomplete session table.')
    # Never follow the machine-specific absolute paths from the original CSV.
    folders = {p.relative_to(raw).as_posix(): p for p in raw.glob('experiment_I/*/full/*/trial_*/session_1')}
    with TemporaryDirectory(dir=paper.parent) as tmp:
        out = Path(tmp)/'paper'
        names = ['run_manifest.json']
        if any(row['scenario'].startswith('I6-') for row in rows):
            names.extend(VARIANTS)
        if any(not row['scenario'].startswith('I6-') for row in rows):
            names.extend(DESIGN)
        copy_files(raw, out, names)
        for path in (raw/'analysis').rglob('*'):
            if path.is_file() and path.suffix.lower() in {'.csv', '.svg', '.png', '.pdf', '.md'}:
                copy_files(path.parent, out/path.parent.relative_to(raw), [path.name])
        for row in rows:
            rel = f"experiment_I/{row['model']}/full/{row['scenario']}/trial_{int(row['trial']):03d}/session_1"
            folder = folders.pop(rel, None)
            if not folder or not (folder/'evaluation.json').is_file():
                raise ValueError(f'Missing or duplicate session: {rel}')
            copy_files(folder, out/rel, SESSION)
            row['folder'] = rel
            results = folder/'results.json'
            if results.is_file():
                metrics = json.loads(results.read_text(encoding='utf-8')).get('metrics') or {}
                for key in (*USAGE, 'provider_api_requests'):
                    column = 'llm_calls' if key == 'provider_api_requests' else key
                    if not row.get(column):
                        row[column] = metrics.get(key)
        write_csv(out/'benchmark_summary.csv', rows)
        out.rename(paper)


def organize(collection):
    """Keep older collections intact. A new-layout collection can also finish an interrupted export."""
    if (collection/'debug'/'run_manifest.json').is_file():
        export_paper(collection/'debug', collection/'paper')
        return collection
    target = collection.with_name(collection.name + '_organized')
    if target.exists():
        raise FileExistsError(f'Organized collection already exists: {target}')
    with TemporaryDirectory(dir=collection.parent) as tmp:
        staged = Path(tmp)/'collection'
        staged.mkdir()
        export_paper(collection, staged/'paper')
        shutil.copytree(collection, staged/'debug')
        staged.rename(target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collection', type=Path, help='Finished Experiment I timestamp folder.')
    args = parser.parse_args()
    try:
        output = organize(args.collection.resolve())
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print('Paper data:', output/'paper')
    print('Full debug archive:', output/'debug')


if __name__ == '__main__':
    main()
