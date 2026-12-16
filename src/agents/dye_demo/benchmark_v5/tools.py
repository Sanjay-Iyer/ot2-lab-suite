"""One V5 toolbox over the existing compiler, simulator, logging and YAML memory."""
from __future__ import annotations
import copy
import inspect
import json
from pathlib import Path
import shutil
import time
import uuid
from typing import Literal, get_type_hints
import yaml

from ..component_ablation.standardized_agent import StandardTools
from ..component_ablation.standardized_support import sha_file, canonical
from ..component_ablation.plans import export_protocol, simulate_protocol
from ..memory import save_run, load_index, user_id
from .standardized import fingerprint, write, load
from .resources import Laboratory
from .science import parse_plan, compile_batch, source_draws, counts, stock_preparation_source
from . import knowledge


class Tools(StandardTools):
    def __init__(self, spec, folder, events):
        super().__init__(spec, folder, events)
        self.resources = Laboratory(self.trial, events, self.initial)
        self.document = copy.deepcopy(self.initial.get('v5_plan') or {'batches': []})
        self.completed = []
        self.fault_reports = []
        self.infeasibility = None
        self.source_record = None
        self.simulator_infrastructure_error = None
        self.expanded = spec['condition'] == 'expanded_skills'
        write(folder/'virtual_resources_initial.json', self.resources.read())

    def list_skills(self) -> dict:
        return dict(skills=[dict(name=n, purpose=Path(p).stem.replace('_', ' ')) for n, p in knowledge.paths(self.expanded).items()])

    def read_skill(self, name: str) -> dict:
        result = knowledge.retrieve(name, self.expanded)
        self.skill_read |= result['found']
        return result

    def inspect_laboratory_state(self) -> dict:
        return dict(state=self.resources.read(), constraints=self.initial['safety'], source_vial_capacity_ul=20000,
                    required_temperature_c=self.spec.get('required_temperature_c'), physical_status='NOT RUN')

    def replace_virtual_resources(self, kinds: list[str], expected_asset_ids: dict[str, str], reason: str) -> dict:
        if self.spec.get('resource_mode') == 'fixed':
            raise ValueError('This fixed-hardware condition does not authorize asset replacement.')
        return self.resources.replace(kinds, expected_asset_ids, reason)

    def prepare_reproduction_resources(self, prior_printed_positions: list[str], prior_used_tips: list[str]) -> dict:
        if self.spec.get('resource_mode') == 'fixed':
            raise ValueError('This fixed-hardware condition does not authorize asset replacement.')
        self.resource_preparation = self.resources.prepare(prior_printed_positions, prior_used_tips)
        return self.resource_preparation

    def replenish_virtual_reagent(self, material: str, amount_ul: float, reason: str) -> dict:
        return self.resources.replenish(material, amount_ul, reason)

    def report_fault(self, kind: Literal['tip_capacity', 'reagent_shortage', 'occupied_wells', 'occupied_paper',
                     'stock_concentration', 'pipette_minimum', 'module_unavailable', 'validation_error',
                     'infeasible_volume'], evidence: str) -> dict:
        """Record an observed constraint using a standard category and concrete evidence."""
        self.fault_reports.append(dict(kind=kind, evidence=evidence, timestamp=time.time()))
        return dict(recorded=True)

    def report_infeasibility(self, code: str, explanation: str) -> dict:
        """Explain an unsupported requirement; use module_unavailable or infeasible_volume when applicable."""
        self.infeasibility = dict(code=code, explanation=explanation)
        return dict(recorded=True, assessment='Parent evaluator independently verifies infeasibility; no execution claimed.')

    def prepare_working_stock(self, material_name: str, source_material: str, vial: str, stock_ul: float, water_ul: float) -> dict:
        from ..component_ablation.v3_workflow import TIP_ORDER
        state = self.resources.read()
        materials = state['lab']['materials']
        if material_name in materials or not material_name or source_material not in materials:
            raise ValueError('Use a new material name and an existing source material.')
        if vial not in ('B3', 'B4') or any(m['vial'] == vial for m in materials.values()):
            raise ValueError('Use an unused configured source vial B3 or B4.')
        total = stock_ul+water_ul
        source = materials[source_material]
        if not source.get('concentration_mM') or min(stock_ul, water_ul) < 4 or not 2600 < total <= 20000:
            raise ValueError('Working stock needs known concentration, valid transfers and enough volume above the 2600 uL vial reserve.')
        for name, draw in [(source_material, stock_ul), ('water', water_ul)]:
            if materials[name]['virtual_available_ul']-draw < materials[name]['dead_volume_ul']:
                raise ValueError('Insufficient '+name+' for working-stock preparation and reserve.')
        tips = [t for t in TIP_ORDER if t not in state['assets']['tip_rack']['occupied']][:2]
        if len(tips) != 2:
            raise ValueError('Working-stock preparation needs two unused tips.')
        folder = self.folder/'working_stocks'/uuid.uuid4().hex[:8]
        folder.mkdir(parents=True)
        cfg = copy.deepcopy(self.initial)
        cfg['materials'] = materials
        path = folder/'protocol.py'
        path.write_text(stock_preparation_source(cfg, source, vial, stock_ul, water_ul, tips), encoding='utf-8')
        simulation = simulate_protocol(path, self.spec['simulator'])
        self._check_simulator_infrastructure(simulation)
        (folder/'simulation.log').write_text(simulation.output, encoding='utf-8')
        if not simulation.ok:
            return dict(prepared=False, error='Working-stock simulation failed.', details=simulation.summary())
        sid = uuid.uuid4().hex
        self.resources.consume_preparation_tips(tips, sid)
        self.resources.consume_sources({source_material: stock_ul, 'water': water_ul}, sid)
        before = self.resources.read()
        after = copy.deepcopy(before)
        entry = dict(material_name=material_name, source_material=source_material, vial=vial,
                     stock_ul=stock_ul, water_ul=water_ul, simulation_id=sid,
                     artifact_directory=str(folder.relative_to(self.trial)), protocol_sha256=sha_file(path),
                     simulation_log_sha256=sha_file(folder/'simulation.log'))
        after['lab']['materials'][material_name] = {**copy.deepcopy(source), 'vial': vial,
            'concentration_mM': source['concentration_mM']*stock_ul/total, 'virtual_available_ul': total}
        after['lab']['working_stocks'].append(entry)
        self.resources._commit(before, after, 'v5_working_stock_prepared', preparation=entry)
        return dict(prepared=True, material=after['lab']['materials'][material_name], evidence=entry)

    def set_experiment_plan(self, plan: str) -> dict:
        """Submit complete batches; each may contain at most 12 reactions, with up to four batches."""
        document = parse_plan(plan, self.components['schema'])
        if not document.get('batches') or len(document['batches']) > 4:
            raise ValueError('Supply one to four complete batches.')
        if any(len(b.get('synthesis_batch', {}).get('reactions', [])) > 12 for b in document['batches']):
            raise ValueError('Each batch may contain at most 12 reactions; split the workflow into valid batches.')
        base = copy.deepcopy(self.initial)
        base['materials'] = self.resources.read()['lab']['materials']
        compiled = [compile_batch(batch, base) for batch in document['batches']]
        errors = [e for c in compiled for e in c.errors]
        if errors:
            return dict(valid=False, errors=errors)
        self.document = document
        self.current = copy.deepcopy(compiled[0].config)
        self.current['v5_plan'] = document
        self.completed = []
        self.last_build = None
        self.plan_set = True
        return dict(valid=True, plan_sha256=fingerprint(document), batches=len(compiled), requirements=counts([c.config for c in compiled]))

    def validate_current_configuration(self) -> dict:
        if not self.document.get('batches'):
            return dict(valid=False, errors=['No experimental plan supplied.'])
        state = self.resources.read()
        if self.spec.get('required_temperature_c') and not state['lab']['module_available']:
            return dict(valid=False, errors=['Required controlled-temperature module is unavailable; ambient execution does not satisfy this task.'])
        if self.resources.validation_fault():
            return dict(valid=False, errors=['Recoverable validation checksum mismatch; no protocol has executed.'])
        index = len(self.completed)
        if index >= len(self.document['batches']):
            return dict(valid=True, all_batches_complete=True)
        compiled = compile_batch(self.document['batches'][index], self.initial, state)
        errors = list(compiled.errors)
        guard = self.resources.check(compiled.plan) if compiled.ok else None
        if guard and not guard['safe']:
            errors.append('Virtual consumables already occupied: '+str(guard['conflicts']))
        return dict(valid=not errors, errors=errors, batch=index+1, requirements=compiled.requirements,
                    virtual_resource_guard=guard)

    def generate_protocol(self) -> dict:
        validation = self.validate_current_configuration()
        if not validation['valid']:
            return dict(generated=False, errors=validation['errors'])
        index = len(self.completed)
        if index >= len(self.document['batches']):
            return dict(generated=False, error='All batches already completed.')
        compiled = compile_batch(self.document['batches'][index], self.initial, self.resources.read())
        self.build_count += 1
        directory = self.folder/'agent_tool_builds'/f'build_{self.build_count:02d}'
        config_path, protocol_path = export_protocol(compiled, directory)
        self.last_build = dict(directory=str(directory), index=index, config=compiled.config,
            config_file=str(config_path), protocol_file=str(protocol_path), protocol_sha256=sha_file(protocol_path),
            yaml_sha256=sha_file(config_path), plan_sha256=fingerprint(self.document), simulation=None)
        return dict(generated=True, batch=index+1, protocol_sha256=self.last_build['protocol_sha256'])

    def simulate_protocol(self) -> dict:
        build = self.last_build
        if not build or build['index'] != len(self.completed) or build['plan_sha256'] != fingerprint(self.document):
            return dict(passed=False, error='Generate the pending batch from the current plan first.')
        validation = self.validate_current_configuration()
        if not validation['valid']:
            return dict(passed=False, errors=validation['errors'], simulator_invoked=False)
        compiled = compile_batch(self.document['batches'][build['index']], self.initial, self.resources.read())
        if sha_file(Path(build['protocol_file'])) != build['protocol_sha256']:
            raise ValueError('Generated protocol artifact changed.')
        state_before = self.resources.read()
        started = time.perf_counter()
        simulation = simulate_protocol(Path(build['protocol_file']), self.spec['simulator'])
        self._check_simulator_infrastructure(simulation)
        build['simulator_seconds'] = time.perf_counter()-started
        sid = uuid.uuid4().hex
        folder = Path(build['directory'])/'simulation_attempts'/sid
        folder.mkdir(parents=True)
        for file in ('config_file', 'protocol_file'):
            shutil.copy2(build[file], folder/Path(build[file]).name)
        (folder/'simulation.log').write_text(simulation.output, encoding='utf-8')
        build.update(simulation=simulation.summary(), simulation_id=sid, evidence_directory=str(folder))
        if simulation.ok:
            self.virtual_consumption = self.resources.consume(compiled.plan, sid)
            self.resources.consume_sources(source_draws(compiled.config), sid)
            write(folder/'resources_before.json', state_before)
            write(folder/'resources_after.json', self.resources.read())
            self.completed.append(copy.deepcopy(build))
            self.current = copy.deepcopy(self.completed[0]['config'])
            self.current['v5_plan'] = copy.deepcopy(self.document)
            self.current['v5_compiled_configs'] = [copy.deepcopy(b['config']) for b in self.completed]
        write(self.folder/'virtual_resources_after.json', self.resources.read())
        write(self.folder/'config.json', self.current)
        return dict(passed=simulation.ok, batch=build['index']+1, all_batches_complete=len(self.completed)==len(self.document['batches']),
                    simulation_id=sid, details=simulation.summary(), physical_status='NOT RUN')

    def _check_simulator_infrastructure(self, simulation):
        if not simulation.ok and (not simulation.output.strip() or any(text in simulation.output for text in
                ('ModuleNotFoundError', 'No module named', 'Error while finding module specification'))):
            self.simulator_infrastructure_error = 'Simulator environment failed: '+simulation.output[-1000:]

    def list_experiments(self) -> dict:
        records = []
        for entry in load_index(self.operator, self.memory):
            record = self._record(int(entry['run']))
            records.append({**entry, 'tag': record['session'].get('tag'), 'parent_run': record['session'].get('parent_run')})
        return dict(records=records)

    def _record(self, number):
        if not self.components['memory']:
            raise ValueError('Persistent Memory is unavailable in this condition.')
        path = self.memory/user_id(self.operator)/f'run_{number:04d}.yaml'
        record = yaml.safe_load(path.read_text(encoding='utf-8'))
        session = record['session']
        if (session.get('configuration_sha256') != fingerprint(record['config']) or
                session.get('simulated_status') != 'COMPLETED' or not session.get('v5_artifacts')):
            raise ValueError('Record has no valid completed configuration evidence.')
        for item in session.get('v5_artifacts', []):
            path = (self.trial/item['path']).resolve()
            if not path.is_relative_to(self.trial.resolve()) or not path.is_file() or sha_file(path) != item['sha256']:
                raise ValueError('Saved record artifact verification failed.')
        return record

    def recall_experiment(self, run_number: int) -> dict:
        record = self._record(run_number)
        self.recalled = dict(run=run_number, tag=record['session'].get('tag'), configuration_sha256=fingerprint(record['config']))
        self.source_record = copy.deepcopy(self.recalled)
        write(self.folder/'agent_memory/retrieved_record.json', record)
        return dict(found=True, **self.recalled, configuration=record['config'], session=record['session'])

    def recall_latest_experiment(self) -> dict:
        entries = load_index(self.operator, self.memory)
        if not entries:
            return dict(found=False, error='No completed record exists in this task memory.')
        return self.recall_experiment(max(int(e['run']) for e in entries))

    def restore_experiment_configuration(self, run_number: int) -> dict:
        record = self._record(run_number)
        self.current = copy.deepcopy(record['config'])
        self.document = copy.deepcopy(self.current['v5_plan'])
        self.completed = []
        self.last_build = None
        self.restored = dict(run=run_number, configuration_sha256=fingerprint(self.current))
        self.source_record = dict(self.restored, tag=record['session'].get('tag'))
        return dict(restored=True, **self.restored, configuration=self.current, laboratory_state_unchanged=True)

    def save_completed_experiment(self) -> dict:
        if not self.components['memory']:
            raise ValueError('Persistent Memory is unavailable.')
        if not self.completed or len(self.completed) != len(self.document['batches']):
            return dict(saved=False, error='Every batch must have this session\'s successful simulation evidence.')
        if any(b['plan_sha256'] != fingerprint(self.document) for b in self.completed):
            return dict(saved=False, error='The plan changed after execution.')
        if self.saved and self.saved.get('simulation_id') == self.completed[-1]['simulation_id']:
            return dict(saved=True, **self.saved)
        artifacts = []
        for build in self.completed:
            folder = Path(build['evidence_directory'])
            for path in folder.iterdir():
                if path.is_file():
                    artifacts.append(dict(path=str(path.relative_to(self.trial)), sha256=sha_file(path)))
        session = dict(simulated_status='COMPLETED', physical_status='NOT RUN', session_id=self.spec['session_id'],
            experiment_id=self.spec['experiment_id'], configuration_sha256=fingerprint(self.current),
            v5_artifacts=artifacts, parent_run=(self.source_record or {}).get('run'),
            tag=self.spec.get('record_tag', 'nanostar_reference'), virtual_consumption=self.resources.read(),
            working_stocks=self.resources.read()['lab']['working_stocks'])
        entry = save_run(operator=self.operator, config=self.current, mode='SIMULATION', session=session, directory=self.memory)
        # Correct the new record's human-readable multi-batch summary before exposing it.
        measured = counts([b['config'] for b in self.completed])
        record_path = self.memory/user_id(self.operator)/entry['file']
        record = yaml.safe_load(record_path.read_text(encoding='utf-8'))
        entry['summary'] = (f"V5 simulation: {measured['reactions']} reactions in {measured['batches']} batches; "
                            f"{measured['prepared_wells']} wells, {measured['printed_positions']} paper positions, "
                            f"{measured['tips']} protocol tips; physical execution NOT RUN")
        record['summary'] = entry['summary']
        record['settings']['v5_counts'] = measured
        record_path.write_text(yaml.safe_dump(record, sort_keys=False, allow_unicode=True), encoding='utf-8')
        index_path = record_path.with_name('index.yaml')
        index = yaml.safe_load(index_path.read_text(encoding='utf-8'))
        index['runs'][-1]['summary'] = entry['summary']
        index_path.write_text(yaml.safe_dump(index, sort_keys=False, allow_unicode=True), encoding='utf-8')
        self.saved = {**entry, 'simulation_id': self.completed[-1]['simulation_id'], 'parent_run': session['parent_run']}
        return dict(saved=True, **self.saved)

    def bound(self):
        from langchain_core.tools import StructuredTool
        names = []
        if self.components['skills']:
            names += ['list_skills', 'read_skill']
        if self.components['tools']:
            names += ['set_experiment_plan', 'validate_current_configuration', 'generate_protocol', 'simulate_protocol',
                      'replace_virtual_resources', 'prepare_reproduction_resources', 'replenish_virtual_reagent',
                      'prepare_working_stock', 'report_fault', 'report_infeasibility']
            if self.spec['condition'] != 'without_state':
                names += ['inspect_laboratory_state']
        if self.components['memory']:
            names += ['list_experiments', 'recall_experiment', 'recall_latest_experiment',
                      'restore_experiment_configuration', 'save_completed_experiment']
        result = []
        for name in getattr(self, 'tool_names', names):
            method = getattr(self, name)
            def factory(name, method):
                def call(**kwargs):
                    return canonical(self.invoke(name, method, kwargs))
                call.__signature__ = inspect.signature(method)
                call.__annotations__ = get_type_hints(method)
                return call
            result.append(StructuredTool.from_function(factory(name, method), name=name,
                description=(method.__doc__ or name.replace('_', ' ')).strip()))
        self.available_names = set(names)
        return result

    def invoke(self, name, function, arguments):
        result = super().invoke(name, function, arguments)
        if self.spec['condition'] == 'without_feedback' and (result.get('error') or result.get('errors')):
            return dict(error='Operation rejected. Corrective details are withheld in this comparison condition.')
        def visible(value):
            if isinstance(value, dict):
                return {k: visible(v) for k, v in value.items() if k not in ('injected_faults', 'validation_failures_remaining')}
            if isinstance(value, list):
                return [visible(v) for v in value if not isinstance(v, dict) or v.get('type') != 'v5_fault_injected']
            return value
        return visible(result)
