#!/usr/bin/env python3
"""Offline report finalization from saved evidence. No model or simulator calls."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import sys
import time

REPO=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(REPO))


def regenerate(collection: Path,*,figures=False,correct_part2=False,exporter=None):
    from src.agents.dye_demo.component_ablation.performance_reporting import read_csv,export_study
    from src.agents.dye_demo.component_ablation.standardized_support import sha_file,write_json,now
    root=collection.resolve();manifest_path=root/'experiment_manifest.json'
    original_manifest=manifest_path.read_bytes();manifest=json.loads(original_manifest)
    rows=read_csv(root/'ablation_results.csv')
    if not rows or not manifest.get('experiments'):raise ValueError('No saved modular trial results found.')
    protected={}
    for row in rows:
        trial=(root/row['comparison']).resolve().parent
        if not trial.is_relative_to(root):raise ValueError('Trial evidence path leaves collection.')
        for path in trial.rglob('*'):
            if path.is_file():protected[path]=sha_file(path)
    backup=root/'reporting_recovery'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup.mkdir(parents=True,exist_ok=False)
    (backup/'original_manifest.json').write_bytes(original_manifest)
    # Preserve previous derived exports too. Original session evidence is read only.
    files=[p for p in root.iterdir() if p.is_file() and p!=manifest_path]
    files += [p for d in root.glob('experiment_*') if d.is_dir() for p in d.iterdir() if p.is_file()]
    if (root/'figures').exists():files += [p for p in (root/'figures').rglob('*') if p.is_file()]
    for path in files:
        target=backup/'previous_exports'/path.relative_to(root);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)
    started=time.perf_counter()
    corrections=[];corrected_paths=set()
    if correct_part2:
        from src.agents.dye_demo.component_ablation.evaluation_corrections import correct_part2_reporting
        corrections,corrected_paths=correct_part2_reporting(root,rows,manifest,backup)
    summary=(exporter or export_study)(root,rows,manifest['experiments'],make_figures=figures)
    if any(not p.is_file() or sha_file(p)!=value for p,value in protected.items() if p not in corrected_paths):
        raise ValueError('Session evidence changed during report regeneration; manifest not finalized.')
    seconds=time.perf_counter()-started
    recovery={'completed_at':now(),'seconds':seconds,'figures_requested':bool(figures),
        'figure_generation':summary.get('figure_generation'),
        'original_manifest_sha256':sha_file(backup/'original_manifest.json'),
        'backup_directory':backup.relative_to(root).as_posix(),'protected_files_unchanged':sum(p not in corrected_paths for p in protected),
        'model_calls':0,'simulator_calls':0,'recovery_script_sha256':sha_file(Path(__file__)),
        'scientific_results_recomputed':False,'original_component_hashes_preserved':True,
        'evaluator_corrections_applied':len(corrections)}
    # Keep original collection/scientific timing and outcomes. Recovery is separate.
    summary['offline_reporting_recovery']=recovery
    write_json(root/'STUDY_METRICS.json',summary)
    write_json(backup/'recovery.json',recovery)
    manifest.setdefault('reporting_recoveries',[]).append(recovery)
    manifest['figure_generation']=summary.get('figure_generation')
    manifest['artifact_hashes']={p.relative_to(root).as_posix():sha_file(p) for p in root.rglob('*')
        if p.is_file() and p.name!='experiment_manifest.json'}
    write_json(manifest_path,manifest)
    print(f"Reporting finalized; complete_success={manifest.get('complete_success')}; control_gate_passed={manifest.get('control_gate',{}).get('passed')}; explicit evaluator corrections={len(corrections)}. No LLM or simulation calls.")
    print(f'Evidence: {root}')
    return recovery


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collection',type=Path,required=True)
    parser.add_argument('--figures',action='store_true',help='Opt in to figures; default exports data only.')
    parser.add_argument('--correct-part2-reporting',action='store_true',help='Explicitly correct the modular Part 2 optional-save evaluator bug; preserve original assessments in an audit backup.')
    args=parser.parse_args(argv)
    regenerate(args.collection,figures=args.figures,correct_part2=args.correct_part2_reporting)
    return 0


if __name__=='__main__':raise SystemExit(main())
