"""Read saved Opentrons traces without executing a protocol or inferring private reasoning."""
from collections import defaultdict
import re

from .evaluation_policy import CheckLog, quantity
from .evaluation_semantics import minimum_waits

_MOVE = re.compile(r'(Aspirating|Dispensing)\s+([\d.eE+-]+)\s*(uL|µL|μL|mL)\s+(?:from|into)\s+([A-P]\d+)\s+of\s+(.+)',re.I)
_SLOT = re.compile(r'\bslot\s+(\d+)\b',re.I)


def parse_trace(text):
    transfers=[];mixes=[];delays=[];thermal=[];problems=[];aspirations=[];tips={};current=None;stack=[];air_next=False;clock=0.0
    def destination(line):
        match=re.search(r'(?:from|into)\s+([A-P]\d+)\s+of\s+.+?\bslot\s+(\d+)\b',line,re.I)
        return (match[2],match[1].upper()) if match else None
    for number,line in enumerate(text.splitlines(),1):
        temperature=re.search(r'Setting Temperature Module temperature to\s*([\d.+-]+)',line,re.I)
        if temperature:thermal.append(dict(temperature_c=float(temperature[1]),line=number))
        waiting=re.search(r'Delaying for\s+([\d.]+)\s+minutes?\s+and\s+([\d.]+)\s+seconds?',line,re.I)
        if waiting:
            seconds=60*float(waiting[1])+float(waiting[2]);clock+=seconds
            delays.append(dict(seconds=seconds,programmed_seconds=clock,line=number));continue
        if 'Picking up tip from' in line:
            current=destination(line);tips.setdefault(current,dict(rack_sources=set(),mixed=False))
            if stack:problems.append(dict(code='unaccounted_liquid',line=number))
            stack=[];continue
        if re.match(r'\s*Air gap\b',line,re.I):
            match=re.search(r'Air gap of\s+([\d.]+)',line,re.I)
            if match:
                stack.append(dict(kind='air',volume=float(match[1])))
                aspirations.append(dict(kind='air',volume_ul=float(match[1]),held_volume_ul=sum(x['volume'] for x in stack),line=number))
            # Simulator versions print either a quantified header or an
            # unquantified header followed by the actual air aspiration.
            air_next='skip' if match else 'record';continue
        match=_MOVE.search(line)
        if not match:continue
        slot=_SLOT.search(match[5])
        if not slot:
            problems.append(dict(code='unresolved_location',line=number));continue
        location=(slot[1],match[4].upper());volume=quantity(match[2]+' '+match[3],'uL')
        if match[1].lower()=='aspirating':
            if air_next:
                if air_next=='record':
                    stack.append(dict(kind='air',volume=volume))
                    aspirations.append(dict(kind='air',volume_ul=volume,held_volume_ul=sum(x['volume'] for x in stack),line=number))
                air_next=False;continue
            state=tips.setdefault(current,dict(rack_sources=set(),mixed=False))
            stack.append(dict(kind='liquid',source=location,volume=volume,line=number))
            aspirations.append(dict(kind='liquid',volume_ul=volume,held_volume_ul=sum(x['volume'] for x in stack),line=number))
            continue
        left=volume
        while left>1e-7 and stack:
            item=stack[-1];taken=min(left,item['volume']);item['volume']-=taken;left-=taken
            if item['kind']=='liquid':
                row=dict(source=item['source'],destination=location,volume_ul=taken,line=number,
                         aspiration_line=item['line'],programmed_seconds=clock,tip=current)
                (mixes if item['source']==location else transfers).append(row)
            if item['volume']<1e-7:stack.pop()
        if left>0.051:problems.append(dict(code='dispense_without_tracked_aspiration',line=number,volume_ul=left))
    if any(i['kind']=='liquid' and i['volume']>0.05 for i in stack):
        problems.append(dict(code='unaccounted_liquid_at_end',line=len(text.splitlines())))
    return dict(transfers=transfers,mixes=mixes,delays=delays,thermal=thermal,problems=problems,aspirations=aspirations,
                complete='=== AI Agent Dilution -> Paper Print Demo Completed ===' in text,
                evidence_scope='Programmed transfers and holds only; no measured chemical outcome or physical elapsed reaction time.')


def expected_transfers(compiled,config):
    deck=config['deck'];rack=str(deck['tuberack']['slot']);plate=str(deck['plate']['slot']);paper=str(deck['paper']['slot'])
    heater=str((deck.get('heater') or {}).get('slot','3'))
    rows=[]
    for op in compiled.plan.operations:
        if op.kind not in ('transfer','synthesis_transfer','print'):continue
        source=op.source;dest=op.destination
        if op.kind=='print':src=(plate,source);dst=(paper,dest);volume=op.volume_ul*op.droplets
        else:
            src=(heater,source[7:]) if source.startswith('heater:') else (plate,source[6:]) if source.startswith('plate:') else (rack,source)
            dst=(heater,dest[7:]) if dest.startswith('heater:') else (plate,dest)
            volume=op.volume_ul
        rows.append(dict(source=src,destination=dst,volume_ul=volume))
    return rows


def assess_trace(trace,compiled,config,*,request='',tolerances=None,context=None):
    log=CheckLog(tolerances,context)
    if compiled.plan is None:
        log.add('trace/expected_operations','execution_success','Verify executed transfers against the actual configuration',
                'Compilable actual configuration',None,status='NOT_EVALUATED',error_type='missing_operation_target')
        return log.records
    def totals(rows):
        result=defaultdict(float)
        for row in rows:result[(tuple(row['source']),tuple(row['destination']))]+=row['volume_ul']
        return result
    actual=totals(trace['transfers']);expected=totals(expected_transfers(compiled,config))
    log.add('trace/parse','execution_success','Trace can be reconstructed without unaccounted liquid',[],trace['problems'],
            error_type='unverifiable_execution_trace')
    instrument=re.search(r'p(\d+)',config.get('pipette',{}).get('name',''))
    capacity=float(instrument[1]) if instrument else config['safety']['p20_max_volume_ul']
    maximum=min(capacity,config['safety'].get('p20_max_volume_ul',capacity))
    minimum=config['safety'].get('p20_min_volume_ul',0)
    invalid=[r for r in trace.get('aspirations',[]) if r['held_volume_ul']>maximum+1e-7 or
             (r['kind']=='liquid' and r['volume_ul']<minimum-1e-7)]
    row=log.add('trace/pipetting_feasibility','procedural_accuracy','Every liquid aspiration and liquid-plus-air payload respects the configured pipette bounds',
                [],invalid,error_type='unsafe_pipetting_subdivision')
    row['simulation_event']=[r['line'] for r in invalid]
    log.add('trace/transfer_routes','execution_success','Actual source and destination routes match the generated configuration',
            sorted(expected),sorted(actual),error_type='protocol_configuration_mismatch')
    for index,route in enumerate(sorted(set(expected)|set(actual))):
        row=log.add(f'trace/transfer_{index+1}','execution_success',f'Total liquid transfer {route[0]} -> {route[1]}',
                    expected.get(route,0),actual.get(route,0),unit='uL',tolerance=log.tolerances.total_volume_ul,
                    error_type='protocol_configuration_volume_mismatch')
        row['simulation_event']=[r['line'] for r in trace['transfers'] if (tuple(r['source']),tuple(r['destination']))==route]
    # A mixed reaction tip must never return to stock. Per-liquid policy also
    # forbids using a single tip for two different rack reagents.
    rack=str(config['deck']['tuberack']['slot']);seen={};violations=[]
    for item in sorted(trace['transfers']+trace['mixes'],key=lambda r:r['aspiration_line']):
        state=seen.setdefault(tuple(item['tip']) if item['tip'] else None,dict(rack=set(),mixed=False))
        source=tuple(item['source'])
        if source[0]==rack:
            if config['tips']['policy']=='per_liquid' and (state['mixed'] or (state['rack'] and source not in state['rack'])):
                violations.append(dict(line=item['aspiration_line'],tip=item['tip'],source=source))
            state['rack'].add(source)
        if item['source']==item['destination']:state['mixed']=True
    log.add('trace/contamination','procedural_accuracy','No observed mixed-tip return to stock or cross-reagent tip reuse',[],violations,
            error_type='contamination_risk')
    wf=config.get('v4_workflow') or {}
    batch=(wf or config.get('v3_workflow') or {}).get('synthesis_batch') or {}
    if wf and batch.get('mode')=='per_reaction_ambient':
        log.add('trace/no_thermal_activation','procedural_accuracy','Ambient workflow must not activate module heating or cooling',
                [],trace.get('thermal',[]),error_type='unrequested_heating_or_cooling')
    elif batch.get('temperature_c') is not None:
        temperatures=trace.get('thermal',[])
        log.add('trace/thermal_setpoint_count','procedural_accuracy','Requested thermal setpoint was programmed',1,len(temperatures),error_type='missing_thermal_operation')
        for index,event in enumerate(temperatures):
            row=log.add(f'trace/thermal_setpoint/{index+1}','procedural_accuracy','Programmed module setpoint matches the actual configuration',
                        batch['temperature_c'],event['temperature_c'],unit='C',tolerance=log.tolerances.temperature_c,error_type='incorrect_temperature')
            row['simulation_event']=event['line']
        for field in ('duration_min','cooling_min'):
            if batch.get(field):
                seconds=quantity(batch[field],'min')
                log.add('trace/thermal/'+field,'procedural_accuracy','Requested programmed thermal hold is present in the trace',
                        True,any(abs(r['seconds']-seconds)<=log.tolerances.duration_seconds for r in trace['delays']),error_type='incorrect_thermal_hold')
    heater=str((config['deck'].get('heater') or {}).get('slot','3'))
    for reaction in batch.get('reactions',[]):
        location=(heater,reaction['vessel'])
        observed=[r for r in trace['mixes'] if tuple(r['source'])==location]
        expected_mixes=[s for s in reaction.get('steps',[]) if s['kind']=='mix'] if 'steps' in reaction else [dict(reps=reaction.get('mixing_reps',3))]
        log.add('trace/mixing/'+reaction['vessel'],'procedural_accuracy','Requested mixing aspirations were executed',
                sum(s['reps'] for s in expected_mixes),len(observed),error_type='incorrect_mixing')
    if wf:
        # Reconstruct order/mixing/holds from physical events, not protocol comments
        # or Python source layout. Independent whole-reaction order is flexible.
        streams=defaultdict(list);active=None;visits=[]
        for row in sorted(trace['transfers']+trace['mixes']+trace['delays'],key=lambda r:r['line']):
            if 'seconds' in row:
                if active:streams[active].append(dict(kind='delay',seconds=row['seconds']))
                continue
            destination=tuple(row['destination'])
            if destination[0]!=heater:active=None;continue
            active=destination[1]
            if not visits or visits[-1]!=active:visits.append(active)
            item=dict(kind='mix' if row['source']==row['destination'] else 'add',
                      source=tuple(row['source']),volume_ul=row['volume_ul'])
            group=streams[active]
            if group and group[-1]['kind']==item['kind'] and group[-1].get('source')==item['source']:
                if item['kind']=='add':group[-1]['volume_ul']+=item['volume_ul'];continue
                if abs(group[-1]['volume_ul']-item['volume_ul'])<1e-6:
                    group[-1]['reps']+=1;continue
            if item['kind']=='mix':item['reps']=1
            group.append(item)
        log.add('trace/complete_reactions_before_next','procedural_accuracy','Each ambient reaction is completed before beginning another',
                len(set(visits)),len(visits),error_type='interleaved_reactions')
        for reaction in (wf.get('synthesis_batch') or {}).get('reactions',[]):
            wanted=[]
            for step in reaction['steps']:
                if step['kind']=='add':wanted.append(dict(kind='add',source=(rack,str(config['materials'][step['material']]['vial'])),volume_ul=step['volume_ul']))
                elif step['kind']=='mix':wanted.append(dict(kind='mix',source=(heater,reaction['vessel']),volume_ul=step['volume_ul'],reps=step['reps']))
                else:wanted.append(dict(kind='delay',seconds=step['seconds']))
            observed=streams.get(reaction['vessel'],[])
            # The reduction step explicitly requires one aspiration/dispense;
            # ordinary reagent additions may be divided into feasible chunks.
            additions=[r for r in trace['transfers'] if tuple(r['destination'])==(heater,reaction['vessel'])]
            for index,step in enumerate(reaction['steps']):
                if step['kind']=='add' and step.get('single_dispense'):
                    source=(rack,str(config['materials'][step['material']]['vial']))
                    selected=[r for r in additions if tuple(r['source'])==source]
                    log.add(f'trace/single_dispense/{reaction["vessel"]}/{index}','procedural_accuracy',
                            'Requested single-dispense addition was delivered in one liquid transfer',1,len(selected),error_type='single_dispense_violation')
            log.add('trace/reaction_order/'+reaction['vessel'],'procedural_accuracy','Executed reaction operations have the required addition/mixing/hold sequence',
                    [s['kind'] for s in wanted],[s['kind'] for s in observed],error_type='incorrect_operation_sequence')
            for i,es in enumerate(wanted):
                ac=observed[i] if i<len(observed) else {}
                for field,value in es.items():
                    if field=='kind':continue
                    unit='uL' if field=='volume_ul' else 's' if field=='seconds' else None
                    tolerance=log.tolerances.reagent_volume_ul if unit=='uL' else log.tolerances.duration_seconds if unit=='s' else None
                    log.add(f'trace/reaction/{reaction["vessel"]}/{i+1}/{field}','procedural_accuracy','Executed synthesis step matches actual generated plan',
                            value,ac.get(field),unit=unit,tolerance=tolerance,error_type='protocol_procedure_mismatch')
        paper=str(config['deck']['paper']['slot']);plate=str(config['deck']['plate']['slot']);minima=minimum_waits(request)
        prints=[r for r in trace['transfers'] if r['destination'][0]==paper]
        for job in wf.get('print_jobs',[]):
            for position in job['positions']:
                observed=[r for r in prints if r['source']==(plate,job['source_well']) and r['destination']==(paper,position)]
                key='trace/print/'+job['source_well']+'/'+position
                log.add(key+'/layers','procedural_accuracy','Executed layer count',job['layers'],len(observed),error_type='incorrect_layer_count')
                for i,row in enumerate(observed):
                    log.add(key+f'/dose_{i+1}','procedural_accuracy','Executed deposition dose',job['droplet_volume_ul'],row['volume_ul'],
                            unit='uL',tolerance=log.tolerances.reagent_volume_ul,error_type='incorrect_print_volume')
                    if i:
                        delay=row['programmed_seconds']-observed[i-1]['programmed_seconds']
                        # Other independent jobs may add extra waiting; enforce the
                        # required minimum rather than an exact global stopwatch.
                        log.add(key+f'/wait_{i+1}','procedural_accuracy','Programmed wait between layers meets the requested minimum',
                                job['drying_interval_s'],delay,unit='s',tolerance=log.tolerances.duration_seconds,
                                mode='minimum',error_type='insufficient_wait')
        late=[j for j in wf.get('print_jobs',[]) if j.get('pre_stage_delay_s',0)>0]
        if late:
            first=next(i for i,j in enumerate(wf['print_jobs']) if j.get('pre_stage_delay_s',0)>0)
            base={(j['source_well'],p) for j in wf['print_jobs'][:first] for p in j['positions']}
            over={(j['source_well'],p) for j in wf['print_jobs'][first:] for p in j['positions']}
            b=[r['programmed_seconds'] for r in prints if (r['source'][1],r['destination'][1]) in base]
            o=[r['programmed_seconds'] for r in prints if (r['source'][1],r['destination'][1]) in over]
            log.add('trace/overprint_wait','procedural_accuracy','Reporter follows completion of all base deposition and the required hold',
                    late[0]['pre_stage_delay_s'],min(o)-max(b) if b and o else None,unit='s',
                    tolerance=log.tolerances.duration_seconds,mode='minimum',error_type='insufficient_wait')
        if wf.get('final_drying_s') is not None:
            after=[r for r in trace['delays'] if not prints or r['line']>max(p['line'] for p in prints)]
            log.add('trace/final_drying','procedural_accuracy','Final programmed drying was executed after printing',
                    wf['final_drying_s'],after[-1]['seconds'] if after else None,unit='s',tolerance=log.tolerances.duration_seconds,
                    mode='minimum' if wf['final_drying_s'] in minima else 'target',
                    error_type='incorrect_final_drying')
    return log.records
