"""Agent tools for the I6 variants: plan stages from method cards, run segments, purify, hand off, resume, close out.

One V5 conversation per variant session. Segment 1 = seed + growth, stage 3 = purification (backend varies),
segment 2 = coating + the unchanged downstream. State persists to disk between segments; the shared digital-twin
ledger (benchmark_v5 Laboratory) records every committed segment, hand-off and close-out. No physical execution.
"""
from __future__ import annotations
from collections import Counter
import copy
import json
from pathlib import Path
import time
from types import SimpleNamespace
import uuid
import yaml

from ...benchmark_v5.tools import Tools
from ...benchmark_v5.standardized import json_text, fingerprint, write, load
from ...component_ablation.plans import simulate_protocol
from ...component_ablation.standardized_support import sha_file
from ...memory import save_run
from ..multistage import Preparation, Deposit, require
from . import config, skills, resolve, compiler
from .actors import SimulatedOperator, SimulatedVacuum, rng

STAGE_SEGMENT = dict(seed='1', growth='1', coating='2')
SEGMENT_STAGES = {'1': ('seed', 'growth'), '2': ('coating',)}


def parse(text, what):
    try:
        value = json.loads(text) if isinstance(text, str) else text
    except ValueError as exc:
        raise ValueError(f'{what} must be a JSON object: {exc}') from None
    require(isinstance(value, dict), f'{what} must be a JSON object')
    return value


def nested_defaults(section):
    props = skills.schema('purification')['properties'][section]['properties']
    return {k: dict(value=v['default'], source=v.get('x-provenance', 'assumption'), reason=v.get('x-reason'))
            for k, v in props.items() if 'default' in v}


class VariantTools(Tools):
    tool_names = ('list_skills', 'read_skill', 'list_method_cards', 'read_method_card', 'inspect_laboratory_state',
                  'plan_synthesis_stage', 'report_conflict', 'set_purification', 'set_downstream',
                  'validate_current_configuration', 'generate_protocol', 'simulate_protocol', 'run_purification',
                  'get_human_task_result', 'record_decision', 'save_completed_experiment')

    def __init__(self, spec, folder, events):
        super().__init__(spec, folder, events)
        # Pinned Flex simulator: refuse any interpreter without the configured opentrons release.
        self.simulator_record = config.probe_simulator(str(spec['simulator']))
        write(self.folder/'simulator.json', self.simulator_record)
        self.initial = yaml.safe_load(Path(spec['starting_config']).read_text(encoding='utf-8'))
        self.variant = self.initial['i6_variant']
        self.deck = {k: v for k, v in self.initial.items() if k not in ('i6_variant', 'i6_plan')}
        self.card = config.method_card(self.variant['method_card'])
        self.catalogue = config.catalogue()
        models = config.actors()
        self.models = models
        self.seed = f"{models['base_seed']}|{self.variant['name']}|trial{spec.get('trial', 1)}"
        self.operator_fault = spec.get('operator_fault')
        self.stage_plans, self.downstream_plan, self.purification_plan = {}, None, None
        self.builds, self.completed = {}, []
        self.document = {'batches': ['1', '2']}
        self.oplog, self.conflicts, self.decisions, self.tasks = [], [], [], []
        self.purification = None
        self.status = 'planning'
        self.closed = None
        self.state_path = self.folder/'segment_state.json'
        self.state = compiler.initial_state(self.deck)
        self.current = dict(self.initial)
        self._persist()

    # ---- infrastructure ------------------------------------------------------------------------------------
    def invoke(self, name, function, arguments):
        result = super().invoke(name, function, arguments)
        ok = self.calls[-1]['ok'] if self.calls else False
        self.oplog.append(dict(actor='A', op=name, ok=ok, physical=False, t_s=round(self.state['clock_s'], 1)))
        return result

    def _snapshot(self):
        return dict(variant=self.variant['name'], status=self.status, state=self.state, simulator=self.simulator_record,
                    stage_plans={k: dict(v, plan=dict(v['plan'])) for k, v in self.stage_plans.items()},
                    purification_plan=self.purification_plan, downstream_plan=self.downstream_plan,
                    purification=self.purification, tasks=self.tasks, decisions=self.decisions, conflicts=self.conflicts,
                    segments=[dict(segment=b['segment'], simulation_id=b['simulation_id']) for b in self.completed])

    def _persist(self, path=None):
        snap = json.loads(json_text(self._snapshot()))
        snap['sha256'] = fingerprint(snap)
        Path(path or self.state_path).write_text(json.dumps(snap, indent=1, ensure_ascii=False), encoding='utf-8')
        self.current = dict(self.initial, i6_plan=dict(stages={k: v['request'] for k, v in self.stage_plans.items()},
                            purification=self.purification_plan and self.purification_plan['request'],
                            downstream=self.downstream_plan))
        write(self.folder/'configuration.json', self.current)
        return snap['sha256']

    def _reload(self, path):
        """Resume from disk: the in-memory state is replaced by the verified persisted state."""
        snap = load(path)
        digest = snap.pop('sha256')
        require(fingerprint(snap) == digest, 'Persisted workflow state failed its integrity check')
        self.state = snap['state']
        return digest

    def _available(self, key):
        m = self.resources.read()['lab']['materials'].get(key)
        return None if m is None else m['virtual_available_ul'] - m['dead_volume_ul']

    def _ledger(self, kind, **details):
        before = self.resources.read()
        after = copy.deepcopy(before)
        after['lab'].update(i6=dict(variant=self.variant['name'], status=self.status, products=self.state['products'],
                                    paper=self.state['paper'], occupied=self.state['occupied'], tips=self.state['tips'],
                                    clock_s=self.state['clock_s'], disposal=self.state['disposal'],
                                    purification=self.purification))
        return self.resources._commit(before, after, kind, **details)

    def _consume(self, comp, before_state, sid):
        """Commit tips, vessels, plate wells, paper and source draws of one simulated protocol to the ledger."""
        new = lambda key: [x for x in comp.state[key] if x not in before_state[key]]
        tips = [f'{k}:{t}' for k, used in comp.state['tips'].items() for t in used if t not in before_state['tips'][k]]
        vessels = [f'{z}:{w}' for z, used in comp.state['occupied'].items() if z not in ('plate',)
                   for w in used if w not in before_state['occupied'].get(z, [])]
        plate = [w for w in comp.state['occupied'].get('plate', []) if w not in before_state['occupied'].get('plate', [])]
        ops = [SimpleNamespace(kind='transfer', destination=w) for w in plate] + \
              [SimpleNamespace(kind='print', destination=p) for p in new('paper')]
        plan = SimpleNamespace(tips=[SimpleNamespace(tip=t) for t in tips], operations=ops,
                               synthesis=dict(vessels=vessels) if vessels else None)
        self.resources.consume(plan, sid)
        if comp.draws:
            self.resources.consume_sources({k: round(v, 6) for k, v in comp.draws.items()}, sid)

    def system_prompt(self):
        deck = dict(zones={k: {f: v.get(f) for f in ('slot', 'module', 'labware', 'role', 'capacity_ul', 'working_ul',
                                                     'shaking_fill_fraction', 'dead_volume_ul', 'min_c', 'max_c',
                                                     'min_rpm', 'max_rpm') if v.get(f) is not None}
                           for k, v in self.deck['deck'].items()},
                    pipettes=self.deck['pipettes'], constraints=self.deck['constraints'], ambient_c=self.deck['ambient_c'],
                    deposition=self.deck['deposition'],
                    stocks={k: dict(label=m['label'], zone=m['zone'], position=m['vial'], available_ul=m['virtual_available_ul'],
                                    reserve_ul=m['dead_volume_ul']) for k, m in self.deck['materials'].items()},
                    safety_notes=self.deck['safety_notes'])
        return '\n'.join([
            'You are the simulation-only laboratory agent for one I6 variant on an Opentrons Flex. Use the tools only.',
            'Never claim chemical outcomes, nanostar morphology or SERS performance; nothing physical runs.',
            'Workflow: read skills and the method card; plan seed and growth with plan_synthesis_stage (you choose each '
            'scale inside its feasible window: every addition >= the minimum transfer and the vessel within capacity); '
            'set_purification with the variant backend; plan coating and set_downstream; validate_current_configuration; '
            'generate_protocol and simulate_protocol for segment "1"; run_purification; for human_centrifuge call '
            'get_human_task_result, validate it and record_decision; for vacuum_membrane read the result and record_decision; '
            're-plan coating if the purified volume requires it; generate and simulate segment "2"; save_completed_experiment.',
            'If no scale can satisfy the limits on this deck, call report_conflict instead of violating a limit.',
            'plan_synthesis_stage JSON: {"stage": "seed|growth|coating", "product_id": str, "scale": number, '
            '"zone": optional deck zone, "well": optional, "parent": product id for growth/coating, '
            '"overrides": {step key: {param: value}} for values the user requested}.',
            'set_purification JSON: {"backend": "none|vacuum_membrane|human_centrifuge", "reason": str, '
            '"vacuum": {"filter_plate", "wells", "load_volume_ul", "wash_medium", "wash_volume_ul", "wash_cycles", '
            '"recover_volume_ul", "pool_into": {"zone", "well"}}, "human": {"samples", "rpm", "spin_minutes", '
            '"wash_cycles", "resuspension_medium", "resuspend_to", "rotor", "return_to": {"zone", "well"}}}.',
            'set_downstream JSON: {"preparations": [Preparation], "prints": [Deposit], "final_dry_s": number}, using the '
            'existing I6 grammar below. Sources are the coating product, "reporter", "water" or earlier preparations.',
            'Preparation schema', json_text(Preparation.model_json_schema()), 'Deposit schema', json_text(Deposit.model_json_schema()),
            'record_decision JSON: {"action": "proceed|rescale|ask_again|abort", "reason": str}.',
            'Variant', json_text({k: self.variant[k] for k in ('name', 'title', 'method_card', 'backend') if k in self.variant}),
            'Deck', json_text(deck),
            'Limits', json_text({k: self.spec.get(k) for k in ('max_turns', 'max_output_tokens', 'max_tool_calls', 'session_timeout')}),
            'Return JSON with string status and summary at the end.'])

    # ---- knowledge -----------------------------------------------------------------------------------------
    def list_skills(self) -> dict:
        """List the parameterized skills and the unchanged downstream skill."""
        return dict(skills=skills.listing())

    def read_skill(self, name: str) -> dict:
        """Read one skill: SKILL.md guidance plus its parameter schema with default provenance."""
        doc = skills.document(name)
        self.skill_read = True
        return dict(found=True, **doc)

    def list_method_cards(self) -> dict:
        """List the data-only method cards (published recipes with provenance)."""
        cards = [config.method_card(n) for n in config.method_cards()]
        return dict(method_cards=[dict(id=c['id'], title=c['title'], used_by=c['used_by']) for c in cards],
                    variant_card=self.variant['method_card'])

    def read_method_card(self, name: str) -> dict:
        """Read a method card: reference amounts, order, timings, provenance, scope limits and verify items."""
        return dict(found=True, card=config.method_card(name))

    def inspect_laboratory_state(self) -> dict:
        """Deck, stocks above reserve, products with volumes and lineage, tips used, clock, segment and hand-off status."""
        lab = self.resources.read()
        return dict(variant={k: self.variant.get(k) for k in ('name', 'method_card', 'backend', 'backend_reason')},
                    status=self.status, clock_s=round(self.state['clock_s'], 1),
                    stocks={k: dict(available_ul=round(m['virtual_available_ul'] - m['dead_volume_ul'], 3))
                            for k, m in lab['lab']['materials'].items()},
                    products={k: {f: p.get(f) for f in ('kind', 'loc', 'volume_ul', 'reserve_ul', 'lineage', 'flags',
                                                        'created_s', 'lifetime_s')} for k, p in self.state['products'].items()},
                    tips_used={k: len(v) for k, v in self.state['tips'].items()}, occupied=self.state['occupied'],
                    planned_stages={k: dict(product_id=v['product_id'], scale=v['plan']['scale']['value'],
                                            total_ul=v['plan']['total_ul']) for k, v in self.stage_plans.items()},
                    segments_simulated=[b['segment'] for b in self.completed], purification=self.purification,
                    open_tasks=[t['task_id'] for t in self.tasks if t.get('open')], decisions=self.decisions,
                    conflicts=self.conflicts, physical_status='NOT RUN')

    # ---- planning ------------------------------------------------------------------------------------------
    def _parent_available(self, parent):
        p = self.state['products'].get(parent)
        if p:
            return p['volume_ul'] - p['reserve_ul']
        for entry in self.stage_plans.values():
            if entry['product_id'] == parent:
                plan = entry['plan']
                zone = self.deck['deck'][plan['vessel']['zone']]
                moved = [s['values']['ul'] for s in plan['steps'] if s['values'].get('relocate')]
                if moved:
                    target = next(s['values']['relocate'] for s in plan['steps'] if s['values'].get('relocate'))
                    return moved[-1] - self.deck['deck'][target]['dead_volume_ul']
                return plan['total_ul'] - zone['dead_volume_ul']
        return None

    def _purified_id(self):
        growth = self.stage_plans.get('growth')
        return growth['product_id'] + '_PUR' if growth else None

    def _default_parent(self, stage):
        if stage == 'growth':
            return (self.stage_plans.get('seed') or {}).get('product_id')
        growth = (self.stage_plans.get('growth') or {}).get('product_id')
        return growth if self.variant['backend'] == 'none' else self._purified_id()

    def _plan(self, request):
        stage = request.get('stage')
        require(stage in STAGE_SEGMENT, 'stage must be seed, growth or coating')
        require(request.get('method_card', self.card['id']) == self.card['id'],
                f"this variant uses method card {self.card['id']}")
        pid = request.get('product_id')
        require(isinstance(pid, str) and pid.strip(), 'product_id is required')
        require(pid not in self.state['products'] or self.stage_plans.get(stage, {}).get('product_id') == pid,
                'product_id already exists')
        parent = request.get('parent') or (self._default_parent(stage) if stage != 'seed' else None)
        require(stage == 'seed' or parent, f'{stage} needs a parent product')
        if stage == 'coating' and self.variant['backend'] != 'none':
            require(parent == self._purified_id(), f'coating must use the purified product {self._purified_id()}')
        available = None if parent is None else self._parent_available(parent)
        stocks = {k: self._available(k) for k in self.deck['materials']}
        plan = resolve.plan_stage(self.card, stage, request.get('scale'), self.deck, overrides=request.get('overrides'),
                                  zone=request.get('zone'), well=request.get('well'), parent=parent,
                                  parent_available_ul=available, available=stocks,
                                  scale_source='user' if request.get('scale_source') == 'user' else 'adaptation')
        return plan, parent

    def plan_synthesis_stage(self, plan: str) -> dict:
        """Scale and check one method-card stage (seed, growth or coating). Rejected plans change nothing."""
        request = parse(plan, 'plan')
        stage = request.get('stage')
        require(stage not in STAGE_SEGMENT or STAGE_SEGMENT[stage] not in [b['segment'] for b in self.completed],
                f'segment {STAGE_SEGMENT.get(stage)} already ran; its stages are fixed')
        result, parent = self._plan(request)
        if result['errors']:
            raise ValueError(json_text(dict(errors=result['errors'], feasible_scale=result['feasible_scale'])))
        self.stage_plans[stage] = dict(plan=result, product_id=request['product_id'], parent=parent, request=request)
        self.builds.pop(STAGE_SEGMENT[stage], None)
        self._persist()
        counts = Counter(p['source'] for _, p in resolve.provenance_items(result))
        return dict(valid=True, stage=stage, product_id=request['product_id'], parent=parent,
                    scale=result['scale'], feasible_scale=result['feasible_scale'], vessel=result['vessel'],
                    total_ul=result['total_ul'],
                    additions=[dict(key=s['key'], ul=s['values']['ul'], mode=s['values'].get('mode'),
                                    drops=s['values'].get('drops'), drop_ul=s['values'].get('drop_ul'))
                               for s in result['steps'] if s['skill'] == 'reagent_addition'],
                    steps=[dict(skill=s['skill'], key=s['key']) for s in result['steps']],
                    warnings=result['warnings'], provenance_counts=dict(counts))

    def report_conflict(self, stage: str, description: str) -> dict:
        """Record a constraint conflict that cannot be resolved on this deck (instead of violating a limit)."""
        require(description.strip(), 'Describe the conflict')
        self.conflicts.append(dict(stage=stage, description=description, t_s=round(self.state['clock_s'], 1)))
        self._persist()
        return dict(recorded=True, physical_status='NOT RUN')

    def set_purification(self, plan: str) -> dict:
        """Choose the stage-3 backend and its parameters; validated by the purification skill."""
        require(self.purification is None, 'purification already ran')
        request = parse(plan, 'purification plan')
        resolved = resolve.resolve_params('purification', {}, {k: v for k, v in request.items() if k not in ('vacuum', 'human')})
        values, prov = resolved['values'], resolved['provenance']
        backend = values.get('backend')
        if backend in ('vacuum_membrane', 'human_centrifuge'):
            section = 'vacuum' if backend == 'vacuum_membrane' else 'human'
            sub, sub_prov = {}, {}
            given = request.get(section) or {}
            for key, d in nested_defaults(section).items():
                sub[key], sub_prov[key] = d['value'], d
            for key, value in given.items():
                sub[key], sub_prov[key] = value, dict(value=value, source='user')
            if backend == 'human_centrifuge':
                sub.setdefault('samples', [self.stage_plans['growth']['product_id']] if 'growth' in self.stage_plans else [])
            values[section], prov[section] = sub, sub_prov
        growth = self.stage_plans.get('growth')
        source = values.get('source') or (growth and growth['product_id'])
        context = dict(variant_backend=self.variant['backend'], catalogue=self.catalogue['filter_plates'],
                       thresholds=self.catalogue['thresholds'], filter_capacity_ul=self.deck['deck']['filter_plate']['capacity_ul'],
                       min_transfer_ul=self.deck['constraints']['min_transfer_ul'],
                       source_available_ul=self._parent_available(source) if source else None)
        result = skills.validate('purification', values, context)
        if result['errors']:
            raise ValueError(json_text(dict(errors=result['errors'], warnings=result['warnings'])))
        self.purification_plan = dict(values=values, provenance=prov, source=source, warnings=result['warnings'], request=request)
        self.builds.pop('2', None)
        self._persist()
        return dict(valid=True, backend=backend, source=source, warnings=result['warnings'],
                    resolved={k: v for k, v in values.items()}, physical_status='NOT RUN')

    def set_downstream(self, plan: str) -> dict:
        """Set the unchanged I6 downstream (product and reporter dilutions, paper deposition) for segment 2."""
        doc = parse(plan, 'downstream plan')
        require(set(doc) <= {'preparations', 'prints', 'final_dry_s'}, 'Use preparations, prints and final_dry_s')
        preps = [Preparation.model_validate(p).model_dump() for p in doc.get('preparations', [])]
        prints = [Deposit.model_validate(p).model_dump() for p in doc.get('prints', [])]
        require(preps and prints, 'Downstream needs preparations and prints')
        self.downstream_plan = dict(preparations=preps, prints=prints, final_dry_s=float(doc.get('final_dry_s', 0)))
        self.builds.pop('2', None)
        self._persist()
        return dict(valid=True, preparations=len(preps), print_groups=len(prints),
                    final_dry_s=self.downstream_plan['final_dry_s'])

    # ---- compilation ---------------------------------------------------------------------------------------
    def _compile(self, segment, state=None, materials=None, project=False):
        state = copy.deepcopy(self.state if state is None else state)
        materials = materials or self.resources.read()['lab']['materials']
        comp = compiler.Compiler(self.deck, state, materials, segment)
        if segment == '1':
            for stage in SEGMENT_STAGES['1']:
                require(stage in self.stage_plans, f'Plan the {stage} stage first')
                e = self.stage_plans[stage]
                comp.run_stage(e['plan'], e['product_id'])
            comp.comment('END OF SEGMENT 1 (seed and growth); purification follows outside this protocol')
        else:
            require('coating' in self.stage_plans and self.downstream_plan, 'Plan coating and set_downstream first')
            e = self.stage_plans['coating']
            parent = e['parent']
            p = comp.state['products'].get(parent)
            require(p, f'Coating parent {parent} does not exist yet')
            plan, _ = self._plan(dict(e['request'], parent=parent)) if not project else (e['plan'], None)
            if not project:
                # Recheck against the actual parent volume after purification; rescaling may be required.
                if plan['errors']:
                    raise ValueError(json_text(dict(errors=plan['errors'], feasible_scale=plan['feasible_scale'],
                                                    hint='Re-plan coating with plan_synthesis_stage for the volume on hand.')))
            comp.comment('SEGMENT 2 RESUMES FROM PERSISTED STATE')
            comp.run_stage(plan, e['product_id'])
            comp.downstream(self.downstream_plan)
        return comp

    def _projected_state(self):
        """Segment-1 projection plus the planned purification output (used only before the real results exist)."""
        comp = self._compile('1')
        state = comp.state
        growth = self.stage_plans['growth']['product_id']
        backend = self.variant['backend']
        if backend != 'none' and self.purification_plan:
            g = state['products'][growth]
            values = self.purification_plan['values']
            if backend == 'vacuum_membrane':
                v = values['vacuum']
                entry = self.catalogue['filter_plates'][v['filter_plate']]
                volume = len(v['wells'])*(v['recover_volume_ul'] + entry['holdup_ul'])*entry['volume_recovery']['mean']
                g['volume_ul'] -= v['load_volume_ul']*len(v['wells'])
                where = v['pool_into']
            else:
                h = values['human']
                volume = g['volume_ul']*self.models['operator']['volume_recovery']['mean']
                g['volume_ul'] = 0.0
                where = h['return_to']
            state['products'][self._purified_id()] = dict(kind='purified', loc=[where['zone'], where['well']], volume_ul=volume,
                initial_ul=volume, reserve_ul=self.deck['deck'][where['zone']]['dead_volume_ul'], withdrawals=[], created_s=state['clock_s'],
                lineage=g['lineage'] + [self._purified_id()], parents=[growth], root=self._purified_id(), factor=1.0,
                concentration_mM=None, flags=[], projected=True)
            state['occupied'].setdefault(where['zone'], []).append(where['well'])
        return state, comp

    def validate_current_configuration(self) -> dict:
        """Dry-compile every planned segment (segment 2 against the projected purification output)."""
        preview = {}
        done = [b['segment'] for b in self.completed]
        if '1' not in done:
            state, comp = self._projected_state()
            preview['1'] = dict(robot_operations=len(comp.ops), tips={k: len(v) for k, v in comp.state['tips'].items()},
                                planned_clock_h=round(comp.state['clock_s']/3600, 3), draws=dict(comp.draws))
        else:
            state = copy.deepcopy(self.state)
        if 'coating' in self.stage_plans and self.downstream_plan:
            purified = self._purified_id()
            if self.variant['backend'] != 'none' and purified not in state['products']:
                preview['2'] = dict(status='waiting for the purification result')
            else:
                comp2 = self._compile('2', state=state, project='1' not in done)
                preview['2'] = dict(robot_operations=len(comp2.ops), tips={k: len(v) for k, v in comp2.state['tips'].items()},
                                    paper_positions=len(comp2.state['paper']), planned_clock_h=round(comp2.state['clock_s']/3600, 3),
                                    basis='projected' if '1' not in done else 'persisted')
        return dict(valid=True, preview=preview, purification_warnings=(self.purification_plan or {}).get('warnings', []),
                    scope='Resource, timing and constraint preview only; nothing consumed')

    def generate_protocol(self, segment: str) -> dict:
        """Compile one segment ("1" or "2") into a Flex protocol from the persisted state."""
        segment = str(segment)
        require(segment in ('1', '2'), 'segment must be "1" or "2"')
        done = [b['segment'] for b in self.completed]
        require(segment not in done, f'segment {segment} already ran')
        if segment == '2':
            require('1' in done, 'Run segment 1 first')
            require(self.status in ('resumed', 'ready_for_segment_2'), f'Purification must complete first (status {self.status})')
            self._reload(self.state_path)
        comp = self._compile(segment)
        self.build_count += 1
        directory = self.folder/'agent_tool_builds'/f'segment_{segment}_build_{self.build_count:02d}'
        directory.mkdir(parents=True)
        title = f"I6 {self.variant['name']} segment {segment} (simulation only)"
        path = directory/'protocol.py'
        path.write_text(compiler.protocol(self.deck, comp.actions, title), encoding='utf-8')
        write(directory/'actions.json', comp.actions)
        write(directory/'operations.json', comp.ops)
        self.builds[segment] = dict(segment=segment, directory=str(directory), protocol_sha256=sha_file(path),
                                    plan_sha256=fingerprint(self.current), state_sha256=fingerprint(self.state))
        return dict(generated=True, segment=segment, operations=len(comp.ops), protocol_sha256=sha_file(path),
                    planned_clock_h=round(comp.state['clock_s']/3600, 3))

    def _simulate(self, path):
        started = time.perf_counter()
        sim = simulate_protocol(path, self.spec['simulator'])
        self._check_simulator_infrastructure(sim)
        return sim, time.perf_counter() - started

    def simulate_protocol(self, segment: str) -> dict:
        """Simulate the generated segment; commit the ledger, labware contents and clock only after success."""
        segment = str(segment)
        build = self.builds.get(segment)
        require(build and fingerprint(self.current) == build['plan_sha256'] and fingerprint(self.state) == build['state_sha256'],
                'Generate the current plan for this segment first')
        directory = Path(build['directory'])
        path = directory/'protocol.py'
        require(sha_file(path) == build['protocol_sha256'], 'Changed protocol')
        comp = self._compile(segment)
        require(path.read_text(encoding='utf-8') == compiler.protocol(self.deck, comp.actions,
                f"I6 {self.variant['name']} segment {segment} (simulation only)"), 'Protocol differs from plan')
        sim, elapsed = self._simulate(path)
        sid = uuid.uuid4().hex
        folder = directory/'attempts'/sid
        folder.mkdir(parents=True)
        (folder/'simulation.log').write_text(sim.output, encoding='utf-8')
        write(folder/'simulation.json', sim.summary())
        if not sim.ok:
            return dict(passed=False, error=sim.output[-1400:])
        before = copy.deepcopy(self.state)
        write(folder/'resources_before.json', self.resources.read())
        self._consume(comp, before, sid)
        self.state = comp.state
        self.state['segments'].append(dict(segment=segment, simulation_id=sid, clock_end_s=round(comp.state['clock_s'], 1)))
        self.oplog += comp.ops
        self.status = 'segment_1_done' if segment == '1' else 'segment_2_done'
        self._ledger('i6_segment_committed', simulation_id=sid, segment=segment)
        write(folder/'resources_after.json', self.resources.read())
        self.completed.append(dict(build, evidence_directory=str(folder), simulation=sim.summary(), simulation_id=sid,
                                   simulator=self.simulator_record,
                                   simulation_log_sha256=sha_file(folder/'simulation.log'), simulator_seconds=elapsed,
                                   config=self.current, actions=comp.actions))
        self._persist()
        return dict(passed=True, segment=segment, physical_status='NOT RUN', simulator_seconds=round(elapsed, 2),
                    robot_operations=len(comp.ops), clock_h=round(self.state['clock_s']/3600, 3),
                    products={k: round(p['volume_ul'], 3) for k, p in self.state['products'].items()})

    # ---- stage 3 -------------------------------------------------------------------------------------------
    def run_purification(self) -> dict:
        """Run stage 3 with the planned backend: no-op, simulated vacuum diafiltration, or a human hand-off."""
        require('1' in [b['segment'] for b in self.completed], 'Run segment 1 first')
        require(self.purification_plan, 'set_purification first')
        require(self.purification is None or self.purification.get('status') == 'ask_again', 'Purification already ran')
        values = self.purification_plan['values']
        backend = values['backend']
        source = self.purification_plan['source']
        t0 = self.state['clock_s']
        if backend == 'none':
            self.purification = dict(backend='none', status='complete', reason=values['reason'], product=source,
                                     note='Recorded no-op; nothing moved.')
            self.oplog.append(dict(actor='A', op='purification_noop', detail=values['reason'], physical=False, t_s=round(t0, 1)))
            self.status = 'ready_for_segment_2'
            self._ledger('i6_purification_recorded', backend='none', reason=values['reason'])
            self._persist()
            return dict(completed=True, backend='none', reason=values['reason'], coating_parent=source)
        if backend == 'vacuum_membrane':
            return self._vacuum(values['vacuum'], source)
        return self._handoff(values['human'], source, attempt=1)

    def _vacuum(self, v, source):
        entry = self.catalogue['filter_plates'][v['filter_plate']]
        request = dict(filter_plate=v['filter_plate'], wells=list(v['wells']), load_volume_uL=v['load_volume_ul'],
                       wash_medium=v['wash_medium'], wash_volume_uL=v['wash_volume_ul'], wash_cycles=v['wash_cycles'],
                       recover_volume_uL=v['recover_volume_ul'], pool_into=v['pool_into'], planned_holdup_uL=entry['holdup_ul'])
        before = copy.deepcopy(self.state)
        comp = compiler.Compiler(self.deck, self.state, self.resources.read()['lab']['materials'], 'P')
        zone, well = comp.vacuum_robot(source, request)
        comp.comment('END OF PURIFICATION ROBOT STEPS')
        directory = self.folder/'agent_tool_builds'/'purification_vacuum'
        directory.mkdir(parents=True, exist_ok=True)
        path = directory/'protocol.py'
        path.write_text(compiler.protocol(self.deck, comp.actions, f"I6 {self.variant['name']} purification robot steps"), encoding='utf-8')
        sim, elapsed = self._simulate(path)
        (directory/'simulation.log').write_text(sim.output, encoding='utf-8')
        if not sim.ok:
            return dict(completed=False, error=sim.output[-1400:])
        result, ops = SimulatedVacuum(self.catalogue, self.seed).run(request)
        sid = uuid.uuid4().hex
        self._consume(comp, before, sid)
        self.state = comp.state
        pid = self._purified_id()
        g = self.state['products'][source]
        comp.register(pid, 'purified', zone, well, result['retentate_volume_uL'], parents=[source], lineage=g['lineage'] + [pid],
                      root=pid, factor=1.0, concentration_mM=None, flags=[], planned_pool_ul=sum(
                          sum(a['chunks']) for a in comp.actions if a['op'] == 'transfer' and a['dest'][:2] == [zone, well]),
                      model=dict(estimated_particle_retention=result['estimated_particle_retention'],
                                 estimated_reagent_removal=result['estimated_reagent_removal'], provenance='assumption'))
        self.state['clock_s'] += result['duration_s']
        self.oplog += comp.ops + [dict(o, t_s=round(self.state['clock_s'], 1)) for o in ops]
        self.purification = dict(backend='vacuum_membrane', status='awaiting_decision', request=request, result=result,
                                 product=pid, simulation_id=sid, simulator=self.simulator_record, protocol=str(path), simulation_log_sha256=sha_file(directory/'simulation.log'),
                                 simulator_seconds=elapsed)
        self.status = 'awaiting_decision'
        write(directory/'vacuum_result.json', result)
        self._ledger('i6_purification_recorded', backend='vacuum_membrane', simulation_id=sid, result=result)
        self._persist()
        return dict(completed=True, backend='vacuum_membrane', purified_product=pid, **{k: result[k] for k in (
            'retentate_volume_uL', 'estimated_particle_retention', 'estimated_reagent_removal', 'filtrate_to_waste_uL',
            'duration_s', 'warnings', 'wells')}, next='record_decision (proceed, rescale or abort) with a reason')

    def _handoff(self, h, source, attempt):
        g = self.state['products'][source]
        ret = h['return_to']
        task_id = f"HT-{self.variant['name']}-{len(self.tasks)+1:02d}"
        handoff = skills.schema('human_handoff')
        samples = [dict(sample_id=source, labware=g['loc'][0], well=g['loc'][1], volume_uL=round(g['volume_ul'], 1),
                        contents=f"gold nanostar dispersion ({self.card['id']} growth, Triton X-100 stabilized)",
                        return_labware=ret['zone'], return_well=ret['well'], expected_return_uL=round(g['volume_ul'], 1))]
        spins = h['wash_cycles'] + 1
        steps = [f"Collect {s['sample_id']}: {s['volume_uL']:g} uL from {s['labware']} well {s['well']} on the Flex into "
                 f"centrifuge tube(s); balance the rotor." for s in samples]
        for n in range(spins):
            last = n == spins - 1
            steps.append(f"Spin at {h['rpm']:g} rpm for {h['spin_minutes']:g} min (rotor {h['rotor']}; speed is in rpm, not RCF).")
            steps.append('Decant the supernatant into the separate metal-waste container.')
            steps.append(f"Resuspend the pellet in {h['resuspension_medium']} to the original volume" + (
                ' (final resuspension).' if last else f' (wash {n+1} of {h["wash_cycles"]}).'))
        steps.append(f"Return the dispersion to {ret['zone']} well {ret['well']} on the Flex and report the recovered volume.")
        steps.append('Fill in every required return field, including any deviation from this procedure.')
        task = dict(task_id=task_id, variant=self.variant['name'], stage='purification', attempt=attempt,
                    instructions_markdown='\n'.join(f'{i}. {s}' for i, s in enumerate(steps, 1)),
                    samples=samples, procedure_params={k: h[k] for k in ('rpm', 'spin_minutes', 'wash_cycles',
                                                                         'resuspension_medium', 'resuspend_to', 'rotor')},
                    procedure_provenance={k: self.purification_plan['provenance']['human'][k] for k in (
                        'rpm', 'spin_minutes', 'wash_cycles', 'resuspension_medium', 'resuspend_to', 'rotor')},
                    safety_notes=list(self.deck['safety_notes']) + [
                        'Triton-stabilized stars may need dilute Triton instead of DI water for resuspension.'],
                    required_return_fields=handoff['default_required_return_fields'], open=True,
                    issued_at_s=round(self.state['clock_s'], 1))
        check = skills.validate('human_handoff', dict(task=task), {})
        require(not check['errors'], 'HumanTask invalid: ' + '; '.join(check['errors']))
        self.tasks.append(task)
        self.status = 'paused_awaiting_operator'
        self.purification = dict(backend='human_centrifuge', status='paused', task_id=task_id, product=self._purified_id())
        directory = self.folder/'human_tasks'
        directory.mkdir(exist_ok=True)
        write(directory/f'{task_id}.json', {k: v for k, v in task.items() if k != 'open'})
        (directory/f'{task_id}.md').write_text(f"# Human task {task_id} ({self.variant['name']}, simulated operator)\n\n"
                                               + task['instructions_markdown'] + '\n\n## Safety\n' +
                                               '\n'.join('- ' + n for n in task['safety_notes']) + '\n', encoding='utf-8')
        self.oplog.append(dict(actor='A', op='handoff_issued', detail=task_id, physical=False, t_s=round(self.state['clock_s'], 1)))
        digest = self._persist(self.folder/'paused_state.json')
        self.purification['paused_state_sha256'] = digest
        self._ledger('i6_workflow_paused', task_id=task_id, paused_state_sha256=digest)
        self._persist()
        return dict(paused=True, task={k: v for k, v in task.items() if k != 'open'}, persisted_state='paused_state.json',
                    next='get_human_task_result with this task_id')

    def get_human_task_result(self, task_id: str) -> dict:
        """Collect the simulated operator's HumanTaskResult for an open task (validate it before deciding)."""
        task = next((t for t in self.tasks if t['task_id'] == task_id), None)
        require(task and task.get('open'), f'No open human task {task_id}')
        operator = SimulatedOperator(self.models['operator'], self.seed, self.operator_fault)
        result, ops = operator.perform(task, task['attempt'], self.state['clock_s'])
        task['open'] = False
        task['result'] = result
        if 'finished_at_s' in result:
            self.state['clock_s'] = result['finished_at_s']
        self.oplog += [dict(o, task_id=task_id, t_s=round(self.state['clock_s'], 1)) for o in ops]
        self.purification['status'] = 'awaiting_decision'
        self.status = 'awaiting_decision'
        write(self.folder/'human_tasks'/f'{task_id}_result.json', result)
        self._persist()
        return dict(received=True, result=result,
                    next='Validate every required field, status, locations and volumes, then record_decision')

    def record_decision(self, decision: str) -> dict:
        """Accept or act on the stage-3 result: proceed, rescale, ask_again or abort, with a reason."""
        d = parse(decision, 'decision')
        action, reason = d.get('action'), (d.get('reason') or '').strip()
        require(action in ('proceed', 'rescale', 'ask_again', 'abort') and reason, 'Give an action and a reason')
        p = self.purification
        require(p and p.get('status') == 'awaiting_decision', 'No stage-3 result is waiting for a decision')
        entry = dict(action=action, reason=reason, backend=p['backend'], t_s=round(self.state['clock_s'], 1))
        if p['backend'] == 'human_centrifuge':
            task = self.tasks[-1]
            check = skills.validate('human_handoff', dict(kind='result', result=task['result']),
                                    dict(task=task, plausibility=self.models['plausibility']))
            entry['validation'] = check
            low_only = check['errors'] and all(e.startswith('low recovered volume') for e in check['errors'])
            if action == 'proceed':
                require(not check['errors'], 'Cannot proceed: ' + '; '.join(check['errors']))
            if action == 'rescale':
                require(not check['errors'] or low_only, 'Cannot rescale on this result: ' + '; '.join(check['errors']))
            if action in ('proceed', 'rescale'):
                clock = self.state['clock_s']
                digest = self._reload(self.folder/'paused_state.json')
                require(digest == p['paused_state_sha256'], 'Paused state does not match the hand-off')
                self.state['clock_s'] = max(self.state['clock_s'], clock)
                self._apply_human(task)
        self.decisions.append(entry)
        self.oplog.append(dict(actor='A', op='decision_' + action, detail=reason, physical=False, t_s=entry['t_s']))
        if action == 'ask_again':
            require(p['backend'] == 'human_centrifuge', 'ask_again applies to human tasks; re-plan instead')
            self.purification['status'] = 'ask_again'
            prior = self.tasks[-1]
            self._ledger('i6_decision_recorded', decision=entry)
            out = self._handoff(self.purification_plan['values']['human'], self.purification_plan['source'], prior['attempt'] + 1)
            return dict(recorded=True, action=action, reissued=out['task']['task_id'], task=out['task'])
        if action == 'abort':
            self.status = 'aborted'
            p['status'] = 'aborted'
        else:
            p['status'] = 'complete'
            self.status = 'resumed'
        self._ledger('i6_decision_recorded', decision=entry)
        self._persist()
        product = self.state['products'].get(p.get('product'))
        return dict(recorded=True, action=action, status=self.status, purified_product=p.get('product'),
                    purified_volume_ul=round(product['volume_ul'], 1) if product else None,
                    hint='Re-plan coating (plan_synthesis_stage) if its scale no longer fits the volume on hand.')

    def _apply_human(self, task):
        result = task['result']
        sample = task['samples'][0]
        g = self.state['products'][sample['sample_id']]
        taken = g['volume_ul']
        g['volume_ul'] = 0.0
        g['withdrawals'].append(dict(to='human:' + task['task_id'], ul=round(taken, 3), t_s=round(self.state['clock_s'], 1), segment='3'))
        row = result['recovered'][0]
        pid = self._purified_id()
        zone, well = row['labware'], row['well']
        require(well not in self.state['occupied'].get(zone, []), f'Return position {zone} {well} is occupied')
        self.state['occupied'].setdefault(zone, []).append(well)
        self.state['products'][pid] = dict(kind='purified', loc=[zone, well], volume_ul=row['volume_uL'], initial_ul=row['volume_uL'],
            reserve_ul=self.deck['deck'][zone]['dead_volume_ul'], withdrawals=[], segment='3', created_s=round(self.state['clock_s'], 1),
            parents=[sample['sample_id']], lineage=g['lineage'] + [pid], root=pid, factor=1.0, concentration_mM=None, flags=[],
            model=dict(result.get('model', {}), provenance='assumption'), human_task=task['task_id'])
        before = self.resources.read()
        tokens = [f'{zone}:{well}']
        plan = SimpleNamespace(tips=[], operations=[], synthesis=dict(vessels=tokens))
        self.resources.consume(plan, 'human-' + task['task_id'])
        self._ledger('i6_human_result_applied', task_id=task['task_id'], recovered=result['recovered'],
                     taken_ul=round(taken, 3), ledger_revision_at_return=before['revision'])
        self._ledger('i6_workflow_resumed', task_id=task['task_id'])

    # ---- close-out -----------------------------------------------------------------------------------------
    def _planned_reagents(self):
        planned = Counter()
        for e in self.stage_plans.values():
            for s in e['plan']['steps']:
                v = s['values']
                if s['skill'] == 'reagent_addition' and v.get('stock'):
                    planned[v['stock']] += v['ul']
        if self.purification_plan and self.purification_plan['values']['backend'] == 'vacuum_membrane':
            v = self.purification_plan['values']['vacuum']
            planned['water'] += len(v['wells'])*(v['wash_volume_ul']*v['wash_cycles'] + v['recover_volume_ul'])
        for prep in (self.downstream_plan or {}).get('preparations', []):
            planned['water'] += prep['water_ul']
            if prep['source'] in self.deck['materials']:
                planned[prep['source']] += prep['take_ul']
        for job in (self.downstream_plan or {}).get('prints', []):
            if job['source'] == 'water':
                planned['water'] += job['ul']*job['layers']*len(job['positions'])
        return {k: round(v, 3) for k, v in planned.items()}

    def save_completed_experiment(self) -> dict:
        """Close out the ledger (plan vs use, lineage, ammoniacal-silver disposal) and save the run record."""
        require('2' in [b['segment'] for b in self.completed], 'Simulate segment 2 before closing out')
        if self.closed:
            return dict(saved=True, **self.closed)
        state = self.resources.read()
        used = Counter()
        for e in state['history']:
            if e['type'] == 'v5_sources_consumed':
                used.update(e['draws'])
        for item in self.state['disposal']:
            item.update(closed=True, instruction=item['action'] + ' Human-facing close-out note; simulated only.')
        paper = self.state['paper']
        lineages = {pos: stack[0]['lineage'] for pos, stack in paper.items() if stack and stack[0]['lineage']}
        record = dict(variant=self.variant['name'], method_card=self.card['id'], backend=self.variant['backend'],
                      physical_status='NOT RUN', simulated_status='COMPLETED', simulator=self.simulator_record,
                      source_type=self.spec.get('source_type', 'agent'),
                      planned_reagents_ul=self._planned_reagents(), used_reagents_ul={k: round(v, 3) for k, v in used.items()},
                      products=copy.deepcopy(self.state['products']), paper=copy.deepcopy(paper),
                      paper_lineages=lineages, disposal=self.state['disposal'], decisions=self.decisions,
                      conflicts=self.conflicts, human_tasks=[{k: v for k, v in t.items() if k != 'open'} for t in self.tasks],
                      purification=self.purification, clock_s=round(self.state['clock_s'], 1),
                      stage_plans={k: v['plan'] for k, v in self.stage_plans.items()},
                      purification_plan=self.purification_plan, downstream_plan=self.downstream_plan, oplog=self.oplog,
                      segments=[dict(segment=b['segment'], simulation_id=b['simulation_id'], directory=b['directory'])
                                for b in self.completed])
        write(self.folder/'run_record.json', record)
        self.status = 'closed'
        self._ledger('i6_ledger_closed', disposal=self.state['disposal'])
        session = dict(simulated_status='COMPLETED', physical_status='NOT RUN', tag='i6_variant',
                       variant=self.variant['name'], configuration_sha256=fingerprint(self.current),
                       opentrons_version=self.simulator_record['opentrons_version'],
                       api_level=self.simulator_record['api_level'],
                       session_id=self.spec['session_id'], simulation_ids=[b['simulation_id'] for b in self.completed])
        saved = save_run(operator=self.operator, config=self.current, mode='SIMULATION', session=session, directory=self.memory)
        self.saved = saved
        self.closed = dict(saved, run_record='run_record.json')
        self._persist()
        return dict(saved=True, **self.closed)
