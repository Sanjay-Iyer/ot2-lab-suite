"""Flex segment compiler for the I6 variants (simulation only).

Turns resolved stage plans, the purification robot steps and the unchanged I6 downstream design into one ordered
list of robot actions per segment, a planning clock, an actor-tagged operation log and ledger deltas. The protocol
embeds the action list and a small interpreter, so the simulated protocol is exactly the compiled plan.
"""
from __future__ import annotations
from collections import Counter
import copy
import inspect
import math

from ..multistage import Preparation, Deposit, require
from ...component_ablation.v3_workflow import TIP_ORDER
from ...component_ablation.plans import COMPLETION_LINE
from src.sers_engine.dilution import plan_transfer_chunks

SHAKER = 'heater_shaker'


def wells(deck, zone):
    rows, cols = deck['deck'][zone]['grid']
    return [f'{r}{c}' for r in 'ABCDEFGH'[:rows] for c in range(1, cols+1)]


def initial_state(deck):
    occupied = {}
    for m in deck['materials'].values():          # stock tubes sitting in allocatable zones are not free wells
        if 'grid' in deck['deck'][m['zone']]:
            occupied.setdefault(m['zone'], []).append(m['vial'])
    return dict(clock_s=0.0, products={}, tips={k: [] for k in deck['pipettes']}, occupied=occupied, paper={},
                segments=[], purification=None, disposal=[])


class Compiler:
    def __init__(self, deck, state, materials, segment):
        self.deck, self.segment = deck, str(segment)
        self.state = copy.deepcopy(state)
        self.materials = copy.deepcopy(materials)
        self.actions, self.ops = [], []
        self.draws = Counter()
        self.temps, self.latched, self.stage = {}, False, None
        self.t = deck['timing']
        self.comment(f'I6 VARIANT SEGMENT {self.segment} - SIMULATION ONLY, NOT A PHYSICAL RUN')
        for note in deck['safety_notes']:
            self.comment('SAFETY: ' + note)

    # ---- bookkeeping -------------------------------------------------------------------------------------
    def act(self, op, duration, detail, **params):
        start = self.state['clock_s']
        self.actions.append(dict(op=op, **params))
        self.state['clock_s'] += duration
        if op != 'comment':
            self.ops.append(dict(actor='R', segment=self.segment, stage=self.stage, op=op, detail=detail,
                                 t_start_s=round(start, 1), t_end_s=round(self.state['clock_s'], 1), physical=True))

    def comment(self, text):
        self.act('comment', 0, text, text=text)

    def allocate(self, zone, well=None):
        used = self.state['occupied'].setdefault(zone, [])
        free = [w for w in wells(self.deck, zone) if w not in used]
        require(free and (well is None or well in free), f'Position {zone} {well or ""} is unavailable or occupied')
        well = well or free[0]
        used.append(well)
        return well

    def tip(self, key):
        used = self.state['tips'][key]
        free = [t for t in TIP_ORDER if t not in used]
        require(free, f"No unused tips for {key}: the {self.deck['pipettes'][key]['tiprack']} rack is exhausted")
        used.append(free[0])
        return free[0]

    def where(self, zone, well, kind):
        self.latch(zone)  # every new protocol starts with the Heater-Shaker latch open
        spec = self.deck['deck'][zone]
        return [zone, well, spec.get('aspirate_mm' if kind == 'aspirate' else 'dispense_mm', 1.0)]

    def take(self, source, ul, to):
        """Withdraw from a stock or product, enforcing reserves and product lifetimes."""
        if source in self.materials:
            m = self.materials[source]
            spare = m['virtual_available_ul'] - m['dead_volume_ul']
            require(ul <= spare + 1e-6, f'Insufficient {source}: {ul:g} uL requested, {spare:g} uL above its reserve')
            m['virtual_available_ul'] -= ul
            self.draws[source] += ul
            loc = [m['zone'], m['vial'], m.get('aspirate_height_mm', 1.0)]
            return loc, dict(root=source, lineage=[], concentration_mM=m['concentration_mM'], factor=1.0, kind='stock')
        products = self.state['products']
        require(source in products, f'Unknown source {source}: not a deck stock or a product made so far')
        p = products[source]
        spare = p['volume_ul'] - p['reserve_ul']
        require(ul <= spare + 1e-6, f'Insufficient {source}: {ul:g} uL requested, {spare:g} uL above its dead volume')
        if p.get('lifetime_s'):
            age = self.state['clock_s'] - p['created_s']
            require(age <= p['lifetime_s'] + 1e-6,
                    f"{source} is {age/3600:.2f} h old, beyond its {p['lifetime_s']/3600:g} h lifetime")
            p.setdefault('uses', []).append(dict(to=to, age_s=round(age, 1)))
        p['volume_ul'] = round(p['volume_ul'] - ul, 6)
        p['withdrawals'].append(dict(to=to, ul=round(ul, 6), t_s=round(self.state['clock_s'], 1), segment=self.segment))
        zone, well = p['loc']
        return self.where(zone, well, 'aspirate'), p

    def pipette_for(self, ul, rapid=False):
        p50, p1000 = self.deck['pipettes']['p50'], self.deck['pipettes']['p1000']
        minimum = self.deck['constraints']['min_transfer_ul']
        require(ul >= minimum - 1e-9, f'{ul:g} uL is below the {minimum:g} uL minimum transfer')
        key = 'p50' if ul <= p50['max_ul'] and not rapid else 'p1000'
        spec = self.deck['pipettes'][key]
        chunks = plan_transfer_chunks(ul, spec['max_ul'], spec['min_ul'])  # shared with src/sers_engine
        require(not rapid or len(chunks) == 1, f'Rapid addition of {ul:g} uL does not fit one dispense')
        return key, [round(c, 4) for c in chunks]

    def mix_spec(self, key, volume, reps):
        default = self.deck['mixing']['default_ul'][key]
        ul = min(default, self.deck['pipettes'][key]['max_ul'], self.deck['mixing']['max_fraction_of_volume']*volume)
        return dict(reps=reps, ul=round(max(ul, self.deck['pipettes'][key]['min_ul']), 2))

    def latch(self, zone):
        if zone == SHAKER and not self.latched:
            self.act('latch', 3, 'close Heater-Shaker labware latch', module=SHAKER)
            self.latched = True

    # ---- unit operations ---------------------------------------------------------------------------------
    def add(self, source, to, zone, well, ul, *, fill_after, mode='normal', flow='normal', mix=False, reps=3,
            drops=None, drop_ul=None, interval_s=0, shake_rpm=None):
        self.latch(zone)
        dest = self.where(zone, well, 'dispense')
        detail = f'{ul:g} uL {source} -> {to} ({zone} {well}, {mode})'
        if mode == 'dropwise':
            key = 'p50' if drop_ul <= self.deck['pipettes']['p50']['max_ul'] else 'p1000'
            require(drop_ul >= self.deck['constraints']['min_transfer_ul'] - 1e-9, f'Drop of {drop_ul:g} uL is below the minimum transfer')
            per_load = max(1, int(self.deck['pipettes'][key]['max_ul']//drop_ul))
            groups = [[drop_ul]*min(per_load, drops-i) for i in range(0, drops, per_load)]
            tip = self.tip(key)
            src, rec = self.take(source, ul, to)
            seconds = self.t['tip_s'] + len(groups)*self.t['chunk_s'] + drops*self.t['drop_s'] + \
                (drops-1)*(interval_s + (self.t['shake_start_stop_s'] if shake_rpm else 0))
            self.act('dropwise', seconds, detail, pipette=key, tip=tip, source=src, dest=dest, groups=groups,
                     interval_s=interval_s, shake_rpm=shake_rpm if zone == SHAKER else None, module=zone)
            return rec
        rapid = mode == 'rapid'
        key, chunks = self.pipette_for(ul, rapid)
        tip = self.tip(key)
        src, rec = self.take(source, ul, to)
        mixing = None
        if rapid or mix:
            mixing = dict(self.mix_spec(key, fill_after, reps), mm=self.deck['deck'][zone].get('aspirate_mm', 1.0))
        seconds = self.t['tip_s'] + len(chunks)*self.t['chunk_s'] + (mixing['reps']*self.t['mix_rep_s'] if mixing else 0)
        self.act('transfer', seconds, detail, pipette=key, tip=tip, source=src, dest=dest, chunks=chunks,
                 flow='rapid' if rapid else flow, mix=mixing)
        return rec

    def pipette_mix(self, zone, well, volume, reps):
        self.latch(zone)
        spec = self.mix_spec('p1000', volume, reps)
        self.act('mix', self.t['tip_s'] + reps*self.t['mix_rep_s'], f'pipette mix {zone} {well} {reps}x {spec["ul"]:g} uL',
                 pipette='p1000', tip=self.tip('p1000'), dest=self.where(zone, well, 'aspirate'), **spec)

    def temperature(self, module, c, hold_s=0):
        zone = self.deck['deck'][module]
        current = self.temps.get(module, self.deck['ambient_c'])
        if c == 'off':
            self.act('temperature', 2, f'{module} heater off', module=module, c='off')
            self.temps[module] = self.deck['ambient_c']
        else:
            require(zone['min_c'] <= c <= zone['max_c'], f'{c} C is outside the {module} range')
            require(zone.get('can_cool', True) or c >= self.deck['ambient_c'], f'{module} cannot cool below ambient')
            rate = self.t['hs_heat_s_per_c'] if zone.get('can_shake') else self.t['tm_ramp_s_per_c']
            self.act('temperature', abs(c - current)*rate, f'{module} to {c} C', module=module, c=c)
            self.temps[module] = c
        if hold_s:
            self.act('delay', hold_s, f'hold {hold_s:g} s on {module}', seconds=hold_s)

    def shake(self, rpm, seconds, heater='off'):
        zone = self.deck['deck'][SHAKER]
        require(zone['min_rpm'] <= rpm <= zone['max_rpm'], f'{rpm} rpm is outside the Heater-Shaker range')
        self.latch(SHAKER)
        if heater != 'off' and self.temps.get(SHAKER) != heater:
            self.temperature(SHAKER, heater)
        self.act('shake', seconds + self.t['shake_start_stop_s'], f'shake {rpm:g} rpm for {seconds:g} s, then stop',
                 module=SHAKER, rpm=rpm, seconds=seconds)

    def register(self, pid, kind, zone, well, volume, **extra):
        require(pid not in self.state['products'], 'Duplicate product id ' + pid)
        self.state['products'][pid] = dict(kind=kind, loc=[zone, well], volume_ul=round(volume, 6), initial_ul=round(volume, 6),
            reserve_ul=self.deck['deck'][zone].get('dead_volume_ul', 0), withdrawals=[], segment=self.segment,
            created_s=round(self.state['clock_s'], 1), **extra)
        return self.state['products'][pid]

    # ---- stages ------------------------------------------------------------------------------------------
    def run_stage(self, plan, pid, well=None):
        require(not plan['errors'], f"Stage {plan['stage']} has unresolved errors: {plan['errors'][:3]}")
        self.stage = plan['stage']
        zone = plan['vessel']['zone']
        well = self.allocate(zone, well or plan['vessel'].get('well'))
        self.comment(f"STAGE {plan['stage']} -> {pid} ({plan['card']}, scale {plan['scale']['value']:g}, {zone} {well})")
        agit = {k: v['value'] for k, v in (plan.get('agitation') or {}).items()}
        volume, parents, lineage, created, product = 0.0, [], [], None, None
        for s in plan['steps']:
            v = s['values']
            if s['skill'] == 'temperature_hold':
                self.temperature(v['module'], v['setpoint_c'])
                if v.get('pipette_mix'):
                    self.pipette_mix(*(product['loc'] if product else (zone, well)), volume, v.get('pipette_mix_reps', 5))
                if v.get('hold_s'):
                    self.act('delay', v['hold_s'], f"hold {v['hold_s']:g} s on {v['module']}", seconds=v['hold_s'])
            elif s['skill'] == 'shake_incubate':
                self.shake(v['rpm'], v['duration_s'], v.get('heater_c', 'off'))
            elif v.get('relocate'):
                product = product or self._product(pid, plan, zone, well, volume, parents, lineage, created)
                target = v['relocate']
                new = self.allocate(target)
                moved = v['ul']
                self.add(pid, pid, target, new, moved, fill_after=moved)
                product.setdefault('history', []).append(dict(moved_from=list(product['loc']), moved_to=[target, new],
                                                              ul=moved, t_s=round(self.state['clock_s'], 1)))
                product.update(loc=[target, new], volume_ul=round(moved, 6), initial_ul=round(moved, 6),
                               reserve_ul=self.deck['deck'][target]['dead_volume_ul'])
            else:
                source = v.get('stock') or v['parent']
                volume += v['ul']
                rec = self.add(source, pid, zone, well, v['ul'], fill_after=volume, mode=v.get('mode', 'normal'),
                               flow=v.get('flow', 'normal'), mix=v.get('mix_after', False), reps=v.get('mix_reps', 3),
                               drops=v.get('drops'), drop_ul=v.get('drop_ul'), interval_s=v.get('drop_interval_s', 0),
                               shake_rpm=agit.get('rpm'))
                if rec.get('kind') != 'stock':
                    parents.append(source)
                    lineage += rec['lineage']
                created = self.state['clock_s']
                if agit and zone == SHAKER and v.get('mode') != 'dropwise':
                    self.shake(agit['rpm'], agit['between_additions_s'])
        return product or self._product(pid, plan, zone, well, volume, parents, lineage, created)

    def _product(self, pid, plan, zone, well, volume, parents, lineage, created):
        p = self.register(pid, plan['stage'], zone, well, volume, card=plan['card'], scale=plan['scale']['value'],
                          parents=list(dict.fromkeys(parents)), lineage=list(dict.fromkeys(lineage + [pid])), root=pid,
                          factor=1.0, concentration_mM=None, flags=list(plan.get('product_flags', [])),
                          lifetime_s=(plan.get('lifetime_s') or {}).get('value'))
        p['created_s'] = round(created if created is not None else self.state['clock_s'], 1)
        if 'ammoniacal_silver' in p['flags']:
            self.state['disposal'].append(dict(product=pid, loc=[zone, well], hazard='ammoniacal silver',
                action='Quench and dispose the same day; never store or let dry.', scheduled_by='agent', closed=False))
        return p

    def vacuum_robot(self, source, request, wash_source='water'):
        """Robot side of membrane diafiltration; vacuum passes are instrument markers (not in the Protocol API)."""
        self.stage = 'purification'
        filters = [self.allocate('filter_plate', w) for w in request['wells']]
        self.comment('PURIFICATION vacuum_membrane: robot liquid handling; vacuum passes are a simulated instrument tool')
        for w in filters:
            self.add(source, 'FILTER_'+w, 'filter_plate', w, request['load_volume_uL'], fill_after=request['load_volume_uL'])
        self.act('instrument', 0, 'vacuum pass 1 (simulated instrument)', text='VACUUM PASS 1 (simulated Vacuum Module, outside the Protocol API)')
        for n in range(request['wash_cycles']):
            for w in filters:
                self.add(wash_source, 'FILTER_'+w, 'filter_plate', w, request['wash_volume_uL'], fill_after=request['wash_volume_uL'])
            self.act('instrument', 0, f'vacuum pass {n+2} (simulated instrument)',
                     text=f'VACUUM PASS {n+2} (simulated Vacuum Module, outside the Protocol API)')
        pool_zone, pool_well = request['pool_into']['zone'], self.allocate(request['pool_into']['zone'], request['pool_into']['well'])
        planned = request['recover_volume_uL'] + request['planned_holdup_uL']
        for w in filters:
            self.add(wash_source, 'FILTER_'+w, 'filter_plate', w, request['recover_volume_uL'], fill_after=planned, mix=True, reps=5)
            key, chunks = self.pipette_for(planned)
            self.latch(pool_zone)
            self.act('transfer', self.t['tip_s'] + len(chunks)*self.t['chunk_s'], f'pool {planned:g} uL retentate {w} -> {pool_zone} {pool_well}',
                     pipette=key, tip=self.tip(key), source=self.where('filter_plate', w, 'aspirate'),
                     dest=self.where(pool_zone, pool_well, 'dispense'), chunks=chunks, flow='normal', mix=None)
        return pool_zone, pool_well

    def downstream(self, doc):
        """The unchanged I6 dilution and deposition design (legacy Preparation/Deposit grammar), on the Flex P50."""
        self.stage = 'downstream'
        dep = self.deck['deposition']
        self.comment('DOWNSTREAM: product and reporter dilutions, then paper deposition (control stages)')
        for raw in doc.get('preparations', []):
            prep = Preparation.model_validate(raw)
            well = self.allocate('plate', prep.well)
            volume = prep.take_ul + prep.water_ul
            require(volume <= dep['max_well_fill_ul'], 'Preparation overflow ' + prep.id)
            if prep.water_ul:
                self.add('water', prep.id, 'plate', well, prep.water_ul, fill_after=prep.water_ul)
            rec = self.add(prep.source, prep.id, 'plate', well, prep.take_ul, fill_after=volume, mix=True,
                           reps=dep['preparation_mix']['reps'])
            self.actions[-1]['mix']['ul'] = dep['preparation_mix']['ul']
            c = rec['concentration_mM']
            self.register(prep.id, 'preparation', 'plate', well, volume, parent=prep.source, root=rec['root'],
                          lineage=list(rec['lineage']), factor=rec['factor']*volume/prep.take_ul,
                          concentration_mM=c*prep.take_ul/volume if c is not None else None)
            self.state['products'][prep.id]['reserve_ul'] = dep['plate_dead_volume_ul']
        for raw in doc.get('prints', []):
            job = Deposit.model_validate(raw)
            src = job.source
            require(src == 'water' or self.state['products'].get(src, {}).get('kind') == 'preparation',
                    'Only water or prepared wells can be printed: ' + src)
            if job.wait_before_s:
                self.act('delay', job.wait_before_s, f'wait {job.wait_before_s:g} s before {src}', seconds=job.wait_before_s)
            for layer in range(job.layers):
                if layer and job.interval_s:
                    self.act('delay', job.interval_s, f'interval {job.interval_s:g} s between layers', seconds=job.interval_s)
                for pos in job.positions:
                    require(pos in wells(self.deck, 'paper'), 'Invalid paper position ' + pos)
                    lo = self.deck['pipettes']['p50']['low_volume_min_ul']
                    require(lo <= job.ul <= self.deck['pipettes']['p50']['low_volume_max_ul'] - dep['air_gap_ul'],
                            f'Drop of {job.ul:g} uL is outside the P50 low-volume range')
                    loc, rec = self.take(src, job.ul, 'paper:'+pos)
                    self.state['paper'].setdefault(pos, []).append(dict(source=src, root=rec['root'], lineage=list(rec['lineage']),
                        ul=job.ul, factor=rec['factor'], concentration_mM=rec['concentration_mM'],
                        scheduled_s=round(self.state['clock_s'], 1), segment=self.segment))
                    self.act('drop', self.t['tip_s'] + self.t['drop_s'] + dep['post_dispense_delay_s'],
                             f'{job.ul:g} uL drop {src} -> paper {pos}', pipette='p50', tip=self.tip('p50'),
                             source=loc, dest=['paper', pos], ul=job.ul)
        if doc.get('final_dry_s'):
            self.act('delay', doc['final_dry_s'], f"final drying {doc['final_dry_s']:g} s", seconds=doc['final_dry_s'])


def run(ctx):
    if not ctx.is_simulating():
        raise RuntimeError('Physical execution is prohibited')
    ctx.load_trash_bin(SETUP['trash_slot'])
    lab, mods = {}, {}
    for name, spec in SETUP['deck'].items():
        extra = {k: spec[k] for k in ('namespace', 'version') if k in spec}
        if spec.get('module'):
            mods[name] = ctx.load_module(spec['module'], spec['slot'])
            host = mods[name].load_adapter(spec['adapter']) if spec.get('adapter') else mods[name]
            lab[name] = host.load_labware(spec['labware'], **extra)
        else:
            lab[name] = ctx.load_labware(spec['labware'], spec['slot'], **extra)
    pips = {k: ctx.load_instrument(s['name'], s['mount'], tip_racks=[lab[s['tiprack']]]) for k, s in SETUP['pipettes'].items()}
    low = {'on': False}

    def at(ref):
        return lab[ref[0]][ref[1]].bottom(ref[2])

    def rates(p, key, kind):
        flow = SETUP['pipettes'][key]['flow_ul_s']
        p.flow_rate.aspirate = flow['normal'] if kind == 'rapid' else flow[kind]
        p.flow_rate.dispense = flow[kind]

    def mode(key, want):
        if key == 'p50' and low['on'] != want:
            pips['p50'].configure_for_volume(SETUP['deposition']['drop_ul'] if want else SETUP['pipettes']['p50']['max_ul'])
            low['on'] = want

    for i, a in enumerate(ACTIONS):
        op = a['op']
        if op == 'comment':
            ctx.comment(a['text'])
        elif op == 'latch':
            mods[a['module']].close_labware_latch()
        elif op == 'temperature':
            m = mods[a['module']]
            if a['module'] == SETUP['shaker']:
                if a['c'] == 'off':
                    m.deactivate_heater()
                else:
                    m.set_and_wait_for_temperature(a['c'])
            elif a['c'] == 'off':
                m.deactivate()
            else:
                m.set_temperature(a['c'])
        elif op == 'shake':
            m = mods[a['module']]
            m.set_and_wait_for_shake_speed(a['rpm'])
            ctx.delay(seconds=a['seconds'])
            m.deactivate_shaker()
        elif op == 'delay':
            ctx.delay(seconds=a['seconds'])
        elif op == 'instrument':
            ctx.comment(a['text'])
            ctx.pause(a['text'])
        else:
            key = a['pipette']
            p = pips[key]
            mode(key, op == 'drop')
            p.pick_up_tip(lab[SETUP['pipettes'][key]['tiprack']][a['tip']])
            if op == 'transfer':
                rates(p, key, a['flow'])
                for v in a['chunks']:
                    p.aspirate(v, at(a['source']))
                    p.dispense(v, at(a['dest']))
                if a.get('mix'):
                    rates(p, key, 'normal')
                    p.mix(a['mix']['reps'], a['mix']['ul'], at([a['dest'][0], a['dest'][1], a['mix'].get('mm', 1.0)]))
            elif op == 'mix':
                rates(p, key, 'normal')
                p.mix(a['reps'], a['ul'], at(a['dest']))
            elif op == 'dropwise':
                rates(p, key, 'normal')
                total = sum(len(g) for g in a['groups'])
                n = 0
                for group in a['groups']:
                    p.aspirate(sum(group), at(a['source']))
                    for v in group:
                        p.dispense(v, at(a['dest']))
                        n += 1
                        if n < total:
                            if a.get('shake_rpm'):
                                m = mods[a['module']]
                                m.set_and_wait_for_shake_speed(a['shake_rpm'])
                                ctx.delay(seconds=a['interval_s'])
                                m.deactivate_shaker()
                            else:
                                ctx.delay(seconds=a['interval_s'])
            else:
                d = SETUP['deposition']
                rates(p, key, 'normal')
                p.aspirate(a['ul'], at(a['source']))
                p.air_gap(d['air_gap_ul'])
                p.dispense(a['ul'] + d['air_gap_ul'], lab['paper'][a['dest'][1]].bottom(d['z_mm']), push_out=d['push_out_ul'])
                ctx.delay(seconds=d['post_dispense_delay_s'])
            p.drop_tip()
        ctx.comment('EVENT ' + str(i) + ' ' + op)
    ctx.comment(DONE)


def protocol(deck, actions, title):
    setup = dict(deck=deck['deck'], pipettes=deck['pipettes'], trash_slot=deck['trash_slot'],
                 deposition=deck['deposition'], shaker=SHAKER)
    header = dict(protocolName=title, description='Generated by the I6 variant compiler. Simulation only.')
    notes = '\n'.join('# SAFETY: ' + n for n in deck['safety_notes'])
    return (f"{notes}\nrequirements = {{'robotType': 'Flex', 'apiLevel': {deck['api_level']!r}}}\n"
            f"metadata = {header!r}\nSETUP = {setup!r}\nACTIONS = {actions!r}\nDONE = {COMPLETION_LINE!r}\n"
            + inspect.getsource(run))
