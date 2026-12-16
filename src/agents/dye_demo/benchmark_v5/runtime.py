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
from .standardized import write, json_text, fingerprint, model_client
from ..component_ablation.standardized_support import Events, RequestPacer, provider_retry_delay, retryable_provider_error
from ..component_ablation.performance_usage import normalized_usage, aggregate_usage
from ..component_ablation.llm_debug import classify
from src.core.config import Config
from src.agents.dye_demo.llm import message_text


class BudgetExhausted(RuntimeError):
    pass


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
    text += '\nCOMPUTATIONAL LIMITS\n'+json_text({k:tools.spec.get(k) for k in
        ('max_turns', 'max_tool_calls', 'max_output_tokens', 'session_timeout')})
    return text


def run_session(spec, client=None):
    folder = Path(spec['folder'])
    folder.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    events = Events(folder, spec['session_id'])
    if spec.get('i6_variant'):
        from ..experiment_i.variants.tools import VariantTools
        tools = VariantTools(spec, folder, events)
        prompt = tools.system_prompt()
    elif spec.get('multistage'):
        from ..experiment_i.stage_tools import StageTools
        tools = StageTools(spec, folder, events)
        prompt = tools.system_prompt()
    else:
        tools = Tools(spec, folder, events)
        prompt = system_prompt(tools)
    debug = tools.debug
    write(folder/'initial_configuration.json', tools.initial)
    write(folder/'prompts.json', dict(system=prompt, user=spec['prompt']))
    events.emit('session_started', phase=spec['phase'], condition=spec['condition'], physical_status='NOT RUN')
    errors, usage, final, parsed = [], [], '', None
    failure_origin = None
    requests = retries = 0
    turn = 0
    format_errors = []
    format_compliant = None
    budget_reason = None
    post_execution_errors = []
    def check_budget():
        if time.perf_counter()-started >= spec.get('session_timeout', 1800):
            raise BudgetExhausted('session_time_limit')
    llm_seconds = 0.0
    llm = client
    try:
        if llm is None:
            if spec['execution_mode'] == 'persistent':
                from ..component_ablation.batch_transport import RemoteClient
                llm = RemoteClient(spec)
            else:
                llm = model_client(spec['llm_timeout'], spec.get('max_output_tokens', 32768))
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
            check_budget()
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
                    check_budget()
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
                    finishes = observed.get('evidence', {}).get('finish_reasons', [])+[str(
                        (getattr(reply, 'response_metadata', {}) or {}).get('finish_reason', ''))]
                    if observed['classification']=='output_token_limit' or any('MAX_TOKENS' in str(f) for f in finishes):
                        raise BudgetExhausted('output_token_limit')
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
                    if isinstance(exc, BudgetExhausted):
                        raise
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
                    check_budget()
                    if len(tools.calls) >= spec.get('max_tool_calls', 256):
                        raise BudgetExhausted('tool_call_limit')
                    tools.trace_context = dict(model_turn=turn, model_invocation=requests)
                    output = tools.dispatch(by_name, call['name'], call.get('args', {}))
                    messages.append(ToolMessage(str(output), tool_call_id=call.get('id') or call['name']))
                continue
            final = message_text(reply)
            if spec['components']['schema']:
                try:
                    parsed = FinalAnswer.model_validate_json(final.strip().removeprefix('```json').removesuffix('```').strip()).model_dump()
                    format_compliant = True
                except ValueError as exc:
                    format_compliant = False
                    format_errors.append(str(exc))
                    debug.exception('final_response_parsing_error', exc)
                    # Retain the actual response and execution evidence. One
                    # repair attempt is enough; formatting cannot consume the
                    # entire scientific execution budget or invalidate a run.
                    if len(format_errors)>=2:
                        break
                    messages.append(HumanMessage('Return a final JSON object satisfying the supplied final schema. '+str(exc)))
                    continue
            else:
                try:
                    parsed = json.loads(final.strip().removeprefix('```json').removesuffix('```').strip())
                    if not isinstance(parsed, dict):parsed=None
                except ValueError:
                    pass
            break
        else:
            raise BudgetExhausted('turn_limit')
    except Exception as exc:
        errors.append(str(exc))
        if isinstance(exc, BudgetExhausted):
            budget_reason = str(exc)
            failure_origin = 'budget'
        else:
            failure_origin = failure_origin or ('initialization' if llm is None else 'agent')
        if (tools.completed and len(tools.completed)==len(tools.document.get('batches', []))) or tools.infeasibility:
            post_execution_errors.append(str(exc))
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
        response_format_compliant=format_compliant, response_format_errors=format_errors,
        post_execution_errors=post_execution_errors, budget_exhausted=bool(budget_reason), budget_exhaustion_reason=budget_reason,
        computational_limits={k:spec.get(k) for k in ('max_turns','max_tool_calls','max_output_tokens','session_timeout')},
        initial_configuration=tools.initial, builds=tools.completed, planned_batches=len(tools.document.get('batches', [])),
        recalled=tools.recalled, restored=tools.restored, source_record=tools.source_record, memory_saved=tools.saved,
        fault_reports=tools.fault_reports, infeasibility=tools.infeasibility, resource_state=tools.resources.read(),
        physical_status='NOT RUN', metrics={**aggregate_usage(usage), 'provider_api_requests': requests, 'api_retries': retries, 'model_turns':turn,
            'llm_seconds': llm_seconds, 'total_runtime_seconds': time.perf_counter()-started,
            'recovery_seconds': time.time()-min(r['timestamp'] for r in tools.fault_reports) if tools.fault_reports else None,
            'simulator_seconds': sum(b.get('simulator_seconds', 0) for b in tools.completed)})
    events.emit('session_completed', errors=errors, physical_status='NOT RUN')
    debug.finish(result)
    write(folder/'results.json', result)
    return result
