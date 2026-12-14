"""Scientific relationships and physical requirements, independent of agent interfaces."""
from __future__ import annotations

import copy
import re
from types import SimpleNamespace

from .evaluation_policy import CheckLog, quantity


def normalize_units(config):
    def visit(value,key=''):
        if isinstance(value,dict):
            if 'value' not in value or 'unit' not in value:
                return {k:visit(v,k) for k,v in value.items()}
        elif isinstance(value,list):return [visit(v,key) for v in value]
        if value is None or isinstance(value,bool):return value
        unit = 'uL' if key.endswith('_ul') else 'mM' if key.endswith('_mM') else 's' if key.endswith('_s') else 'min' if key.endswith('_min') else 'C' if key.endswith('_c') else None
        if unit:
            try:return quantity(value,unit)/(60 if unit=='min' else 1)
            except (ValueError,TypeError):pass
        return value
    return visit(copy.deepcopy(config))


def compile_config(config):
    config = normalize_units(config)
    version = int(config.get("protocol_version") or 0)
    if version == 22:
        from .v4_workflow import compile_v4_plan
        return compile_v4_plan(copy.deepcopy(config))
    if version == 21:
        from .v3_workflow import compile_v3_plan
        return compile_v3_plan(copy.deepcopy(config))
    from src.agents.dye_demo.compiler import compile_plan
    return compile_plan(copy.deepcopy(config))


def chemical_identity(spec, key):
    # Chemical aliases, never sample-label aliases. Unknown identities are not
    # guessed from words such as "control" or "gold" in a sample identifier.
    value = spec.get("chemical_identity") or spec.get("formula") or spec.get("cas_number") or spec.get("label") or key
    value = re.sub(r"[^a-z0-9]", "", str(value).lower())
    return {"water":"h2o", "diwater":"h2o", "deionizedwater":"h2o", "distilledwater":"h2o",
            "r6g":"rhodamine6g", "ascorbicacid":"c6h8o6"}.get(value, value)


def model(config):
    """Normalize the actual configuration; never repair it with an expected recipe."""
    config = normalize_units(config)
    materials = config.get("materials") or {}
    bindings = {key:dict(identity=chemical_identity(spec,key), vial=spec.get("vial"),
                         concentration_mM=spec.get("concentration_mM"))
                for key,spec in materials.items() if isinstance(spec,dict)}
    wf = copy.deepcopy(config.get("v4_workflow") or config.get("v3_workflow"))
    try:compiled = compile_config(config)
    except Exception as exc:compiled = SimpleNamespace(ok=False,errors=[f'{type(exc).__name__}: {exc}'],plan=None,config=config)
    if wf is None:
        from .standardized_support import plan_evidence
        found = plan_evidence(compiled)["resolved_plan"]
        synthesis = found.get("synthesis")
        batch = None
        if synthesis:
            batch = dict(reactions=[dict(sample_id="",vessel=synthesis["vessel"],additions=synthesis["additions"])],
                         temperature_c=synthesis.get("temperature_c"),duration_min=synthesis.get("duration_min"))
        default_stock = found.get("dilution_stock") or next((k for k,v in materials.items() if v.get("role")=="sample"),None)
        dilutions = [dict(sample_id=d["well"],well=d["well"],stock=default_stock,factor=d["factor"],
                          stock_ul=d["stock_ul"],water_ul=d["diluent_ul"],preparation_volume_ul=d["total_ul"])
                     for d in found.get("dilutions",[])]
        jobs = [dict(sample_id=p["source"],source_well=p["source"],positions=[p["destination"]],
                     droplet_volume_ul=p["volume_ul"],layers=p["drops"],drying_interval_s=0,pre_stage_delay_s=0)
                for p in found.get("prints",[])]
        wf = dict(synthesis_batch=batch,dilutions=dilutions,print_jobs=jobs,replicates=found.get('replicates',1))
    synthesized={r.get('sample_id'):'heater:'+r['vessel'] for r in (wf.get('synthesis_batch') or {}).get('reactions',[])}
    for row in wf.get('dilutions',[]):
        row['stock']=synthesized.get(row['stock'],row['stock'])
    result = dict(workflow=wf,bindings=bindings,compiled=compiled,
                  instrument={k:config.get(k) for k in ("deck","pipette","liquid_handling","safety","flow_rates","mixing","tips","simulation_only")},
                  print_settings={k:v for k,v in config.get("print",{}).items() if k in
                                  ("z_mm","air_gap_ul","air_gap_height_mm","push_out_ul","blow_out","post_dispense_delay_s")})
    return result


def minimum_waits(request):
    values = set()
    for match in re.finditer(r"(?:at least|minimum(?: of)?)\s*(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?)\b",request,re.I):
        values.add(float(match[1])*(60 if match[2].lower().startswith('min') else 1))
    return values


def explicitly_required_ids(request, expected):
    wanted = set()
    for reaction in (expected.get("synthesis_batch") or {}).get("reactions",[]):
        sid = reaction.get("sample_id")
        if sid and re.search(r"\b"+re.escape(sid)+r"\b",request):wanted.add(sid)
    for prefix,start,end in re.findall(r"\b([A-Za-z_]+)(\d+)\s*[-–]\s*\1?(\d+)\b", request):
        wanted.update(f"{prefix}{i:0{len(start)}d}" for i in range(int(start),int(end)+1))
    return wanted


def concentrations(value):
    """Propagate known inventory concentrations through synthesis and plate sources."""
    sources={}
    for key,spec in value['bindings'].items():
        sources[key]={spec['identity']:quantity(spec['concentration_mM'],'mM')} if spec['concentration_mM'] is not None else {} if spec['identity']=='h2o' else None
    workflow=value['workflow']
    for reaction in (workflow.get('synthesis_batch') or {}).get('reactions',[]):
        adds=reaction.get('additions') or [s for s in reaction.get('steps',[]) if s['kind']=='add']
        total=sum(quantity(a['volume_ul'],'uL') for a in adds);contents={};unknown=False
        for addition in adds:
            stock=sources.get(addition['material']);volume=quantity(addition['volume_ul'],'uL')
            if stock is None:unknown=True;continue
            for chemical,concentration in stock.items():contents[chemical]=contents.get(chemical,0)+concentration*volume/total
        sources['heater:'+reaction['vessel']]=None if unknown else contents
    wells={}
    for row in workflow.get('dilutions',[]):
        fraction=quantity(row['stock_ul'],'uL')/quantity(row['preparation_volume_ul'],'uL')
        source=sources.get(row['stock'])
        contents={} if fraction==0 else None if source is None else {k:v*fraction for k,v in source.items()}
        wells[row['well']]=contents;sources['plate:'+row['well']]=contents
    return sources,wells


def stages(workflow):
    """Expand grouped jobs into per-source/per-destination requirements.

    Independent position ordering/job grouping is immaterial. Explicit stage
    boundaries and repeated deposits at a position remain distinguishable.
    """
    result, jobs, pause = [], [], 0
    for job in workflow.get("print_jobs",[]):
        delay = quantity(job.get("pre_stage_delay_s",0),"s")
        if delay and jobs:
            result.append(dict(wait_s=pause,jobs=jobs));jobs=[]
        if delay:pause=delay
        for position in job.get("positions",[]):
            jobs.append(dict(source_well=job["source_well"],position=position,
                             droplet_volume_ul=job["droplet_volume_ul"],layers=job["layers"],
                             drying_interval_s=job.get("drying_interval_s",0),sample_id=job.get("sample_id")))
    if jobs:result.append(dict(wait_s=pause,jobs=jobs))
    return result


def assess_configuration(actual_config, expected_config, request="", *, tolerances=None, context=None, reproduction=False):
    log = CheckLog(tolerances,context)
    a,w = model(actual_config),model(expected_config)
    av,wv = a['workflow'],w['workflow']
    tol = log.tolerances
    minima = set() if reproduction else minimum_waits(request)
    required_ids = explicitly_required_ids(request,wv)
    def check(path,category,expected,actual,kind="identity",unit=None,mode="target"):
        t = {"volume":tol.reagent_volume_ul,"total":tol.total_volume_ul,"concentration":tol.concentration_relative,
             "time":tol.duration_seconds,"temperature":tol.temperature_c,"zero":tol.essential_zero_ul}.get(kind)
        return log.add(path,category,path.replace('/',' '),expected,actual,unit=unit,tolerance=t,
                       relative=kind=="concentration",mode=mode,
                       error_type={"volume":"incorrect_reagent_volume","total":"incorrect_total_volume",
                                   "concentration":"incorrect_concentration","time":"incorrect_duration",
                                   "temperature":"incorrect_temperature","zero":"unexpected_reagent_in_control"}.get(kind,"incorrect_"+kind))
    def label(path,e,v,start):
        if e!=v and not any(r['status'] in ('FAIL','NOT_EVALUATED') for r in log.records[start:]):
            log.variation(path,e,v,"Different label; chemical properties, physical source/destination and quantities match.",variation_type="equivalent_sample_identifier")
    def stock(name,bindings):
        value=bindings.get(name)
        return {k:value[k] for k in ('identity','vial')} if value else name

    if 'replicates' in wv:
        check('deposition/replicates','procedural_accuracy',wv['replicates'],av.get('replicates'),'replicate_count')

    # Instrument protection is separate from the sample-name comparison.
    for field in ('deck','pipette','simulation_only'):
        check('instrument/'+field,'procedural_accuracy',w['instrument'][field],a['instrument'][field],'instrument_assignment')
    check('instrument/tip_policy','procedural_accuracy',(expected_config.get('tips') or {}).get('policy'),
          (actual_config.get('tips') or {}).get('policy'),'tip_policy')
    check('print_calibration','procedural_accuracy',w['print_settings'],a['print_settings'],'print_calibration')
    used=set()
    for reaction in (wv.get('synthesis_batch') or {}).get('reactions',[]):
        used.update(s['material'] for s in (reaction.get('steps') or reaction.get('additions') or []) if s.get('material'))
    for row in wv.get('dilutions',[]):
        if quantity(row['stock_ul'],'uL')>tol.essential_zero_ul and row['stock'] in w['bindings']:used.add(row['stock'])
        if quantity(row['water_ul'],'uL')>tol.essential_zero_ul:used.add('water')
    for key,spec in w['bindings'].items():
        if key not in used:continue
        actual = a['bindings'].get(key)
        if actual is None:
            matches=[v for v in a['bindings'].values() if v['vial']==spec['vial'] and v['identity']==spec['identity']]
            actual=matches[0] if len(matches)==1 else None
        check(f'material/{key}/identity','scientific_accuracy',spec['identity'],(actual or {}).get('identity'),'chemical_identity')
        check(f'material/{key}/source','procedural_accuracy',spec['vial'],(actual or {}).get('vial'),'source_binding')
        if spec['concentration_mM'] is not None:
            check(f'material/{key}/concentration','scientific_accuracy',spec['concentration_mM'],(actual or {}).get('concentration_mM'),'concentration','mM')

    ab,wb = av.get('synthesis_batch') or {},wv.get('synthesis_batch') or {}
    ar={r['vessel']:r for r in ab.get('reactions',[])};wr={r['vessel']:r for r in wb.get('reactions',[])}
    check('reaction/count','scientific_accuracy',len(wb.get('reactions',[])),len(ab.get('reactions',[])),'reaction_count')
    check('reaction/destinations','procedural_accuracy',sorted(wr),sorted(ar),'destination')
    for field in set(wb)-{'reactions'}:
        if field in ('temperature_c','ambient_min_c','ambient_max_c'):
            check('reaction/'+field,'scientific_accuracy',wb[field],ab.get(field),'temperature','C',
                  'minimum' if field=='ambient_min_c' and not reproduction else 'maximum' if field=='ambient_max_c' and not reproduction else 'target')
        elif field.endswith('_min'):
            check('reaction/'+field,'procedural_accuracy',quantity(wb[field],'min'),quantity(ab[field],'min') if ab.get(field) is not None else None,'time','s')
        else:check('reaction/'+field,'procedural_accuracy',wb[field],ab.get(field),'reaction_condition')
    for vessel,expected in wr.items():
        actual=ar.get(vessel,{})
        prefix='reaction/'+vessel
        if expected.get('sample_id') in required_ids:
            check(prefix+'/identifier','scientific_accuracy',expected['sample_id'],actual.get('sample_id'),'required_identifier')
        expected_steps=expected.get('steps') or [dict(kind='add',**x) for x in expected.get('additions',[])]
        actual_steps=actual.get('steps') or [dict(kind='add',**x) for x in actual.get('additions',[])]
        check(prefix+'/step_count','procedural_accuracy',len(expected_steps),len(actual_steps),'procedure')
        et=sum(quantity(s['volume_ul'],'uL') for s in expected_steps if s['kind']=='add')
        at=sum(quantity(s['volume_ul'],'uL') for s in actual_steps if s['kind']=='add')
        check(prefix+'/total_volume','scientific_accuracy',et,at,'total','uL')
        for i,es in enumerate(expected_steps):
            ac=actual_steps[i] if i<len(actual_steps) else {}
            p=f'{prefix}/step_{i+1}'
            check(p+'/operation','procedural_accuracy',es['kind'],ac.get('kind'),'operation_order')
            if es['kind']=='add':
                check(p+'/reagent','scientific_accuracy',stock(es['material'],w['bindings']),stock(ac.get('material'),a['bindings']),'chemical_identity')
                check(p+'/volume','scientific_accuracy',es['volume_ul'],ac.get('volume_ul'),'volume','uL')
            for field,value in es.items():
                if field in ('kind','material','volume_ul') and es['kind']=='add':continue
                if field=='kind':continue
                check(p+'/'+field,'procedural_accuracy',value,ac.get(field),
                      'time' if field=='seconds' else 'volume' if field=='volume_ul' else 'procedure',
                      's' if field=='seconds' else 'uL' if field=='volume_ul' else None)
        if not expected.get('steps'):
            for field in ('mixing_reps','mixing_volume_ul'):
                if field in expected:check(prefix+'/'+field,'procedural_accuracy',expected[field],actual.get(field),'procedure')

    ad={d['well']:d for d in av.get('dilutions',[])};wd={d['well']:d for d in wv.get('dilutions',[])}
    asources,aconc=concentrations(a);wsources,wconc=concentrations(w)
    for vessel in wr:
        target=wsources.get('heater:'+vessel);actual=asources.get('heater:'+vessel)
        if target is not None:
            check('reaction/'+vessel+'/chemical_components','scientific_accuracy',sorted(target),sorted(actual) if actual is not None else None,'composition')
            for chemical,concentration in target.items():
                check('reaction/'+vessel+'/concentration/'+chemical,'scientific_accuracy',concentration,(actual or {}).get(chemical),'concentration','mM')
    check('preparation/count','scientific_accuracy',len(wv.get('dilutions',[])),len(av.get('dilutions',[])),'preparation_count')
    check('preparation/destinations','procedural_accuracy',sorted(wd),sorted(ad),'destination')
    for well,ed in wd.items():
        actual=ad.get(well,{})
        p='preparation/'+well;start=len(log.records)
        for field in ('preparation_volume_ul','stock_ul','water_ul'):
            expected=ed[field]
            kind='zero' if quantity(expected,'uL')==0 else 'total' if field=='preparation_volume_ul' else 'volume'
            check(p+'/'+field,'scientific_accuracy',expected,actual.get(field),kind,'uL')
        # A zero-dose source token cannot introduce a chemical; a nonzero dose can.
        if quantity(ed['stock_ul'],'uL')>tol.essential_zero_ul:
            check(p+'/source','scientific_accuracy',stock(ed['stock'],w['bindings']),stock(actual.get('stock'),a['bindings']),'source_material')
        elif ed.get('stock')!=actual.get('stock') and actual.get('stock_ul')==0:
            log.variation(p+'/unused_source',ed.get('stock'),actual.get('stock'),'Zero stock dose; source token contributes no reagent.',variation_type='zero_dose_source_label')
        # Concentration is determined by delivered volumes, not merely a declared factor.
        for row,values in ((ed,w),(actual,a)):
            total=row.get('preparation_volume_ul');dose=row.get('stock_ul')
            row['_fraction_for_evaluation']=quantity(dose,'uL')/quantity(total,'uL') if total and dose is not None else None
        check(p+'/stock_fraction','scientific_accuracy',ed['_fraction_for_evaluation'],actual['_fraction_for_evaluation'],
              'zero' if ed['_fraction_for_evaluation']==0 else 'concentration')
        target_conc=wconc.get(well);actual_conc=aconc.get(well)
        if target_conc is not None:
            check(p+'/chemical_components','scientific_accuracy',sorted(target_conc),sorted(actual_conc) if actual_conc is not None else None,'composition')
            for chemical,concentration in target_conc.items():
                check(p+'/final_concentration/'+chemical,'scientific_accuracy',concentration,(actual_conc or {}).get(chemical),'concentration','mM')
        label(p+'/label',ed.get('sample_id'),actual.get('sample_id'),start)

    astages,wstages=stages(av),stages(wv)
    check('deposition/stage_count','procedural_accuracy',len(wstages),len(astages),'stage_order')
    for i,es in enumerate(wstages):
        ac=astages[i] if i<len(astages) else dict(wait_s=None,jobs=[])
        p=f'deposition/stage_{i+1}'
        check(p+'/wait','procedural_accuracy',es['wait_s'],ac['wait_s'],'time','s',
              'minimum' if es['wait_s'] in minima else 'target')
        def key(job):return (job['source_well'],job['position'])
        expected=sorted(es['jobs'],key=key);actual=sorted(ac['jobs'],key=key)
        check(p+'/source_destinations','procedural_accuracy',[key(j) for j in expected],[key(j) for j in actual],'mapping')
        for index,ej in enumerate(expected):
            aj=actual[index] if index<len(actual) else {}
            jp=p+'/'+ej['source_well']+'_'+ej['position'];start=len(log.records)
            check(jp+'/volume','procedural_accuracy',ej['droplet_volume_ul'],aj.get('droplet_volume_ul'),'volume','uL')
            check(jp+'/layers','procedural_accuracy',ej['layers'],aj.get('layers'),'layer_count')
            if ej['layers']>1:
                check(jp+'/interlayer_wait','procedural_accuracy',ej['drying_interval_s'],aj.get('drying_interval_s'),'time','s',
                      'minimum' if ej['drying_interval_s'] in minima else 'target')
            label(jp+'/label',ej.get('sample_id'),aj.get('sample_id'),start)
    if 'final_drying_s' in wv:
        check('deposition/final_drying','procedural_accuracy',wv['final_drying_s'],av.get('final_drying_s'),'time','s',
              'minimum' if wv['final_drying_s'] in minima else 'target')
    # Compiler errors are evidence, not a source of target values. This category
    # remains separate from scientifically correct but unexecuted proposed plans.
    check('resource_and_pipetting_feasibility','procedural_accuracy',True,a['compiled'].ok,'feasibility')
    if not a['compiled'].ok:
        log.records[-1]['explanation']='; '.join(a['compiled'].errors)
    summary=log.summary()
    return dict(version=log.records[0]['evaluator_version'],checks=log.records,summary=summary,
                passed=summary['overall']['status'] in ('PASS','PASS_WITH_WARNINGS'),
                limitations=['Concentrations without configured stock concentration are compared through source identity and dilution fraction; no measured chemistry is inferred.'])
