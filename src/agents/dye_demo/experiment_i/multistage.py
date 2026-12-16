"""General simulation-only compiler for dependent reaction and substrate plans."""
from __future__ import annotations
from collections import defaultdict
import inspect
import math
from itertools import product
from pydantic import BaseModel, ConfigDict, Field

from ..component_ablation.v3_workflow import PLATE_WELLS, TIP_ORDER
from ..component_ablation.plans import COMPLETION_LINE


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, str_strip_whitespace=True)


class Reaction(Strict):
    id: str = Field(min_length=1)
    method: str
    vessel: str | None = None
    steps: list[str] = Field(min_length=1)


class Preparation(Strict):
    id: str = Field(min_length=1)
    source: str
    take_ul: float = Field(gt=0)
    water_ul: float = Field(ge=0)
    well: str | None = None


class Deposit(Strict):
    source: str
    positions: list[str] = Field(min_length=1)
    layers: int = Field(default=1, ge=1, le=10)
    ul: float = Field(default=4, gt=0)
    interval_s: float = Field(default=0, ge=0)
    wait_before_s: float = Field(default=0, ge=0)


class Segment(Strict):
    key: str = Field(min_length=1)
    reactions: list[Reaction] = Field(default_factory=list,max_length=12)
    preparations: list[Preparation] = Field(default_factory=list,max_length=96)
    prints: list[Deposit] = Field(default_factory=list)
    final_dry_s: float = Field(default=0, ge=0)


GRAMMAR = """Submit a JSON string per segment, using a new key to append or the same key to replace in place.
The ordered segments form ONE workflow. Each runs reactions, then preparations, then prints, then final_dry_s.
Use as many segments as needed. Each supports <=12 reactions. All occupy the same 24 tubes A1-D6,
96 plate wells and 96 paper positions A1-H12. Vessel and well optional. Use unique material IDs.
Reaction steps are strings with these exact space-delimited forms (uL and seconds, no units in strings):
add SOURCE UL
drip SOURCE TOTAL_UL COUNT INTERVAL_S
stir SECONDS RPM
shake SECONDS
age SECONDS
wash CYCLES RPM SECONDS_PER_CYCLE RINSE_UL_PER_CYCLE OUTPUT_UL
sonicate SECONDS
Every add/drip/preparation source must be an inventory key or a previously completed ID. Add water explicitly.
Stock concentrations are mM (nmol/uL). Use stock keys exactly. A drip is equally divided, each drop 4–20 uL.
Ordinary transfers are auto-partitioned, minimum 4 uL. Each preparation mixes 3 times at 15 uL automatically.
A print group uses one prepared source (or water), one list of positions and a common layer count.
interval_s applies between layers and wait_before_s before the group. Use separate groups for overlays.
Do not count incidental motion as drying. Racks automatically exchange at exhaustion, up to four total.
Washes consume DI for each rinse plus the requested resuspension volume. External processing is abstract.
Use list_skills and read_skill for the relevant methods. Validate and generate after all segments, then
simulate_protocol once. A failed submission leaves previous valid segments intact. No real execution.
Return JSON with string status and summary. Avoid including a plan in the final response."""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(value):
    v = float(value)
    require(math.isfinite(v) and v > 0, 'Expected a positive finite quantity')
    return v


def decode(step):
    parts = step.split()
    require(parts, 'Empty operation')
    tag, *args = parts
    fields = {'add':'source ul', 'drip':'source ul count spacing', 'stir':'seconds rpm',
              'shake':'seconds', 'age':'seconds', 'sonicate':'seconds',
              'wash':'cycles rpm seconds rinse_ul output_ul'}
    require(tag in fields and len(args)==len(fields[tag].split()), 'Invalid operation: '+step)
    values = {k:(v if k=='source' else number(v)) for k,v in zip(fields[tag].split(),args)}
    for key in ('count','cycles'):
        if key in values:
            require(values[key].is_integer() and values[key]<=100,'Invalid count')
            values[key] = int(values[key])
    return dict(op=tag,**values)


def compile_plan(cfg, segments):
    """Check one session from a fresh fixed deck. No scientific target or reference is consulted."""
    limits = cfg['safety']
    tube = cfg['deck']['heater']
    ext = cfg['external']
    lo,hi = limits['p20_min_volume_ul'],limits['p20_max_volume_ul']
    tubes = [a+b for a,b in product('ABCD','123456')]
    stocks = cfg['materials']
    require(len({s['vial'] for s in stocks.values()})==len(stocks)<=8, 'Stock deck conflict')
    require(len({d['slot'] for d in cfg['deck'].values()})==len(cfg['deck']), 'Deck slots overlap')
    inventory = {}
    for key,s in stocks.items():
        require(s['dead_volume_ul'] < s['virtual_available_ul'] <= 20000,'Invalid stock volume')
        inventory[key] = dict(kind='stock',loc=['tuberack',s['vial']],root=key,factor=1.,
            initial_ul=s['virtual_available_ul'],remaining_ul=s['virtual_available_ul'],reserve_ul=s['dead_volume_ul'],
            concentration_mM=s['concentration_mM'],lineage=[],withdrawals=[])
    nodes, actions, processes, edges = {}, [], [], []
    paper = defaultdict(list)
    used = {'heater':[], 'plate':[]}
    tips = waste = clock = final_dry = 0
    seen = set()
    tip_batches = [[]]

    def allocate(zone, chosen):
        choices = tubes if zone=='heater' else PLATE_WELLS
        available = [p for p in choices if p not in used[zone]]
        require(available and (not chosen or chosen in available),f'Unavailable {zone} position {chosen}')
        pos = chosen or available[0]
        used[zone].append(pos)
        return [zone,pos]

    def act(op, **params):
        actions.append(dict(op=op,segment=segment.key,**params))

    def register(key, kind, loc, volume, reserve, **extra):
        require(key not in inventory, 'Duplicate material '+key)
        require(volume>=reserve, 'Insufficient volume for reserve at '+key)
        nodes[key] = inventory[key] = dict(kind=kind,loc=loc,initial_ul=volume,remaining_ul=volume,
                                          reserve_ul=reserve,withdrawals=[],**extra)

    def draw(src, dest, ul, mode='transfer'):
        require(src in inventory,'Product not available before use: '+src)
        s = inventory[src]
        require(s['remaining_ul']-ul>=s['reserve_ul']-1e-7,f'Insufficient {src} for {ul:g} uL plus reserve')
        s['remaining_ul'] -= ul
        s['withdrawals'].append(dict(to=dest,ul=ul,mode=mode))
        edges.append([src,dest,ul,mode])
        return s

    def move(src,dest,loc,ul,drop=False,mix=False):
        nonlocal tips
        cap = hi-(cfg['print']['air_gap_ul'] if drop else 0)
        count = 1 if drop else math.ceil(ul/cap)
        require(lo<=ul/count<=cap,f'P20 volume invalid: {ul} uL from {src}')
        s = draw(src,dest,ul)
        if len(tip_batches[-1])==len(TIP_ORDER):
            require(len(tip_batches)<ext['total_tip_racks'],'No replacement tip rack available')
            tip_batches.append([])
            act('replace_rack',rack=len(tip_batches))
        tip = TIP_ORDER[len(tip_batches[-1])]
        tip_batches[-1].append(tip)
        tips += 1
        act('drop' if drop else 'transfer',source=s['loc'],dest=loc,ul=ul,chunks=count,tip=tip,mix=mix)
        return s

    def wait(seconds):
        nonlocal clock
        if seconds:
            act('wait',seconds=seconds)
            clock += seconds

    for raw in segments:
        segment = Segment.model_validate(raw)
        require(segment.key not in seen,'Duplicate segment key')
        seen.add(segment.key)
        require(not final_dry,'Place final drying only in the last segment')
        for rx in segment.reactions:
            loc = allocate('heater',rx.vessel)
            path,steps,parents = [],[],[]
            volume = 0.
            before_wash = None
            for line in rx.steps:
                step = decode(line)
                tag = step['op']
                if tag in ('add','drip'):
                    src,ul = step['source'],step['ul']
                    count = step.get('count',1)
                    volume += ul
                    require(volume<=tube['capacity_ul']+1e-7,'Reaction overflow '+rx.id)
                    if tag=='drip':
                        require(count>=2 and lo<=ul/count<=hi,'Invalid individual drip volume')
                    for i in range(count):
                        if i:
                            wait(step['spacing'])
                        s = move(src,rx.id,loc,ul/count)
                    if s['lineage']:
                        parents.append(s['root'])
                        path.extend(s['lineage'])
                    step.update(root=s['root'],factor=s['factor'],nmol=ul*s['concentration_mM']
                                if s['concentration_mM'] is not None else None)
                else:
                    require(volume>0,'Cannot process empty product')
                    duration = step['seconds']*step.get('cycles',1)
                    event = dict(product=rx.id,operation=tag,input_ul=volume,duration_s=duration,
                                 parameters=step,simulation='external assumption',location=loc)
                    if tag=='wash':
                        if before_wash is None:
                            before_wash = volume
                        require(max(step['rinse_ul'],step['output_ul'])<=tube['capacity_ul'],'Wash overflow')
                        rinse = step['cycles']*step['rinse_ul']
                        draw('water',rx.id,rinse+step['output_ul'],'external_exchange')
                        waste += volume+rinse
                        require(waste<=ext['liquid_waste_capacity_ul'],'External waste full')
                        volume = step['output_ul']
                        event.update(assumed_solids_recovery=1.,waste_ul=event['input_ul']+rinse)
                    event.update(output_ul=volume,net_volume_loss_ul=event['input_ul']-volume)
                    processes.append(event)
                    act('external',event=event)
                    clock += duration
                steps.append(step)
            register(rx.id,'reaction',loc,volume,tube['dead_volume_ul'],root=rx.id,factor=1.,
                     concentration_mM=None,method=rx.method,parents=list(dict.fromkeys(parents)),
                     lineage=list(dict.fromkeys(path+[rx.id])),steps=steps,reaction_ul=before_wash or volume)
        for prep in segment.preparations:
            loc = allocate('plate',prep.well)
            volume = prep.take_ul+prep.water_ul
            require(volume<=limits['max_well_fill_ul'],'Preparation overflow '+prep.id)
            if prep.water_ul:
                move('water',prep.id,loc,prep.water_ul)
            s = move(prep.source,prep.id,loc,prep.take_ul,mix=True)
            c = s['concentration_mM']
            register(prep.id,'preparation',loc,volume,limits['plate_dead_volume_ul'],
                     root=s['root'],parent=prep.source,lineage=s['lineage'],factor=s['factor']*volume/prep.take_ul,
                     concentration_mM=c*prep.take_ul/volume if c is not None else None)
        for job in segment.prints:
            src = job.source
            require(src in inventory and (inventory[src]['kind']=='preparation' or src=='water'),
                    'Only water or prepared wells can be printed: '+src)
            wait(job.wait_before_s)
            for layer in range(job.layers):
                if layer:
                    wait(job.interval_s)
                for pos in job.positions:
                    require(pos in PLATE_WELLS, 'Invalid paper position '+pos)
                    ident = 'paper:'+pos
                    s = move(src,ident,['paper',pos],job.ul,drop=True)
                    paper[pos].append(dict(source=src,root=s['root'],lineage=s['lineage'],ul=job.ul,
                        factor=s['factor'],concentration_mM=s['concentration_mM'],scheduled_s=clock))
        final_dry = segment.final_dry_s
        wait(final_dry)
    draws = {k:s['virtual_available_ul']-inventory[k]['remaining_ul'] for k,s in stocks.items()}
    return dict(materials=inventory,products=nodes,edges=edges,processes=processes,paper=dict(paper),
        source_draws=draws,occupancy=used,tip_batches=tip_batches,tips=tips,external_waste_ul=waste,
        final_dry_s=final_dry,commanded_hold_s=clock,actions=actions)


def run(ctx):
    if not ctx.is_simulating():
        raise RuntimeError('Physical execution is prohibited')
    lab = {}
    for name,spec in SETUP['deck'].items():
        if name=='heater':
            lab[name] = ctx.load_module(spec['module'],str(spec['slot'])).load_labware(spec['load_name'])
        else:
            lab[name] = ctx.load_labware(spec['load_name'],str(spec['slot']),
                                         **{k:spec[k] for k in ('namespace','version') if k in spec})
    p = ctx.load_instrument(SETUP['pipette']['name'],SETUP['pipette']['mount'],tip_racks=[lab['tiprack']])
    p.flow_rate.aspirate = SETUP['flow_rates']['aspirate']
    p.flow_rate.dispense = SETUP['flow_rates']['dispense']
    heights = {'heater':1.0,'plate':0.3,'tuberack':4.0}
    for i,a in enumerate(ACTIONS):
        op = a['op']
        if op=='replace_rack':
            ctx.pause('Virtual replacement of tip rack and disposal of previous tips')
            p.reset_tipracks()
        elif op=='external':
            e = a['event']
            ctx.comment('ABSTRACT ONLY '+e['product']+' '+e['operation']+' '+str(e['duration_s'])+' s')
        elif op=='wait':
            ctx.delay(seconds=a['seconds'])
        else:
            sz,s = a['source']
            dz,d = a['dest']
            src,dst = lab[sz][s],lab[dz][d]
            p.pick_up_tip(lab['tiprack'][a['tip']])
            vol = a['ul']/a['chunks']
            for _ in range(a['chunks']):
                p.aspirate(vol,src.bottom(heights[sz]))
                if op=='drop':
                    air = SETUP['print']['air_gap_ul']
                    p.air_gap(air)
                    p.dispense(vol+air,dst.bottom(SETUP['print']['z_mm']),push_out=SETUP['print']['push_out_ul'])
                    ctx.delay(seconds=SETUP['print']['post_dispense_delay_s'])
                else:
                    p.dispense(vol,dst.top(-1))
            if a['mix']:
                p.mix(SETUP['mixing']['reps'],SETUP['mixing']['volume_ul'],dst.bottom(0.3))
            p.drop_tip()
        ctx.comment('EVENT '+str(i)+' '+op)
    ctx.comment(DONE)


def protocol(cfg, graph):
    setup = {k:cfg[k] for k in ('deck','pipette','flow_rates','print','mixing')}
    return ("metadata = {'apiLevel':'2.15'}\n"+f"SETUP = {setup!r}\nACTIONS = {graph['actions']!r}\n"
            +f"DONE = {COMPLETION_LINE!r}\n"+inspect.getsource(run))
