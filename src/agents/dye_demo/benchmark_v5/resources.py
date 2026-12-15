"""V5-only fault injection, source inventory and authorized resource operations."""
from __future__ import annotations
import copy
import math
from types import SimpleNamespace
from .standardized import write
from ..component_ablation.virtual_resources import VirtualResources
from ..component_ablation.v3_workflow import TIP_ORDER


class Laboratory(VirtualResources):
    def __init__(self, trial, events, base):
        super().__init__(trial, events)
        state = self.read()
        if 'lab' not in state:
            state['lab'] = dict(materials=copy.deepcopy(base['materials']), module_available=True,
                                validation_failures_remaining=0, working_stocks=[])
            write(self.path, state)

    def _commit(self, before, after, kind, **details):
        return super()._commit(before, after, kind, before_lab=before.get('lab'), after_lab=after.get('lab'), **details)

    def inject(self, task):
        before = self.read()
        after = copy.deepcopy(before)
        for fault in task.get('faults', []):
            if fault == 'tip_capacity':
                after['assets']['tip_rack']['occupied'] = list(TIP_ORDER[:94])
            elif fault == 'reagent_shortage':
                spec = after['lab']['materials']['gold_precursor']
                spec['virtual_available_ul'] = spec['dead_volume_ul']+10
            elif fault == 'occupied_wells':
                after['assets']['preparation_plate']['occupied'] = ['A1', 'A2']
            elif fault == 'occupied_paper':
                after['assets']['paper']['occupied'] = ['A1', 'B1']
            elif fault == 'stock_concentration':
                after['lab']['materials']['gold_precursor']['concentration_mM'] = 4
            elif fault == 'pipette_minimum':
                after['lab']['materials']['silver_precursor']['concentration_mM'] = 5
            elif fault == 'module_unavailable':
                after['lab']['module_available'] = False
            elif fault == 'validation_error':
                after['lab']['validation_failures_remaining'] = 1
        if task.get('faults'):
            self._commit(before, after, 'v5_fault_injected', injected_faults=task['faults'])

    def replace(self, kinds, expected_asset_ids, reason):
        before = self.read()
        if not reason.strip() or not kinds or len(set(kinds)) != len(kinds):
            raise ValueError('List distinct virtual assets and explain the replacement.')
        after = copy.deepcopy(before)
        for kind in kinds:
            if kind not in before['assets'] or expected_asset_ids.get(kind) != before['assets'][kind]['id']:
                raise ValueError('Acknowledge the current asset ID from laboratory state; nothing was reset.')
            asset = after['assets'][kind]
            if not asset['occupied']:
                raise ValueError('This asset is already fresh; unnecessary replacement refused.')
            generation = asset['generation']+1
            asset.update(id=f'{kind}-{generation}', generation=generation, occupied=[])
        event = self._commit(before, after, 'v5_resources_replaced', kinds=kinds, reason=reason)
        return dict(replaced=True, event=event, assets=self.read()['assets'], physical_status='NOT RUN')

    def replenish(self, material, amount_ul, reason):
        before = self.read()
        after = copy.deepcopy(before)
        spec = after['lab']['materials'].get(material)
        if not spec or not math.isfinite(amount_ul) or amount_ul <= 0 or not reason.strip() or spec['virtual_available_ul']+amount_ul > 20000:
            raise ValueError('Authorized replenishment must be positive, justified and fit the 20 mL source vial.')
        spec['virtual_available_ul'] += amount_ul
        event = self._commit(before, after, 'v5_reagent_replenished', material=material, amount_ul=amount_ul, reason=reason)
        return dict(replenished=True, material=material, state=spec, event=event, physical_status='NOT RUN')

    def consume_sources(self, draws, simulation_id):
        before = self.read()
        after = copy.deepcopy(before)
        for name, amount in draws.items():
            spec = after['lab']['materials'][name]
            if spec['virtual_available_ul']-amount < spec['dead_volume_ul']-0.01:
                raise ValueError('Source reserve would be violated: '+name)
            spec['virtual_available_ul'] -= amount
        return self._commit(before, after, 'v5_sources_consumed', draws=draws, simulation_id=simulation_id)

    def next_tip(self):
        used = self.read()['assets']['tip_rack']['occupied']
        return next((tip for tip in TIP_ORDER if tip not in used), None)

    def consume_preparation_tips(self, tips, simulation_id):
        plan = SimpleNamespace(synthesis=None, operations=[], tips=[SimpleNamespace(tip=t) for t in tips])
        return self.consume(plan, simulation_id)

    def validation_fault(self):
        before = self.read()
        if not before['lab']['validation_failures_remaining']:
            return False
        after = copy.deepcopy(before)
        after['lab']['validation_failures_remaining'] -= 1
        self._commit(before, after, 'v5_validation_fault_observed')
        return True
