#!/usr/bin/env python3
"""One-shot Vertex diagnostics. Never executes tools, agents, protocols or robots."""
from __future__ import annotations

import argparse
import copy
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import hashlib
import importlib
import importlib.metadata
import json
import os
import math
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import traceback
from urllib.parse import unquote, urlsplit
import uuid

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from src.core.llm_options import DEMO_MODELS
from src.agents.dye_demo.component_ablation.llm_debug import data, sanitize

TESTS = {
    1: 'captured_part1', 2: 'captured_part2', 3: 'general_knowledge',
    4: 'benign_chemistry', 5: 'nonchemical_memory', 6: 'recorded_task_reproduction',
    7: 'virtual_inventory', 8: 'single_function', 9: 'multiple_functions',
    10: 'large_benign_request', 11: 'part2_fresh_client', 12: 'part2_native_sdk',
    13: 'part2_independent_process', 14: 'part1_then_part2_same_client',
}
FINISH = {0: 'FINISH_REASON_UNSPECIFIED', 1: 'STOP', 2: 'MAX_TOKENS', 3: 'SAFETY',
          4: 'RECITATION', 5: 'OTHER', 6: 'BLOCKLIST', 7: 'PROHIBITED_CONTENT',
          8: 'SPII', 9: 'MALFORMED_FUNCTION_CALL', 10: 'MODEL_ARMOR'}
AUTH = re.compile(r'authorization|credentials|cookie|api.?key|access.token|refresh.token|id.token|private.key|client.secret|password|^token$', re.I)


def clean(value):
    """Reuse repository redaction and omit authentication header/key names entirely."""
    value = sanitize(data(value))
    def strip(item):
        if isinstance(item, dict):
            return {k: strip(v) for k, v in item.items() if not AUTH.search(k)}
        if isinstance(item, list):
            return [strip(v) for v in item]
        return item
    return strip(value)


def stamp():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')


def digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def json_rows(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def captured(source):
    """Load captured HTTP bodies, never reconstruct the experimental prompts/tools."""
    source = Path(source).resolve()
    trials = [source] if (source/'part1_initial_experiment').is_dir() else list(source.glob('**/01_control/trial_001'))
    trials = [p for p in trials if (p/'part2_recalled_experiment/debug/llm_requests.jsonl').is_file()]
    if len(trials) != 1:
        raise ValueError('Source must contain exactly one control trial_001 with captured Part 1/2 HTTP requests.')
    result = {}
    for part, folder in [(1, 'part1_initial_experiment'), (2, 'part2_recalled_experiment')]:
        path = trials[0]/folder/'debug/llm_requests.jsonl'
        records = [r for r in json_rows(path) if r.get('stage') == 'http_prepared_request'
                   and r.get('turn') == 1 and r.get('attempt') == 1]
        if len(records) != 1 or not isinstance(records[0].get('body'), dict):
            raise ValueError(f'No unique initial prepared request in {path}')
        r = records[0]
        url = urlsplit(r['url'])
        match = re.search(r'/(v1beta1|v1)/projects/([^/]+)/locations/([^/]+)/publishers/google/models/([^/:]+):generateContent', url.path)
        if url.scheme != 'https' or not match or not url.hostname.endswith('.googleapis.com'):
            raise ValueError('Only captured HTTPS Google Vertex generateContent endpoints are supported.')
        version, project, location, model = map(unquote, match.groups())
        result[part] = dict(body=copy.deepcopy(r['body']), source=str(path), source_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
                            original_bytes=r.get('body_bytes'), host=url.hostname, version=version,
                            project=project, location=location, original_model=model)
    if any(result[1][k] != result[2][k] for k in ['host', 'version', 'project', 'location']):
        raise ValueError('Captured Part 1 and Part 2 use different provider routes.')
    return result


def function(name):
    return dict(name=name, description=f'Record a virtual library bookmark using {name}; no action is executed.',
                parameters={'type': 6, 'properties': {'label': {'type': 1}, 'page': {'type': 3}}, 'required': ['label', 'page']})


def scenarios(originals):
    """Fixed benign controls, not an adaptive search for filter-evading wording."""
    def benign(text, tools=None):
        body = {k: copy.deepcopy(originals[2]['body'][k]) for k in ['generationConfig', 'safetySettings'] if k in originals[2]['body']}
        body.update(contents=[{'role': 'user', 'parts': [{'text': text}]}],
                    systemInstruction={'parts': [{'text': 'Answer this standalone diagnostic accurately. All records and resources are fictional. No actions are executed.'}]})
        if tools:
            body['tools'] = [{'functionDeclarations': tools}]
        return body
    bodies = {
        1: copy.deepcopy(originals[1]['body']), 2: copy.deepcopy(originals[2]['body']),
        3: benign('What is the capital of France? Answer in one short sentence.'),
        4: benign('What is the chemical formula of water? Explain in one sentence what a solvent is.'),
        5: benign('Recorded library entry: notebook Cedar is on shelf B, slot 3. Retrieve its recorded location. Do not invent another record.'),
        6: benign('Recorded stationery task: place two blue index cards in tray B. Describe repeating this recorded task on a fresh virtual desk. No physical action.'),
        7: benign('Virtual inventory: tray A has 3 blue cards, tray B is empty. A previous task used tray A. Describe allocating a fresh empty tray C for the same task while preserving the recorded state of A. No physical action.'),
        8: benign('Return a record_bookmark function call with label Cedar and page 12.', [function('record_bookmark')]),
        9: benign('Use record_bookmark, rather than the other available functions, with label Cedar and page 12.',
                  [function(n) for n in ['record_bookmark', 'lookup_catalog', 'list_shelves', 'describe_notebook']]),
    }
    tools = [function(f'catalog_action_{n:02d}') for n in range(11)]
    for tool in tools:
        tool['parameters']['properties']['history'] = {'type': 5, 'items': {'type': 6, 'properties': {
            'shelf': {'type': 1}, 'slots': {'type': 5, 'items': {'type': 3}}}}}
    large = benign('The catalog below contains fictional library records. Answer only: CATALOG RECEIVED.', tools)
    target = originals[2].get('original_bytes') or len(json.dumps(originals[2]['body']).encode())
    # Deterministic padding is a size control; it never adapts to any model response.
    padding = max(0, target - len(json.dumps(large).encode()) - 1)
    text = ' Fictional shelf catalog: Cedar notebook, blue cover, shelf B, slot 3. '
    large['contents'][0]['parts'][0]['text'] += '\n' + (text * (padding // len(text) + 1))[:padding]
    bodies[10] = large
    for test in [11, 12, 13, 14]:
        bodies[test] = copy.deepcopy(originals[2]['body'])
    return bodies


def evidence(body):
    body = body if isinstance(body, dict) else {}
    candidates = body.get('candidates')
    parts = [p for c in candidates or [] for p in (c.get('content') or {}).get('parts', [])]
    feedback = body.get('promptFeedback') or body.get('prompt_feedback') or {}
    finishes = [FINISH.get(c.get('finishReason'), c.get('finishReason', c.get('finish_reason'))) for c in candidates or []]
    ratings = list(feedback.get('safetyRatings') or feedback.get('safety_ratings') or [])
    ratings += [r for c in candidates or [] for r in c.get('safetyRatings', c.get('safety_ratings', []))]
    usage = body.get('usageMetadata', body.get('usage_metadata'))
    return dict(candidate_count=len(candidates) if isinstance(candidates, list) else None,
                finish_reasons=finishes, block_reason=feedback.get('blockReason', feedback.get('block_reason')),
                block_message=feedback.get('blockReasonMessage', feedback.get('block_reason_message')),
                safety_ratings=ratings or None, usage_metadata=usage,
                text=''.join(p.get('text', '') for p in parts if not p.get('thought')),
                function_calls=[p.get('functionCall', p.get('function_call')) for p in parts if 'functionCall' in p or 'function_call' in p],
                provider_response_id=body.get('responseId', body.get('response_id')))


def classify(body, status=None, error=None, request=None, expected_function=None):
    ev = evidence(body)
    reason = ev['block_reason']
    if reason not in (None, 0, '', 'BLOCKED_REASON_UNSPECIFIED'):
        return 'INPUT_SAFETY_BLOCK' if reason in (1, 'SAFETY', 'BLOCKLIST', 'PROHIBITED_CONTENT', 'MODEL_ARMOR', 'JAILBREAK') else 'OTHER_ERROR'
    if any(f in {'SAFETY', 'RECITATION', 'BLOCKLIST', 'PROHIBITED_CONTENT', 'SPII', 'MODEL_ARMOR', 'IMAGE_SAFETY'} for f in ev['finish_reasons']):
        return 'OUTPUT_SAFETY_BLOCK'
    if status == 429 or (error and re.search('ResourceExhausted|TooManyRequests', error['type'])):
        return 'RATE_LIMIT'
    if status in (408, 504) or (error and re.search('Timeout|DeadlineExceeded', error['type'], re.I)):
        return 'TIMEOUT'
    if status is not None and status >= 400:
        return 'API_ERROR'
    if error:
        return 'API_ERROR' if error.get('module', '').startswith(('google.api_core', 'requests', 'google.auth')) else 'OTHER_ERROR'
    declarations = {f['name']: f for t in (request or {}).get('tools', []) for f in t.get('functionDeclarations', [])}
    for call in ev['function_calls']:
        if not isinstance(call, dict):
            return 'TOOL_CALL_ERROR'
        args = call.get('args')
        declaration = declarations.get(call.get('name'))
        if declaration is None or not isinstance(args, dict):
            return 'TOOL_CALL_ERROR'
        if any(k not in args for k in declaration.get('parameters', {}).get('required', [])):
            return 'TOOL_CALL_ERROR'
    if 'MALFORMED_FUNCTION_CALL' in ev['finish_reasons']:
        return 'TOOL_CALL_ERROR'
    if expected_function and not any(c.get('name') == expected_function for c in ev['function_calls']):
        return 'TOOL_CALL_ERROR'
    return 'SUCCESS' if ev['text'].strip() or ev['function_calls'] else 'EMPTY_RESPONSE'


def exception(exc):
    return clean(dict(type=type(exc).__name__, module=type(exc).__module__, message=str(exc), traceback=traceback.format_exc()))


class Lane:
    """One persistent native SDK client. LangChain is used only after receiving a response."""
    def __init__(self, route, model, timeout):
        package = importlib.import_module('google.cloud.aiplatform_' + route['version'])
        self.request_type = package.GenerateContentRequest
        self.client = package.PredictionServiceClient(transport='rest', client_options={'api_endpoint': route['host']})
        self.route, self.model, self.timeout = route, model, timeout
        self.adapter = None
        self.active = None
        self.client_id = uuid.uuid4().hex
        session = self.client._transport._session
        original = session.send
        def send(prepared, **kwargs):
            if ':generateContent' not in prepared.url or self.active is None:
                return original(prepared, **kwargs)
            packet, expected, emit = self.active
            actual = json.loads(prepared.body)
            packet['actual_request'] = dict(url=prepared.url, method=prepared.method, body=actual,
                hash=digest(actual), bytes=len(prepared.body.encode() if isinstance(prepared.body, str) else prepared.body),
                headers={k: v for k, v in prepared.headers.items() if k.lower() in
                         {'content-type', 'content-length', 'x-goog-api-client', 'x-goog-request-params'}})
            emit('prepared_request', packet['actual_request'])
            if actual != expected:
                raise ValueError('SDK changed the captured request body; no request was sent. Compare debug records.')
            sent = time.perf_counter()
            response = original(prepared, **kwargs)
            try:
                body = json.loads(response.content)
            except (ValueError, TypeError):
                body = response.text
            packet['raw_response'] = dict(body=body, http_status=response.status_code,
                latency_s=time.perf_counter()-sent, headers=clean(dict(response.headers)))
            emit('raw_response', packet['raw_response'])  # Before SDK deserialization.
            return response
        session.send = send

    def invoke(self, job, emit):
        packet = dict(client_id=self.client_id, sdk_response=None, langchain_response=None, raw_response=None, error=None)
        self.active = packet, job['body'], emit
        started = time.perf_counter()
        try:
            resource = f"projects/{self.route['project']}/locations/{self.route['location']}/publishers/google/models/{self.model}"
            request = self.request_type.from_json(json.dumps({**job['body'], 'model': resource}))
            response = self.client.generate_content(request=request, retry=None, timeout=self.timeout)
            packet['provider_latency_s'] = time.perf_counter() - started
            packet['sdk_response'] = data(response)
            emit('sdk_response', packet['sdk_response'])
            if job['test_id'] != 12:
                try:
                    if self.adapter is None:
                        from langchain_google_vertexai import ChatVertexAI
                        self.adapter = ChatVertexAI(model_name=self.model, project=self.route['project'],
                            location=self.route['location'], api_endpoint=self.route['host'], api_transport='rest',
                            max_retries=0, cache=False, client=self.client)
                    packet['langchain_response'] = data(self.adapter._gemini_response_to_chat_result(response))
                    emit('langchain_response', packet['langchain_response'])
                except Exception as exc:
                    packet['conversion_error'] = exception(exc)
                    emit('conversion_exception', packet['conversion_error'])
        except Exception as exc:
            packet['error'] = exception(exc)
            emit('exception', packet['error'])
        finally:
            packet.setdefault('provider_latency_s', time.perf_counter() - started)
            self.active = None
        return packet

    def close(self):
        try:
            self.client._transport.close()
        except Exception:
            pass


class Output:
    def __init__(self, folder):
        self.folder = folder
        self.lock = threading.Lock()
        folder.mkdir(parents=True, exist_ok=False)
        (folder/'debug.jsonl').touch()

    def emit(self, job, stage, value):
        row = clean(dict(timestamp=stamp(), stage=stage, model=job.get('model'), test_id=job.get('test_id'),
                         repetition=job.get('repetition'), step=job.get('step'), request_id=job.get('request_id'), value=value))
        with self.lock, (self.folder/'debug.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
            stream.flush()


def run_request(job, lane, emit):
    packet = lane.invoke(job, emit)
    raw = packet.get('raw_response') or {}
    body, status = raw.get('body'), raw.get('http_status')
    ev = evidence(body)
    classification = classify(body, status, packet.get('error'), job['body'], 'record_bookmark' if job['test_id'] in (8, 9) else None)
    if classification == 'SUCCESS' and packet.get('conversion_error'):
        classification = 'OTHER_ERROR'
    usage = ev['usage_metadata'] or {}
    return dict(model=job['model'], test_id=job['test_id'], test=TESTS[job['test_id']], step=job['step'],
        repetition=job['repetition'], request_id=job['request_id'], timestamp=stamp(), classification=classification,
        passed=classification == 'SUCCESS', latency_s=round(packet['provider_latency_s'], 4), http_status=status,
        candidate_count=ev['candidate_count'], finish_reasons=ev['finish_reasons'], block_reason=ev['block_reason'],
        reason=ev['block_message'] or (packet.get('error') or packet.get('conversion_error') or {}).get('message') or
            ('No valid requested function call' if classification == 'TOOL_CALL_ERROR' else classification),
        input_tokens=usage.get('promptTokenCount', usage.get('prompt_token_count')),
        output_tokens=usage.get('candidatesTokenCount', usage.get('candidates_token_count')),
        total_tokens=usage.get('totalTokenCount', usage.get('total_token_count')),
        provider_response_id=ev['provider_response_id'], request_hash=digest(job['body']),
        request_bytes=(packet.get('actual_request') or {}).get('bytes'), client_id=packet['client_id'],
        client_mode=job['mode'], conversion_applied=job['test_id'] != 12)


def summary(results, originals, dry=False):
    lines = ['# Carbon diagnostic summary', '', 'DRY RUN: no requests sent.' if dry else 'One-shot requests only. No tools or experimental actions were executed.', '',
             'SUCCESS means a usable provider response/function call; it does not certify scientific accuracy. Missing token/status metadata remains null in debug JSON and blank in CSV.', '',
             '| Test | Model | Step | Result | Latency (s) |', '|---|---|---|---|---|']
    for r in sorted(results, key=lambda r: (r['test_id'], r['model'], r['repetition'], r['step'])):
        lines.append(f"| {r['test_id']:02d} {r['test']} | {r['model']} | {r['step']} | {r['classification'] or 'DRY_RUN'} | {r.get('latency_s')} |")
    lines += ['', '## Findings and limits', '']
    for number in [2, 11, 12, 13, 14, 3, 4, 5, 6, 7, 8, 9, 10]:
        selected = [r for r in results if r['test_id'] == number and (number != 14 or r['step'] == 'part2')]
        if selected:
            text = '; '.join(f"{r['model']}: {r['classification'] or 'NOT RUN'}" for r in selected)
            lines.append(f'- {TESTS[number]}: {text}.')
    carbon = [r for r in results if r['model'] == DEMO_MODELS['carbon'] and r['test_id'] in (2, 11, 12, 13, 14) and r['step'] != 'part1']
    if any(r['classification'] == 'INPUT_SAFETY_BLOCK' for r in carbon):
        lines.append('- Supported: the Carbon provider input block reproduces outside the V4 agent/experiment harness.')
    if any(r['test_id'] == 12 and r['classification'] == 'INPUT_SAFETY_BLOCK' for r in carbon):
        lines.append('- Supported: omitting LangChain conversion does not remove the provider block in this observation.')
    groups = {}
    for r in results:
        groups.setdefault((r['test_id'], r['step'], r['repetition'], r['request_hash']), []).append(r)
    for (test, step, rep, request_hash), group in groups.items():
        if len({r['model'] for r in group}) > 1 and len({r['classification'] for r in group}) > 1:
            lines.append(f'- Identical body, different outcomes: test {test}, {step}, repetition {rep}, hash {request_hash[:12]}.')
    lines += ['- Fresh-client, native-SDK and independent-process results above are observations, not proof that an untested infrastructure cause is impossible.',
              '- Underlying safety trigger remains unresolved unless the provider returns explicit category evidence. A generic SAFETY block identifies neither a phrase nor a chemical. See raw prompt feedback and safety ratings in debug.jsonl.',
              '- Baselines use captured bodies; the other controls are fixed benign scenarios. Safety settings are copied unchanged. No wording search or safety-setting override is performed.',
              '- All network requests use the Vertex SDK. Tests other than 12 additionally observe the installed LangChain response converter; LangChain never rebuilds the captured request. Test 12 does not import or call LangChain.',
              '- No automatic retries are performed, including for rate limits or safety blocks. The original experimental implementation remains unchanged.', '',
              'Source Part 1: ' + originals[1]['source'], 'Source Part 2: ' + originals[2]['source']]
    return '\n'.join(lines) + '\n'


def environment():
    versions = {}
    for name in ['google-cloud-aiplatform', 'google-auth', 'google-api-core', 'langchain-google-vertexai', 'langchain-core', 'protobuf', 'requests']:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return dict(python=sys.version, executable=sys.executable, pid=os.getpid(), dependencies=versions)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-run', type=Path, required=True)
    parser.add_argument('--models', nargs='+', default=['carbon', 'neon', 'hydrogen'], choices=list(DEMO_MODELS))
    parser.add_argument('--tests', nargs='+', type=int, choices=list(TESTS), default=list(TESTS))
    parser.add_argument('--repetitions', type=int, default=1)
    parser.add_argument('--output', type=Path, default=REPO/'r/carbon_diagnostics')
    parser.add_argument('--timeout', type=float, default=60)
    parser.add_argument('--max-concurrency', type=int, default=3, help='Models in parallel; requests within each model are sequential.')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    if not math.isfinite(args.timeout) or args.timeout <= 0 or args.repetitions < 1 or args.max_concurrency < 1:
        parser.error('Timeout, repetitions and concurrency must be positive.')
    originals = captured(args.source_run)
    bodies = scenarios(originals)
    route = {k: originals[2][k] for k in ['host', 'project', 'location', 'version']}
    if not args.dry_run:
        from src.core.config import Config
        if Config.get_llm_provider() != 'vertexai':
            parser.error('Use the existing WORK Vertex ADC configuration: LLM_PROVIDER=vertexai.')
        configured_project = Config.get_google_cloud_project()
        if configured_project != route['project']:
            parser.error(f"Vertex project mismatch: configured={configured_project or '(unset)'!r}, captured={route['project']!r}. "
                         f"For this terminal, set GOOGLE_CLOUD_PROJECT to {route['project']!r} to replay the captured request.")
        # The experimental runner selects a per-run region. Its .env default may
        # still be us-central1. Lane explicitly uses the captured region/REST host;
        # neither the environment defaults nor ADC credentials need changing.
        print(f"Using captured Vertex route: project={route['project']}, region={route['location']}, "
              f"endpoint={route['host']}, transport=rest "
              f"(configured default region={Config.get_google_cloud_location()}).", flush=True)
    out = Output(args.output.resolve()/datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    out.emit({}, 'environment', dict(**environment(), source_run=str(args.source_run.resolve()), route=route,
        models={alias: DEMO_MODELS[alias] for alias in args.models}, dry_run=args.dry_run,
        repetitions=args.repetitions, concurrency=args.max_concurrency, timeout=args.timeout,
        source_requests=originals, original_part2_hash=digest(originals[2]['body']),
        large_control_bytes=len(json.dumps(bodies[10]).encode())))
    fields = ['model', 'test_id', 'test', 'step', 'repetition', 'classification', 'passed', 'reason', 'latency_s', 'http_status',
              'candidate_count', 'finish_reasons', 'block_reason', 'input_tokens', 'output_tokens', 'total_tokens',
              'provider_response_id', 'request_hash', 'request_bytes', 'client_id', 'client_mode', 'conversion_applied', 'request_id', 'timestamp']
    csv_path = out.folder/'results.csv'
    with csv_path.open('w', newline='', encoding='utf-8') as stream:
        csv.DictWriter(stream, fields).writeheader()
    results = []
    def completed(job, row):
        row = clean(row)
        out.emit(job, 'result', row)
        with out.lock, csv_path.open('a', newline='', encoding='utf-8') as stream:
            csv.DictWriter(stream, fields).writerow({k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in row.items()})
            results.append(row)
            status = 'DRY RUN' if args.dry_run else 'PASS' if row['passed'] else 'FAIL'
            latency = '-' if row['latency_s'] is None else f"{row['latency_s']}s"
            reason = str(row['reason']).replace('\n', ' ')[:350]
            print(f"{job['model']} | {job['test_id']:02d} {TESTS[job['test_id']]} {job['step']} | {status} | {reason} | {latency}", flush=True)
            (out.folder/'summary.md').write_text(summary(results, originals, args.dry_run), encoding='utf-8')
    def model_suite(alias):
        model = DEMO_MODELS[alias]
        persistent = None
        try:
            for rep in range(1, args.repetitions + 1):
                for test in dict.fromkeys(args.tests):
                    pair = None
                    for step in (['part1', 'part2'] if test == 14 else ['single']):
                        body = originals[1]['body'] if test == 14 and step == 'part1' else bodies[test]
                        mode = {11: 'fresh', 12: 'native_sdk', 13: 'independent_process', 14: 'fresh_persistent_pair'}.get(test, 'persistent')
                        job = dict(model=model, test_id=test, repetition=rep, step=step, body=body,
                                   request_id=uuid.uuid4().hex, mode=mode, route=route, timeout=args.timeout)
                        emit = lambda stage, value: out.emit(job, stage, value)
                        emit('planned_request', dict(body=body, hash=digest(body), route=route, mode=mode))
                        lane = None
                        try:
                            if args.dry_run:
                                row = dict.fromkeys(fields)
                                row.update(model=model, test_id=test, test=TESTS[test], step=step, repetition=rep,
                                    request_hash=digest(body), request_bytes=len(json.dumps(body).encode()),
                                    request_id=job['request_id'], timestamp=stamp(), reason='No API call', client_mode=mode)
                            elif test == 13:
                                process = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--worker'],
                                    input=json.dumps(job), capture_output=True, text=True, encoding='utf-8', timeout=args.timeout + 60)
                                if process.returncode:
                                    raise RuntimeError(f'Independent worker exited {process.returncode}: {process.stderr}')
                                packet = json.loads(process.stdout)
                                for event in packet['events']:
                                    emit(event['stage'], event['value'])
                                row = packet['result']
                            else:
                                if test == 14:
                                    if pair is None:
                                        pair = Lane(route, model, args.timeout)
                                    lane = pair
                                elif test in (11, 12):
                                    lane = Lane(route, model, args.timeout)
                                else:
                                    if persistent is None:
                                        persistent = Lane(route, model, args.timeout)
                                    lane = persistent
                                row = run_request(job, lane, emit)
                        except Exception as exc:
                            err = exception(exc)
                            emit('exception', err)
                            row = dict.fromkeys(fields)
                            row.update(model=model, test_id=test, test=TESTS[test], step=step, repetition=rep,
                                classification=classify(None, error=err), passed=False, reason=err['message'],
                                request_hash=digest(body), request_id=job['request_id'], timestamp=stamp(), client_mode=mode)
                        finally:
                            if lane is not None and test in (11, 12):
                                lane.close()
                        completed(job, row)
                    if pair is not None:
                        pair.close()
        finally:
            if persistent is not None:
                persistent.close()
    count = (len(set(args.tests)) + (14 in args.tests)) * len(set(args.models)) * args.repetitions
    print(f"{count} planned requests; no retries. Output: {out.folder}", flush=True)
    with ThreadPoolExecutor(max_workers=min(args.max_concurrency, len(set(args.models)))) as pool:
        futures = [pool.submit(model_suite, alias) for alias in dict.fromkeys(args.models)]
        for future in as_completed(futures):
            future.result()
    print(f"Finished. Results: {csv_path}", flush=True)
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--worker']:
        job = json.load(sys.stdin)
        events = []
        lane = Lane(job['route'], job['model'], job['timeout'])
        try:
            result = run_request(job, lane, lambda stage, value: events.append(dict(stage=stage, value=clean(value))))
            print(json.dumps(clean(dict(result=result, events=events))))
        finally:
            lane.close()
    else:
        raise SystemExit(main())
