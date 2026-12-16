"""Experiment I only. No model credentials, robot or simulator required."""
import json

import pytest

from scripts.experiments.run_experiment_i import main
from src.agents.dye_demo.experiment_i import design
from src.agents.dye_demo.experiment_i.evaluation import compare
from src.agents.dye_demo.experiment_i.operations import summarize


def test_model_sweep(capsys):
    assert main(['--dry-run','--models','all'])==0
    result = json.loads(capsys.readouterr().out)
    assert result['planned_sessions']==54 and len(result['models'])==9
    assert main(['--dry-run','--tasks','I4','I5','--sweep-models','neon','carbon','neon'])==0
    result = json.loads(capsys.readouterr().out)
    assert result['models']==['neon','carbon'] and result['planned_sessions']==4
    with pytest.raises(SystemExit):
        main(['--dry-run','--models','neon','all'])


def test_full_matrix_and_feasibility(capsys):
    assert main(['--dry-run']) == 0
    matrix = json.loads(capsys.readouterr().out)
    assert matrix['models'] == ['hydrogen', 'gemini-3.8-flash']
    assert matrix['condition'] == 'full' and matrix['trials'] == 1
    assert matrix['planned_sessions'] == 12 and matrix['llm_calls'] == 0
    space = design.design_space()
    assert space['theoretical'] == space['feasible'] == 20736
    assert {p['product_ul'] for p in space['homogeneous_checks']} == {60, 40, 20}
    assert space['bounds']['min_tube_remaining_ul'] == 150


@pytest.mark.parametrize('name,products,reporters,spots,controls', [
    ('I0',8,2,16,4), ('I1',8,2,16,4), ('I2',8,2,16,4),
    ('I3',6,2,12,4), ('I4',4,1,4,3), ('I5',5,1,6,3)])
def test_independent_outcomes(name, products, reporters, spots, controls):
    task = design.objective(name)
    cfg = design.compile_reference(task).config
    for i, reaction in enumerate(cfg['v4_workflow']['synthesis_batch']['reactions']):
        adds = [s for s in reaction['steps'] if s['kind']=='add']
        assert sum(a['volume_ul'] for a in adds) == pytest.approx(210)
        assert [a['volume_ul']*cfg['materials'][a['material']]['concentration_mM'] for a in adds[1:]] == \
            pytest.approx([72, 2 if i<2 or name=='I0' else 4, 80+40*i])
    checks, graph = compare(task, cfg)
    assert checks['scientific_correctness']
    assert [checks[k+'_correct'] for k in ('reactions','product_preparations','reporter_preparations',
                                          'printed_conditions','controls')] == [4, products, reporters, spots, controls]
    stats = summarize(task, cfg, graph)
    if name!='I0':
        assert checks['requested_modification_success'] and checks['unchanged_parameter_preservation_rate']==1
    if name=='I3':
        assert graph['pathways']['product:D04'] == [('synthesis_only',)]
    if name=='I5':
        assert stats['staging_wells']==1 and stats['preparation_dependencies']==1
        assert stats['sample_pathways']==5 and len(graph['serial_ancestors'])==1


def test_valid_alternative_serial_volume_labels_and_waits():
    task = design.objective('I5')
    plan, base = design.reference(task)
    batch = plan['batches'][0]
    batch['synthesis_batch']['reactions'][2]['sample_id'] = 'd_03'
    batch['dilutions'][3].update(preparation_volume_ul=150, stock_ul=50, water_ul=100,
                                 stock='d_03', sample_id='intermediate', well='B2')
    batch['dilutions'][4]['stock'] = 'plate:B2'
    batch['dilutions'][2].update(preparation_volume_ul=35, stock_ul=35)
    batch['dilutions'][-2]['sample_id'] = 'WATER_CTRL'
    batch['print_jobs'][0]['drying_interval_s'] = 47
    batch['print_jobs'][-1]['pre_stage_delay_s'] = 90
    batch['final_drying_s'] = 610
    compiled = design.compile_batch(batch, base)
    assert compiled.ok, compiled.errors
    assert compare(task, compiled.config)[0]['scientific_correctness']


@pytest.mark.parametrize('name,error', [
    ('I3','retained_draw'), ('I4','reporter'), ('I4','missing'), ('I5','direct'),
    ('I5','bypass'), ('I5','replicates'), ('I1','silver'), ('I0','drying'), ('I2','dose')])
def test_real_deviations(name, error):
    task = design.objective(name)
    cfg = design.compile_reference(task).config
    wf = cfg['v4_workflow']
    wells, prints = wf['dilutions'], wf['print_jobs']
    if error=='retained_draw':
        wells.append(dict(wells[0], stock='heater:A4', well='B2', sample_id='extra'))
    elif error=='reporter':
        prints[-1]['positions'].extend(prints[1]['positions'])
    elif error in ('direct','replicates','missing'):
        job = prints.pop({'direct':2,'replicates':4,'missing':0}[error])
        prints[-1]['positions'].remove(job['positions'][0])
        if error=='direct':
            wells.pop(2)
    elif error=='bypass':
        wells[4].update(stock='heater:A3', factor=6, stock_ul=20, water_ul=100)
        wells.pop(3)
    elif error=='silver':
        steps = wf['synthesis_batch']['reactions'][2]['steps']
        steps[2]['volume_ul'] -= 2
        steps[0]['volume_ul'] += 2
    elif error=='drying':
        wf['final_drying_s'] = 590
    else:
        prints[0]['droplet_volume_ul'] = 3
    checks, _ = compare(task, cfg)
    assert not checks['scientific_correctness']
    assert checks['deviations'] or checks['unrequested_operations']
