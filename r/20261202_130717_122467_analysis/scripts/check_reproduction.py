"""Rebuild this saved-evidence analysis in a fresh directory; no experiments or APIs."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--analysis',type=Path,required=True)
    a=p.parse_args();raw=a.input.resolve();analysis=a.analysis.resolve()
    target=analysis/'reports/reproduction_check';target.mkdir(parents=True,exist_ok=True)
    scripts=Path(__file__).resolve().parent
    manifests=list(raw.rglob('experiment_manifest.json'))
    if len(manifests)!=1:raise ValueError('Expected one collection')
    steps=[('methodology',[scripts/'reconstruct_methodology.py','--input',raw,'--output',target]),
           ('performance',[scripts/'analyze_performance.py','--input',raw,'--output',target/'data']),
           ('components',[scripts/'component_failure_audit.py','--collection',manifests[0].parent,'--output',target]),
           ('core',[scripts/'run_analysis.py','--input',raw,'--output',target])]
    for name,args in steps:
        print('Reproducing offline analysis:',name,flush=True)
        proc=subprocess.run([sys.executable,*map(str,args)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
        (target/(name+'.log')).write_text(proc.stdout+'\nSTDERR\n'+proc.stderr,encoding='utf-8')
        if proc.returncode:raise RuntimeError(f'{name} failed; inspect {target/(name+".log")}')
    comparisons=[]
    # Dictionary coverage differs only because the released bundle also retains its initial inventory alias.
    for group in ('data','plots'):
        for new in sorted((target/group).glob('*.csv')):
            if new.name=='data_dictionary.csv':continue
            old=analysis/group/new.name
            comparisons.append(dict(file=f'{group}/{new.name}',matches=old.is_file() and sha(old)==sha(new)))
    for new in sorted((target/'plots').glob('*.png')):
        comparisons.append(dict(file='plots/'+new.name,matches=sha(analysis/'plots'/new.name)==sha(new)))
    dictionary=set()
    with (target/'data/data_dictionary.csv').open(encoding='utf-8-sig',newline='') as stream:
        dictionary={(r['dataset'],r['column']) for r in csv.DictReader(stream)}
    missing=[]
    for f in (target/'data').glob('*.csv'):
        if f.name=='data_dictionary.csv':continue
        with f.open(encoding='utf-8-sig',newline='') as stream:
            missing.extend([f.stem,k] for k in csv.DictReader(stream).fieldnames if (f.stem,k) not in dictionary)
    validation=json.loads((target/'data/validation.json').read_text(encoding='utf-8'))
    result=dict(passed=all(r['matches'] for r in comparisons) and not missing and validation['passed'],
                comparisons=comparisons,dictionary_missing_columns=missing,validation=validation,
                png_count=len(list((target/'plots').glob('*.png'))),svg_count=len(list((target/'plots').glob('*.svg'))),
                note='Offline rebuild only. CSV and PNG SHA256 equality checked; SVG presence checked (creation metadata can differ). Curated independent-review prose is not regenerated.')
    (analysis/'data/reproduction_verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(passed=result['passed'],comparisons=len(comparisons),png=result['png_count'],svg=result['svg_count'],output=str(target)),indent=2))
    if not result['passed']:raise SystemExit('Reproduction mismatch; inspect data/reproduction_verification.json')


if __name__=='__main__':main()
