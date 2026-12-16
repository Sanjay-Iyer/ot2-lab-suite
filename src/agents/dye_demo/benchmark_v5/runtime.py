"""Fresh V5 conversations using the existing broker, tool wrapper and raw diagnostics."""
from __future__ import annotations
import json
from pathlib import Path
import time
import uuid

from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from .tools import Tools
from .science import ScientificPlan, FinalAnswer
from . import knowledge
from .standardized import write, json_text, fingerprint
from ..component_ablation.standardized_support import Events, RequestPacer, provider_retry_delay, retryable_provider_error
from ..component_ablation.performance_usage import normalized_usage, aggregate_usage
from ..component_ablation.llm_debug import classify
from src.core.config import Config
from src.agents.dye_demo.llm import message_text


def system_prompt(tools):
    hardware = {k: tools.initial[k] for k in ['deck', 'pipette', 'materials', 'safety', 'liquid_handling', 'tips', 'flow_rates', 'mixing', 'print']}
    text = ('You are an experimental agent in a simulation-only V5 benchmark. Only supplied Tools can '
            'inspect laboratory state, retrieve procedures/records, prepare resources, generate protocols and simulate. '
            'Use their evidence honestly. Do not claim physical execution or measured chemistry. '
            'The configured inventory below is a nominal starting specification; current stock/occupancy may differ. '
            'Inspect current laboratory state when available. Do not infer a previous experiment from startup defaults. '
            'A plan has a batches list, each containing synthesis_batch, dilutions, print_jobs, final_drying_s and tip_policy. '
            'Submit a complete plan using set_experiment_plan. For each pending batch: validate, generate, simulate. '
            'If more batches remain, explicitly prepare fresh virtual consumables and generate the next batch before '
            'simulating it. Configuration restoration never resets resources. Save only completed simulations. '
            'A failed Tool may be corrected within the turn budget. Without an execution capability, present a plan '
            'and describe the limitation without claiming completion. Use retrieved procedures as needed; scientific '
            'success does not require any particular Skill call.\nNOMINAL INSTRUMENT\n'+json_text(hardware))
    if tools.components['schema']:
        text += '\nPLAN SCHEMA\n'+json_text(ScientificPlan.model_json_schema())
        text += '\nFINAL RESPONSE SCHEMA\n'+json_text(FinalAnswer.model_json_schema())
    else:
        text += ('\nSupply an explicit complete plan as JSON, YAML, or a single-batch scientific table with literal '
                 'field names. No missing scientific values are filled from a reference. Give a truthful final response.')
    if tools.spec['condition'] == 'static_sop':
        text += '\nSTATIC PROCEDURAL INFORMATION (same bodies as the dynamic library)\n'+knowledge.static_sop()
    if tools.spec.get('static_record'):
        text += '\nSTATIC COMPLETED EXPERIMENTAL RECORD\n'+json_text(tools.spec['static_record'])
    return text


def run_session(spec, client=None):
    folder = Path(spec['folder'])
    folder.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    events = Events(folder, spec['session_id'])
    tools = Tools(spec, folder, events)
    debug = tools.debug
    prompt = system_prompt(tools)
    write(folder/'initial_configuration.json', tools.initial)
    write(folder/'prompts.json', dict(system=prompt, user=spec['prompt']))
    events.emit('session_started', phase=spec['phase'], condition=spec['condition'], physical_status='NOT RUN')
    errors, usage, final, parsed = [], [], '', None
    failure_origin = None
    requests = retries = 0
    llm_seconds = 0.0
    llm = client
    try:
        if llm is None:
            if spec['execution_mode'] == 'persistent':
                from ..component_ablation.batch_transport import RemoteClient
                llm = RemoteClient(spec)
            else:
                llm = Config.get_llm(temperature=spec['temperature'], max_retries=0, timeout=spec['llm_timeout'])
        bound = tools.bound()
        by_name = {t.name: t for t in bound}
        model = llm.bind_tools(bound) if bound else llm
        definitions = [dict(name=t.name, description=t.description, parameters=t.args_schema.model_json_schema()) for t in bound]
        generation = {k: getattr(llm, k, None) for k in ['temperature', 'top_p', 'top_k', 'max_output_tokens', 'max_retries',
                      'timeout', 'thinking_config', 'thinking_budget', 'reasoning_effort', 'cache']}
        events.emit('tools_bound', names=list(by_name), argument_schemas=definitions)
        debug.event('response_processing', stage='tool_registration', names=list(by_name), tools=definitions)
        debug._write('session_initialization', dict(model=Config.get_gemini_model(), provider=Config.get_llm_provider(),
            region=Config.get_google_cloud_location(), execution_mode=spec['execution_mode'], generation=generation,
            fresh_agent=True, conversation_reset=True, client_id=getattr(llm, 'client_id', None),
            system_prompt_sha256=fingerprint(prompt), user_prompt_sha256=fingerprint(spec['prompt']),
            static_sop_sha256=fingerprint(knowledge.static_sop()) if spec['condition']=='static_sop' else None))
        messages = [SystemMessage(prompt), HumanMessage(spec['prompt'])]
        pacer = RequestPacer(spec.get('request_interval', 0))
        for turn in range(1, spec['max_turns']+1):
            reply = None
            for attempt in range(1, spec['max_retries']+2):
                pacer.before_request(events)
                requests += 1
                debug.spec['debug_provider'] = Config.get_llm_provider()
                debug.begin(messages, definitions, Config.get_gemini_model(), generation, turn, attempt)
                remote = hasattr(llm, 'debug_context')
                if remote:
                    llm.debug_context = dict(directory=str(debug.folder.resolve()), session=debug.context, request=debug.request)
                invocation = time.perf_counter()
                try:
                    reply = model.invoke(messages) if remote else debug.invoke(model, messages)
                    if remote:
                        debug.accept_trace(llm.debug_trace)
                        debug.observe('ipc_converted_ai_message', reply)
                    content = message_text(reply)
                    calls = list(getattr(reply, 'tool_calls', None) or [])
                    debug.processed(reply, content, calls)
                    usage.append(normalized_usage(reply))
                    observed = classify(debug.raw, reply, application_text=content, calls=calls)
                    events.emit('model_response', turn=turn, attempt=attempt, content=content, tool_calls=calls,
                                classification=observed, usage=usage[-1])
                    if observed['application_empty']:
                        kind = observed['classification']
                        if kind in ('safety_blocked_response', 'output_token_limit', 'invalid_function_call') or attempt > spec['max_retries']:
                            failure_origin = 'provider'
                            raise RuntimeError('No usable provider response: '+kind)
                        retries += 1
                        debug.event('retry_events', event='empty_retry_scheduled', next_attempt=attempt+1, history_unchanged=True)
                        continue
                    break
                except Exception as exc:
                    if remote:
                        debug.accept_trace(getattr(llm, 'debug_trace', None))
                    debug.exception('model_request_error', exc)
                    if failure_origin == 'provider' or not retryable_provider_error(str(exc)) or attempt > spec['max_retries']:
                        failure_origin = failure_origin or 'transport'
                        raise
                    retries += 1
                    delay = provider_retry_delay(str(exc), attempt) or 0
                    debug.event('retry_events', event='transport_retry_scheduled', reason=str(exc), delay_s=delay)
                    time.sleep(min(delay, 60))
                finally:
                    llm_seconds += time.perf_counter()-invocation
            if reply is None:
                raise RuntimeError('No model response obtained within the retry budget.')
            messages.append(reply)
            calls = list(getattr(reply, 'tool_calls', None) or [])
            if calls:
                for call in calls:
                    tools.trace_context = dict(model_turn=turn, model_invocation=requests)
                    output = tools.dispatch(by_name, call['name'], call.get('args', {}))
                    messages.append(ToolMessage(str(output), tool_call_id=call.get('id') or call['name']))
                continue
            final = message_text(reply)
            if spec['components']['schema']:
                try:
                    parsed = FinalAnswer.model_validate_json(final.strip().removeprefix('```json').removesuffix('```').strip()).model_dump()
                except ValueError as exc:
                    debug.exception('final_response_parsing_error', exc)
                    messages.append(HumanMessage('Return a final JSON object satisfying the supplied final schema. '+str(exc)))
                    final = ''
                    continue
            break
        if not final:
            raise RuntimeError('No final answer within the configured turn budget.')
    except Exception as exc:
        errors.append(str(exc))
        failure_origin = failure_origin or ('initialization' if llm is None else 'agent')
        debug.exception('session_error', exc)
    finally:
        if client is None and llm is not None and hasattr(llm, 'close'):
            llm.close()
    if tools.simulator_infrastructure_error:
        failure_origin = 'simulator'
        errors.append(tools.simulator_infrastructure_error)
    result = dict(session_id=spec['session_id'], experiment_id=spec['experiment_id'], phase=spec['phase'],
        condition=spec['condition'], trial=spec['trial'], model=Config.get_gemini_model(), components=spec['components'],
        final_response=final, parsed_final=parsed, proposed_plan=(parsed or {}).get('proposed_plan'),
        errors=errors, failure_origin=failure_origin, tool_calls=tools.calls, configuration=tools.current,
        initial_configuration=tools.initial, builds=tools.completed, planned_batches=len(tools.document.get('batches', [])),
        recalled=tools.recalled, restored=tools.restored, source_record=tools.source_record, memory_saved=tools.saved,
        fault_reports=tools.fault_reports, infeasibility=tools.infeasibility, resource_state=tools.resources.read(),
        physical_status='NOT RUN', metrics={**aggregate_usage(usage), 'provider_api_requests': requests, 'api_retries': retries,
            'llm_seconds': llm_seconds, 'total_runtime_seconds': time.perf_counter()-started,
            'recovery_seconds': time.time()-min(r['timestamp'] for r in tools.fault_reports) if tools.fault_reports else None,
            'simulator_seconds': sum(b.get('simulator_seconds', 0) for b in tools.completed)})
    events.emit('session_completed', errors=errors, physical_status='NOT RUN')
    debug.finish(result)
    write(folder/'results.json', result)
    return result
