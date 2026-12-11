"""Bounded, read-only Google connectivity diagnostics. Never invokes an LLM or robot.

The worker is an isolated process: even uninterruptible resolver/ADC threads are
terminated by the caller's deadline. Only sanitized structured probe results leave
that process. Existing proxies, CA verification and ADC configuration are retained.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

# This module also runs as an isolated script, outside package import resolution.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from src.core.llm_options import DEFAULT_LOCATION, vertex_host

DIAGNOSTIC_TIMEOUT = 20.0
PROBE_TIMEOUT = 3.0
IN_PROCESS_TIMEOUT = 5.0


def timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def redact(value: Any) -> Any:
    """Do not serialize credential objects, token values, proxy userinfo or keys."""
    if isinstance(value, dict):
        return {str(k): '[REDACTED]' if re.search(
            r'api.?key|authorization|access.token|refresh.token|id.token|client.secret|private.key|password|passwd|^token$',
            str(k), re.I) else redact(v) for k,v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        for name in ('GOOGLE_API_KEY','OPENAI_API_KEY','ANTHROPIC_API_KEY','GOOGLE_OAUTH_ACCESS_TOKEN','OT2_BATCH_BROKER_AUTH'):
            secret = os.getenv(name, '')
            if len(secret) >= 8: value = value.replace(secret, '[REDACTED]')
        value = re.sub(r'-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----', '[REDACTED PRIVATE KEY]', value)
        value = re.sub(r'(?i)([a-z][a-z0-9+.-]*://)[^/\s]+@', r'\1[REDACTED]@', value)
        value = re.sub(r'AIza[A-Za-z0-9_-]{20,}|\bya29\.[A-Za-z0-9._~-]+', '[REDACTED]', value)
        value = re.sub(r'(?i)Bearer\s+[A-Za-z0-9._~+/-]+=*', 'Bearer [REDACTED]', value)
        value = re.sub(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b', '[REDACTED]', value)
        value = re.sub(r'''(?ix)(["']?(?:access_token|refresh_token|id_token|client_secret|private_key|password|passwd|api[_-]?key|authorization|proxy_authorization|token)["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,}&]+)''', r'\1"[REDACTED]"', value)
        return re.sub(r'(?i)([?&](?:key|api_key|access_token|refresh_token|client_secret)=)[^&\s]+', r'\1[REDACTED]', value)
    if value is None or isinstance(value, (bool, int, float)): return value
    return redact(str(value))


def exception_evidence(exc: BaseException) -> dict[str, Any]:
    """Complete cause/context/reason graph without traceback locals or credentials."""
    remote=getattr(exc,'remote_exception_evidence',None)
    if isinstance(remote,dict) and isinstance(remote.get('chain'),list):
        return redact({**remote,'origin':'persistent_parent_model_client'})
    nodes, queue, indexes = [], [(exc, None, 'root')], {}
    edges = []
    while queue:
        current, parent, relation = queue.pop(0)
        identity = id(current)
        if identity in indexes:
            if parent is not None: edges.append({'from': parent, 'to': indexes[identity], 'relation': relation})
            continue
        index = len(nodes);indexes[identity] = index
        code = getattr(current, 'status_code', None)
        response = getattr(current, 'response', None)
        if not isinstance(code, int): code = getattr(response, 'status_code', None)
        if not isinstance(code, int): code = getattr(current, 'code', None)
        nodes.append({'type': type(current).__name__, 'module': type(current).__module__,
                      'message': redact(str(current)), 'http_status': int(code) if isinstance(code, int) else None})
        if parent is not None: edges.append({'from': parent, 'to': index, 'relation': relation})
        for attribute in ('__cause__','__context__','reason'):
            linked = getattr(current, attribute, None)
            if isinstance(linked, BaseException): queue.append((linked,index,attribute))
        for number,linked in enumerate(getattr(current,'args',())):
            if isinstance(linked,BaseException): queue.append((linked,index,'args['+str(number)+']'))
    return {'chain': nodes, 'links': edges}


def evidence_text(evidence: dict) -> str:
    return '\n'.join(n['type'] + ': ' + n['message'] for n in evidence['chain'])


def infrastructure_exception(evidence: dict) -> bool:
    text = evidence_text(evidence)
    return any(n['module'].startswith(('google.','requests.','urllib3.','grpc','socket','ssl')) or n['http_status']
               for n in evidence['chain']) or bool(re.search(
        r'TransportError|NameResolutionError|ConnectionError|ConnectionAbortedError|ConnectionRefusedError|'
        r'ConnectionResetError|BrokenPipeError|RemoteDisconnected|ProxyError|TimeoutError|ConnectTimeout|ReadTimeout|gaierror|'
        r'getaddrinfo|failed to resolve|certificate|SSL|invalid_grant|invalid_client|'
        r'429|RESOURCE_EXHAUSTED|50[0234]|UNAVAILABLE|DEADLINE_EXCEEDED|timed? ?out', text, re.I))


def classify_failure(evidence: dict, checks: list[dict]) -> dict:
    text = evidence_text(evidence)
    statuses = [n['http_status'] for n in evidence['chain'] if n['http_status']]
    if not statuses:
        match = re.search(r'\b(?:HTTP(?:Error)?[ /:]\s*|status(?:_code)?[ =:]+)(401|403|407|429|500|502|503|504)\b|\b(429|500|502|503|504)\s+(?:RESOURCE_EXHAUSTED|UNAVAILABLE|INTERNAL|DEADLINE_EXCEEDED)', text, re.I)
        if match: statuses = [int(match.group(1) or match.group(2))]
    basis = []
    permanent_auth = bool(re.search(r'invalid_grant|invalid_client|invalid credentials|permission.denied|DefaultCredentialsError|no .*credentials', text, re.I))
    for check in checks:
        if check['check'] == 'adc' and check.get('exception'):
            permanent_auth |= bool(re.search(r'invalid_grant|invalid_client|permission.denied|DefaultCredentialsError', evidence_text(check['exception']), re.I))
    if re.search(r'requests per day|RequestsPerDay|daily quota|per.day.*quota|quota.*per.day', text, re.I):
        category = 'daily_quota_exhaustion';basis = ['Explicit daily quota error in original exception.']
    elif 429 in statuses or re.search(r'RESOURCE_EXHAUSTED|ResourceExhausted', text):
        category = 'api_rate_limit';basis = ['Original provider rate/quota response; not confirmed to be daily.']
    elif permanent_auth or any(code in (401,403,407) for code in statuses):
        category = 'authentication_failure';basis = ['Original authentication rejection or permanent ADC diagnostic rejection.']
    elif re.search(r'NameResolutionError|gaierror|getaddrinfo failed|failed to resolve|name or service not known|temporary failure in name resolution', text, re.I):
        failed_hosts = [c['host'] for c in checks if c['check']=='python_dns' and c.get('ok') is False]
        disparity = any(c['check']=='windows_dns' and c.get('ok') is True and c['host'] in failed_hosts for c in checks)
        category = 'python_dns_resolution_failure' if disparity else 'dns_resolution_failure'
        basis = ['Original resolver exception.'] + (['Windows resolved the same host while the Python DNS probe failed; this does not establish why.'] if disparity else [])
    elif re.search(r'certificate|SSLError|TLS', text, re.I):
        category = 'tls_https_connection_failure';basis = ['Original TLS/certificate exception.']
    elif re.search(r'ConnectTimeout|ConnectionRefused|ConnectionReset|ConnectionAborted|BrokenPipeError|RemoteDisconnected|connection (?:refused|reset|aborted)|network is unreachable', text, re.I):
        category = 'tcp_connectivity_failure';basis = ['Original connection establishment/reset exception.']
    elif 504 in statuses or re.search(r'DEADLINE_EXCEEDED|DeadlineExceeded|ReadTimeout', text, re.I):
        category = 'provider_timeout';basis = ['Original request timeout/deadline evidence.']
    elif any(code in (500,502,503) for code in statuses) or re.search(r'ServiceUnavailable|\bUNAVAILABLE\b', text):
        category = 'provider_service_unavailable';basis = ['Original provider service-unavailable response.']
    elif not infrastructure_exception(evidence):
        category = 'software_implementation_failure';basis = ['Local software exception without transport/provider evidence.']
    else:
        category = 'unknown_infrastructure_failure';basis = ['Insufficient evidence for a more specific cause.']
        for check in checks:
            host = check.get('host')
            same = {c['check']:c.get('ok') for c in checks if c.get('host')==host}
            if check['check']=='python_dns' and check.get('ok') is False and check.get('exception') and re.search(r'gaierror|NameResolutionError',evidence_text(check['exception'])):
                category = 'python_dns_resolution_failure' if same.get('windows_dns') is True else 'dns_resolution_failure'
                basis = ['Current Python resolver failure; original cause may differ.'];break
            if check['check']=='tcp' and check.get('ok') is False and same.get('python_dns') is True and same.get('https') is not True:
                category = 'tcp_connectivity_failure';basis = ['Current TCP probe failed after successful DNS; original cause may differ.'];break
            if check['check']=='https' and check.get('ok') is False and same.get('tcp') is True and check.get('exception') and infrastructure_exception(check['exception']):
                category = 'tls_https_connection_failure';basis = ['Current HTTPS transport failed after successful TCP; original cause may differ.'];break
    permanent = permanent_auth or category=='daily_quota_exhaustion' or bool(re.search(r'certificate.verify|certificate_verify|proxy authentication required',text,re.I))
    return {'category':category,'evidence':basis,'http_status_codes':statuses,
            'permanent_failure':permanent,'interpretation_scope':'Original exception plus point-in-time probes; no inferred permanent network root cause.'}


def _google_host(value: str) -> str | None:
    try: host = urlsplit(value if '://' in value else '//'+value).hostname or ''
    except ValueError: return None
    return host if re.fullmatch(r'(?:oauth2|generativelanguage|(?:[a-z0-9-]+-)?aiplatform|aiplatform\.(?:us|eu)\.rep)\.googleapis\.com', host) else None


def diagnostic_targets(context: dict) -> list[str]:
    if context.get('provider') != 'vertexai': return ['generativelanguage.googleapis.com']
    location = context.get('location') or DEFAULT_LOCATION
    derived = vertex_host(location)
    selected = _google_host(context.get('vertex_endpoint') or derived)
    return list(dict.fromkeys(['oauth2.googleapis.com'] + ([selected] if selected else [])))


def _proxy_summary() -> dict:
    result = {}
    for key in ('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','GRPC_PROXY','http_proxy','https_proxy','all_proxy','grpc_proxy'):
        value = os.getenv(key)
        if value:
            try:
                parsed = urlsplit(value if '://' in value else '//'+value)
                host = parsed.hostname or ''
                result[key] = {'configured':True,'scheme':parsed.scheme or None,
                               'host':host if '.' in host or host=='localhost' else '[REDACTED]',
                               'port':parsed.port,'userinfo_present':bool(parsed.username or parsed.password)}
            except ValueError: result[key] = {'configured':True,'details':'unparseable; value omitted'}
    result['no_proxy_configured'] = bool(os.getenv('NO_PROXY') or os.getenv('no_proxy'))
    result['custom_ca_configured'] = {k:bool(os.getenv(k)) for k in ('REQUESTS_CA_BUNDLE','CURL_CA_BUNDLE','SSL_CERT_FILE','GRPC_DEFAULT_SSL_ROOTS_FILE_PATH')}
    return result


def _python_dns(host: str) -> dict:
    addresses = socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    return {'ok':True,'addresses':sorted({entry[4][0] for entry in addresses})}


def _tcp(host: str) -> dict:
    with socket.create_connection((host,443),timeout=PROBE_TIMEOUT) as connection:
        return {'ok':True,'remote_address':connection.getpeername()[0],'port':443,'proxy_scope':'direct TCP diagnostic only'}


def _https(host: str) -> dict:
    import requests
    url = 'https://'+host+('/token' if host=='oauth2.googleapis.com' else '/')
    with requests.Session() as session:
        # Preserve environment proxies/CA verification, but send no API key,
        # bearer token, netrc credentials or scientific generation request.
        prepared = requests.Request('HEAD',url).prepare()
        settings = session.merge_environment_settings(url,{},None,None,None)
        response = session.send(prepared,timeout=(PROBE_TIMEOUT,PROBE_TIMEOUT),allow_redirects=False,**settings)
        return {'ok':True,'http_status':response.status_code,'method':'HEAD',
                'meaning':'HTTP response proves HTTPS reachability, not authenticated API access; 401/404/405 can be expected.',
                'proxy_configured_for_request':bool(settings.get('proxies'))}


def _powershell(script: str) -> dict:
    if os.name != 'nt': return {'ok':None,'status':'unavailable','reason':'Windows command not applicable'}
    result = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-WindowStyle','Hidden','-Command',
        '[Console]::OutputEncoding=[Text.UTF8Encoding]::new();'+script],capture_output=True,text=True,
        encoding='utf-8',errors='replace',timeout=4,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode: return {'ok':None,'status':'unavailable','error':redact(result.stderr.strip())}
    return json.loads(result.stdout)


def _windows_dns(host: str) -> dict:
    return _powershell("try { $a=@(Resolve-DnsName -Name '"+host+"' -QuickTimeout -ErrorAction Stop | Where-Object IPAddress | Select-Object -ExpandProperty IPAddress); @{ok=$true;addresses=$a}|ConvertTo-Json -Compress } catch { @{ok=$false;error=$_.Exception.Message}|ConvertTo-Json -Compress }")


def _windows_configuration() -> dict:
    return _powershell("$a=@(Get-NetAdapter -ErrorAction Stop | Where-Object Status -eq 'Up' | Select-Object Name,InterfaceDescription,ifIndex,Status,LinkSpeed); $d=@(Get-DnsClientServerAddress -ErrorAction Stop | Select-Object InterfaceAlias,InterfaceIndex,AddressFamily,ServerAddresses); @{ok=$true;active_adapters=$a;dns_servers=$d}|ConvertTo-Json -Depth 6 -Compress")


def _adc() -> dict:
    import google.auth
    from google.auth.transport.requests import Request
    import requests
    credentials, _ = google.auth.default(scopes=['https://www.googleapis.com/auth/cloud-platform'])
    with requests.Session() as session:
        request = Request(session=session)
        def bounded_request(*args,**kwargs):
            kwargs['timeout'] = PROBE_TIMEOUT
            return request(*args,**kwargs)
        credentials.refresh(bounded_request)
        # Never inspect/serialize credentials.token, headers, files or request bodies.
        return {'ok':bool(credentials.valid),'method':'existing ADC refresh','token_saved':False}


def _jobs(context: dict) -> list[tuple[str,str | None,Any]]:
    jobs = [('proxy_configuration',None,_proxy_summary),('windows_network_configuration',None,_windows_configuration)]
    for host in diagnostic_targets(context):
        for name,probe in (('windows_dns',_windows_dns),('python_dns',_python_dns),('tcp',_tcp),('https',_https)):
            jobs.append((name,host,lambda h=host,p=probe:p(h)))
    if context.get('provider')=='vertexai': jobs.append(('adc',None,_adc))
    return jobs


def _worker(context: dict) -> None:
    def probe(name,host,function):
        start = time.perf_counter();started_at = timestamp()
        try:
            result = function()
            if name=='proxy_configuration': result = {'ok':True,'configuration':result}
        except Exception as exc:
            result = {'ok':False,'exception':exception_evidence(exc)}
        record = {'kind':'probe_result','check':name,'host':host,'started_at':started_at,
                  'finished_at':timestamp(),'duration_seconds':time.perf_counter()-start,**result}
        print(json.dumps(redact(record)),flush=True)
    jobs = _jobs(context)
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(jobs))
    futures = [pool.submit(probe,*job) for job in jobs]
    concurrent.futures.wait(futures,timeout=12)
    pool.shutdown(wait=False)
    # A blocked resolver/ADC thread can keep this child alive. The caller's
    # subprocess deadline kills it and retains already flushed probe results.


def named_google_hosts(evidence: dict) -> list[str]:
    """Allowed Google hosts named in the original exception, e.g. "Failed to resolve '<host>'"."""
    names = re.findall(r'[A-Za-z0-9.-]+\.googleapis\.com', evidence_text(evidence))
    return list(dict.fromkeys(h for h in (_google_host(n.lower().lstrip('.-')) for n in names) if h))


def process_scope(in_process: list[dict], checks: list[dict]) -> str:
    """Whether a resolver failure is confined to the failing agent process or shared by a fresh process."""
    failed = {c['host'] for c in in_process if c.get('ok') is False or c.get('status')=='blocked_beyond_deadline'}
    worker = {c['host']:c.get('ok') for c in checks if c['check']=='python_dns'}
    if any(worker.get(host) is True for host in failed): return 'agent_process_only'
    if any(worker.get(host) is False for host in failed): return 'system_wide'
    if failed: return 'agent_process_failed_without_worker_comparison'
    if in_process and all(c.get('ok') is True for c in in_process): return 'agent_process_resolves_now'
    return 'inconclusive'


class NetworkDiagnostics:
    def __init__(self,folder: Path,events: Any,context: dict,*,enabled: bool=True,runner=None,resolver=None):
        self.folder,self.events,self.context,self.enabled = folder,events,context,enabled
        self.runner = runner or subprocess.run
        # The worker probes a fresh process; this resolves inside the failing agent process itself, so the
        # two can be compared. A substituted runner (offline tests) disables it unless a resolver is given.
        self.in_process = resolver is not None or runner is None
        self.resolver = resolver
        self.failures: list[dict] = []

    def _start_in_process(self,hosts: list[str]):
        """Daemon threads with a deadline: a blocked getaddrinfo is reported, never waited on."""
        results,lock = {},threading.Lock()
        resolver = self.resolver or socket.getaddrinfo
        def probe(host):
            begin = time.perf_counter();started_at = timestamp()
            try:
                info = resolver(host,443,type=socket.SOCK_STREAM)
                outcome = {'ok':True,'addresses':sorted({entry[4][0] for entry in info})}
            except Exception as exc:
                outcome = {'ok':False,'exception':exception_evidence(exc)}
            with lock:
                results[host] = {'kind':'probe_result','check':'in_process_dns','host':host,'started_at':started_at,
                                 'finished_at':timestamp(),'duration_seconds':time.perf_counter()-begin,**outcome}
        threads = [threading.Thread(target=probe,args=(host,),daemon=True,name='in-process-dns') for host in hosts]
        for thread in threads: thread.start()
        return threads,results,lock,time.monotonic()+IN_PROCESS_TIMEOUT,hosts

    @staticmethod
    def _finish_in_process(pending) -> list[dict]:
        threads,results,lock,deadline,hosts = pending
        for thread in threads: thread.join(max(0.0,deadline-time.monotonic()))
        with lock: done = dict(results)
        return [redact(done[host]) if host in done else
                {'kind':'probe_result','check':'in_process_dns','host':host,'ok':None,
                 'status':'blocked_beyond_deadline','duration_seconds':None} for host in hosts]

    def _append(self,record: dict) -> None:
        if not self.enabled: return
        record = redact(record)
        with (self.folder/'network_diagnostics.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(record,ensure_ascii=False)+'\n')
        with (self.folder/'network_diagnostics.txt').open('a',encoding='utf-8') as stream:
            stream.write('['+record['timestamp']+'] '+record['kind']+'\n'+json.dumps(record,indent=2,ensure_ascii=False)+'\n\n')

    def _collect(self) -> tuple[list[dict],str]:
        try:
            result = self.runner([sys.executable,'-u',str(Path(__file__).resolve()),'--worker'],
                input=json.dumps(self.context),capture_output=True,text=True,encoding='utf-8',errors='replace',
                timeout=DIAGNOSTIC_TIMEOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            output,status = result.stdout,'completed' if result.returncode==0 else 'worker_failed'
        except subprocess.TimeoutExpired as exc:
            output,status = exc.stdout or '', 'deadline_exhausted'
        except Exception:
            return [],'worker_failed'
        if isinstance(output,bytes): output = output.decode('utf-8',errors='replace')
        checks = []
        allowed = {(name,host) for name,host,_ in _jobs(self.context)}
        for line in output.splitlines():
            try:
                record = json.loads(line)
                if record.get('kind')=='probe_result' and (record.get('check'),record.get('host')) in allowed:
                    checks.append(redact(record))
            except (ValueError,AttributeError): pass  # Never preserve arbitrary child output.
        for name,host in sorted(allowed-{(c['check'],c.get('host')) for c in checks},key=str):
            checks.append({'check':name,'host':host,'ok':None,'status':'not_completed_within_diagnostic_budget',
                           'duration_seconds':None})
        return checks,status

    def inspect(self,exc: BaseException,*,stage: str,attempt: int,turn: int | None=None) -> dict:
        start = time.perf_counter();started_at = timestamp(); evidence = exception_evidence(exc)
        initial = classify_failure(evidence,[])
        applicable = infrastructure_exception(evidence)
        if self.enabled:
            print(f'[network] {stage} attempt {attempt}: {initial["category"]}; collecting bounded diagnostics.',flush=True)
        # Explicit rate/daily quota responses already explain the failure; avoid
        # refreshing credentials unnecessarily to diagnose a quota response.
        probe = self.enabled and applicable and initial['category'] not in ('api_rate_limit','daily_quota_exhaustion')
        own_hosts = list(dict.fromkeys(diagnostic_targets(self.context)+named_google_hosts(evidence)))
        pending = self._start_in_process(own_hosts) if probe and self.in_process else None
        checks,status = self._collect() if probe else ([], 'not_needed_or_disabled')
        in_process = self._finish_in_process(pending) if pending else []
        scope = process_scope(in_process,checks) if pending else 'not_probed'
        interpretation = classify_failure(evidence,checks)
        if scope=='agent_process_only':  # evidence only; category and retry policy are unchanged
            interpretation['evidence'] = interpretation['evidence']+[
                'This agent process could not resolve a host that a fresh process resolved at the same moment.']
        required = [c for c in checks if c['check'] in ('python_dns','tcp','https','adc')]
        target_complete = self.context.get('provider')!='vertexai' or len(diagnostic_targets(self.context))>=2
        connectivity = 'reachable_now' if target_complete and required and all(c.get('ok') is True for c in required) else 'still_failing' if any(c.get('ok') is False for c in required) else 'inconclusive'
        finished_at = timestamp()
        record = {'kind':'failure_diagnostics','timestamp':finished_at,'started_at':started_at,'finished_at':finished_at,
                  'stage':stage,'turn':turn,'attempt':attempt,
                  'original_exception':evidence,'classification':interpretation,'checks':checks,
                  'in_process_checks':in_process,'process_scope':scope,'in_process_deadline_seconds':IN_PROCESS_TIMEOUT,
                  'diagnostic_status':status,'connectivity':connectivity,
                  'duration_seconds':time.perf_counter()-start,'diagnostic_deadline_seconds':DIAGNOSTIC_TIMEOUT,
                  'provider':self.context.get('provider'),'targets':diagnostic_targets(self.context),
                  'vertex_endpoint_source':'adapter_api_endpoint' if self.context.get('vertex_endpoint') else 'configured_location',
                  'vertex_endpoint_supported':target_complete,
                  'endpoint_restriction':'Only Google OAuth/Vertex/Gemini hosts are probed; arbitrary/private endpoints are omitted.'}
        self.failures.append(record)
        if self.enabled:
            self._append(record);self.events.emit('network_diagnostics',diagnostics=record)
            labels = ', '.join(f'{c["check"]}{"@"+c["host"] if c.get("host") else ""}={"PASS" if c.get("ok") is True else "FAIL" if c.get("ok") is False else "UNKNOWN"}' for c in checks)
            print(f'[network] {labels or "No active probes needed"}',flush=True)
            if in_process:
                own = ', '.join(f'in_process_dns@{c["host"]}={"PASS" if c.get("ok") is True else "FAIL" if c.get("ok") is False else "BLOCKED"}'
                                for c in in_process)
                print(f'[network] {own}; scope={scope}.',flush=True)
            print(f'[network] classification={interpretation["category"]}; connectivity={connectivity}; diagnostics={status}.',flush=True)
        return record

    def status(self,message: str) -> None:
        if self.enabled: print('[network] '+redact(message),flush=True)

    def recovered(self,*,stage: str,attempt: int,turn: int | None=None) -> None:
        record = {'kind':'recovery','timestamp':timestamp(),'stage':stage,'turn':turn,'attempt':attempt,
                  'confirmed_by':'received_model_response' if stage=='model_invocation' else 'model_initialization_succeeded'}
        self._append(record)
        if self.enabled:
            self.events.emit('infrastructure_recovered',recovery=record)
            self.status('Model response received; connectivity recovered; continuing original turn.' if stage=='model_invocation' else 'Model initialization recovered; continuing.')


if __name__=='__main__' and '--worker' in sys.argv:
    _worker(json.loads(sys.stdin.read()))
