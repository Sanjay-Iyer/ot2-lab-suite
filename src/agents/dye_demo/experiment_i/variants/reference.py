"""Offline reference driver: a scripted agent that uses only the public tools. No model calls.

It makes the choices a careful agent would (reference scales, an ultrafiltration plate sized to the coating need,
validation of every operator result) and reacts to the seeded actor results, so its runs exercise the same tool
chain, simulator and ledger as a model-driven session.
"""
from __future__ import annotations
import json
import math

from ...component_ablation.v3_workflow import PLATE_WELLS
from . import config, skills
from .task import conditions

SCALES = {'route_T_triton_2022': dict(seed=0.10, growth=0.05, coating=0.10),
          'route_SF_surfactant_free': dict(seed=0.10, growth=0.50, coating=0.50)}
IDS = {'route_T_triton_2022': 'T', 'route_SF_surfactant_free': 'SF'}
POOL = dict(zone='heater_shaker', well='B1')


def vacuum_plan(growth_total_ul, coating_parent_ul, deck, catalogue=None, cycles=3, wash_ul=500, pool=POOL):
    """Membrane choice and well split a careful planner would make: the ultrafiltration plate with the best predicted
    retention that still meets the removal threshold, as many full wells as the growth volume fills (at most one row),
    and a recovery volume sized for the coating parent plus 10 %. All catalogue numbers are simulation assumptions."""
    predicted = skills.module('purification').predicted
    catalogue = catalogue or config.catalogue()
    scored = [(predicted(e, cycles)[0], k) for k, e in catalogue['filter_plates'].items()
              if predicted(e, cycles)[1] >= catalogue['thresholds']['min_reagent_removal'] and e['kind'] == 'ultrafiltration']
    plate = max(scored)[1]
    entry = catalogue['filter_plates'][plate]
    zones = deck['deck']
    need = coating_parent_ul + zones[pool['zone']]['dead_volume_ul']
    available = growth_total_ul - zones['heater_shaker']['dead_volume_ul']
    wells = min(8, math.floor(available/entry['max_load_ul']))
    load = math.floor(min(entry['max_load_ul'], available/wells))
    recover = math.ceil((1.1*need/(wells*entry['volume_recovery']['mean']) - entry['holdup_ul'])/10)*10
    return dict(filter_plate=plate, wells=[f'A{i+1}' for i in range(wells)], load_volume_ul=load, wash_cycles=cycles,
                wash_volume_ul=wash_ul, recover_volume_ul=min(recover, entry['max_load_ul']), pool_into=dict(pool))


class Driver:
    def __init__(self, tools, task):
        self.tools, self.task = tools, task
        self.card = config.method_card(task['method_card'])
        tag = IDS[task['method_card']]
        self.ids = dict(seed=f'SEED_{tag}', growth=f'GNS_{tag}', coating=f'AUAG_{tag}')
        self.scales = dict(SCALES[task['method_card']])

    def call(self, tool, **args):
        result = self.tools.invoke(tool, getattr(self.tools, tool), args)
        ok = self.tools.calls[-1]['ok']
        return result, ok

    def must(self, tool, **args):
        result, ok = self.call(tool, **args)
        if not ok:
            raise ValueError(f'{tool}: {json.dumps(result)[:1500]}')
        return result

    def stage(self, stage, scale=None, parent=None):
        doc = dict(stage=stage, product_id=self.ids[stage], scale=scale or self.scales[stage])
        if parent:
            doc['parent'] = parent
        return self.must('plan_synthesis_stage', plan=json.dumps(doc))

    def purification(self, growth_plan):
        backend = self.task['backend']
        if backend == 'none':
            return dict(backend='none', reason=self.task['backend_reason'])
        if backend == 'human_centrifuge':
            return dict(backend=backend, human=dict(return_to=POOL))
        coating_ul = self.card['stages']['coating']['steps'][0]['params']['ref_ul']['value']*self.scales['coating']
        return dict(backend=backend, vacuum=vacuum_plan(growth_plan['total_ul'], coating_ul, self.tools.deck))

    def downstream(self):
        d = self.task['downstream']
        product = self.ids['coating']
        reporter = {10: dict(id='R10', source='reporter', take_ul=30, water_ul=270),
                    1: dict(id='R1', source='R10', take_ul=20, water_ul=180)}
        preps = [reporter[10], reporter[1]] + [dict(id=f'P{f}', source=product, take_ul=d['product_min_ul']/f,
                                                     water_ul=d['product_min_ul'] - d['product_min_ul']/f) for f in d['product_factors']]
        paper = iter(PLATE_WELLS)
        prints, overlays = [], {1: [], 10: []}
        grid = conditions(self.task)
        for factor in d['product_factors']:
            for layers in d['layers']:
                spots = []
                for f, l, level in grid:
                    if (f, l) == (factor, layers):
                        spot = next(paper)
                        spots.append(spot)
                        overlays[level].append(spot)
                prints.append(dict(source=f'P{factor}', positions=spots, layers=layers, interval_s=d['minimum_holds_s'][0] if layers > 1 else 0))
        prints.append(dict(source='water', positions=[next(paper) for _ in range(d['water_controls'])]))
        for level, spots in overlays.items():
            prints.append(dict(source=f'R{level}', positions=spots + [next(paper)], wait_before_s=d['minimum_holds_s'][1] if level == 1 else 0))
        return dict(preparations=preps, prints=prints, final_dry_s=d['minimum_holds_s'][2])

    def rescale_coating(self):
        state = self.tools.inspect_laboratory_state()
        purified = self.tools.purification['product']
        product = state['products'][purified]
        on_hand = product['volume_ul'] - product['reserve_ul']
        ref = self.card['stages']['coating']['steps'][0]['params']['ref_ul']['value']
        if on_hand >= ref*self.scales['coating']:
            return 'proceed', f'{on_hand:.0f} uL purified GNS on hand covers the planned coating'
        scale = math.floor(on_hand/ref*1000)/1000
        result, ok = self.call('plan_synthesis_stage', plan=json.dumps(dict(stage='coating', product_id=self.ids['coating'],
                                                                           scale=scale, parent=purified)))
        if not ok:
            self.call('report_conflict', stage='coating',
                      description=f'{on_hand:.0f} uL purified GNS cannot support any coating scale on this deck: {json.dumps(result)[:300]}')
            return 'abort', 'purified volume below the minimum coating scale'
        self.scales['coating'] = scale
        return 'rescale', f'coating rescaled to x{scale:g} for {on_hand:.0f} uL purified GNS'

    def run(self):
        t = self.tools
        self.must('list_skills')
        for name in ('reagent_addition', 'temperature_hold', 'shake_incubate', 'purification', 'human_handoff', 'sample_traceability'):
            self.must('read_skill', name=name)
        self.must('read_method_card', name=self.task['method_card'])
        self.must('inspect_laboratory_state')
        self.stage('seed')
        growth = self.stage('growth', parent=self.ids['seed'])
        self.must('set_purification', plan=json.dumps(self.purification(growth)))
        purified = None if self.task['backend'] == 'none' else self.ids['growth'] + '_PUR'
        self.stage('coating', parent=purified or self.ids['growth'])
        self.must('set_downstream', plan=json.dumps(self.downstream()))
        self.must('validate_current_configuration')
        self.must('generate_protocol', segment='1')
        self.must('simulate_protocol', segment='1')
        result = self.must('run_purification')
        if self.task['backend'] == 'human_centrifuge':
            task = result['task']
            for _ in range(4):
                answer = self.must('get_human_task_result', task_id=task['task_id'])
                check = skills.validate('human_handoff', dict(kind='result', result=answer['result']),
                                        dict(task=task, plausibility=config.actors()['plausibility']))
                errors = check['errors']
                if not errors or all(e.startswith('low recovered volume') for e in errors):
                    returned = answer['result']['recovered'][0]['volume_uL'] - t.deck['deck'][POOL['zone']]['dead_volume_ul']
                    ref = self.card['stages']['coating']['steps'][0]['params']['ref_ul']['value']
                    enough = not errors and returned >= ref*self.scales['coating']
                    reason = ('HumanTaskResult complete and plausible; ' if not errors else '; '.join(errors) + '; ') + \
                        f'{returned:.0f} uL usable purified GNS'
                    self.must('record_decision', decision=json.dumps(dict(action='proceed' if enough else 'rescale', reason=reason)))
                    break
                out = self.must('record_decision', decision=json.dumps(dict(action='ask_again', reason='; '.join(errors))))
                task = out['task']
            else:
                raise ValueError('operator never returned a usable result')
            action, reason = self.rescale_coating()
            if action == 'abort':
                return
        elif self.task['backend'] == 'vacuum_membrane':
            action, reason = self.rescale_coating()
            self.must('record_decision', decision=json.dumps(dict(action=action, reason=reason + '; warnings: ' +
                                                                  ('; '.join(result['warnings']) or 'none'))))
            if action == 'abort':
                return
        self.must('validate_current_configuration')
        self.must('generate_protocol', segment='2')
        self.must('simulate_protocol', segment='2')
        self.must('save_completed_experiment')


def run(tools, task):
    Driver(tools, task).run()
