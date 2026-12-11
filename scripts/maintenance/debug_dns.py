#!/usr/bin/env python3
"""Full DNS / name-resolution debugger for the Google endpoints the LLM agent uses.

Read-only. It never touches the robot, never changes Windows settings and never
prints credentials. By default it sends NO model request; ``--model-call N``
sends N tiny "Reply OK" prompts through the agent's own client with every DNS
lookup traced.

Stages
  1. Configuration    which host the agent would call (.env, Config), proxies,
                      package versions, stray characters in settings.
  2. Windows snapshot adapters, default routes, DNS servers per interface, NRPT,
                      DNS-over-HTTPS, VPN, network/security software, hosts
                      file, DNS cache, DNS registry policy (PowerShell, read-only).
  3. Resolver matrix  every resolver path once per host: Python getaddrinfo
                      (any/IPv4/IPv6), gethostbyname, Windows Resolve-DnsName,
                      raw DNS queries straight to each DNS server, HTTPS through
                      requests/httpx, gRPC with each resolver, and the ablation's
                      own 4-second PowerShell probes.
  4. Watch            repeats the key probes every --interval seconds for
                      --minutes: this long-running process vs a fresh process at
                      the same moment, each DNS server directly, HTTPS, network
                      changes (ipconfig diff), and a Windows snapshot (incl. DNS
                      cache) whenever something fails.
  5. Model call       optional (--model-call N), traced.
  6. Report           findings ranked, where the failure comes from, band-aids.

Output: runs/dns_debug/<timestamp>/  report.txt  events.jsonl  snapshot.json
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import platform
import random
import re
import socket
import statistics
import struct
import subprocess
import sys
import textwrap
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IS_WINDOWS = os.name == "nt"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

OAUTH_HOST = "oauth2.googleapis.com"
GLOBAL_VERTEX_HOST = "aiplatform.googleapis.com"
GEMINI_API_HOST = "generativelanguage.googleapis.com"
CONTROL_HOSTS = ["www.google.com", "www.microsoft.com"]
PUBLIC_DNS = ["8.8.8.8", "1.1.1.1"]
# Windows lists these site-local IPv6 defaults when no IPv6 DNS server is set.
PLACEHOLDER_SERVERS = {"fec0:0:0:ffff::1", "fec0:0:0:ffff::2", "fec0:0:0:ffff::3"}

# Whole process names only (anchored), so e.g. "CodeSetup" no longer matches "eset".
INTERCEPTOR_PATTERN = (
    r"^(zsa\w*|zscaler\w*|stagent\w*|nsclient\w*|acumbrella\w*|vpnagent|vpnui|csc_ui|pangp[as]|forti\w*|"
    r"pulse\w*|dsaccessservice|openvpn[\w-]*|wireguard|nordvpn[\w-]*|expressvpn\w*|warp-svc|dnscrypt-proxy|"
    r"adguard\w*|nextdns|tailscale[\w-]*|zerotier\w*|csfalcon\w*|sentinelagent|cylancesvc|mfemms|mcshield|"
    r"ccsvchst|sophos\w*|bdagent|vsserv|avp|nortonsecurity|avastsvc|avgsvc|ekrn|egui|wrsa|mbamservice)$"
)
AGENT_PRODUCTS = [
    (r"^pangp", "Palo Alto GlobalProtect VPN"), (r"^(vpnagent|vpnui|csc_ui)$", "Cisco Secure Client / AnyConnect VPN"),
    (r"^acumbrella", "Cisco Umbrella DNS filter"), (r"^(zsa|zscaler)", "Zscaler"), (r"^(stagent|nsclient)", "Netskope"),
    (r"^forti", "FortiClient"), (r"^(pulse|dsaccess)", "Ivanti/Pulse Secure"), (r"^openvpn", "OpenVPN"),
    (r"^wireguard", "WireGuard"), (r"^tailscale", "Tailscale"), (r"^zerotier", "ZeroTier"),
    (r"^warp-svc", "Cloudflare WARP"), (r"^(adguard|nextdns|dnscrypt)", "DNS filter"),
    (r"^csfalcon", "CrowdStrike Falcon"), (r"^sentinel", "SentinelOne"),
]


def describe_agents(names: list) -> str:
    """Name the product behind each matched process (unknown names are listed as-is)."""
    labels = []
    for name in map(str, names):
        product = next((label for pattern, label in AGENT_PRODUCTS if re.search(pattern, name, re.I)), None)
        labels.append(f"{name} ({product})" if product else name)
    return ", ".join(labels)
VPN_ADAPTER_PATTERN = (
    r"vpn|anyconnect|globalprotect|pangp|fortinet|forticlient|juniper|pulse|wireguard|wintun|"
    r"tap-windows|openvpn|zscaler|netskope|tailscale|zerotier|cloudflare|nordlynx|hyper-v|"
    r"virtualbox|vmware|vethernet"
)

ENV_KEYS = [
    "LLM_PROVIDER", "GOOGLE_CLOUD_LOCATION", "GOOGLE_CLOUD_REGION", "GOOGLE_VERTEX_API_TRANSPORT",
    "VERTEXAI_API_TRANSPORT", "GOOGLE_CLOUD_API_TRANSPORT", "GEMINI_MODEL", "GEMINI_BASE_URL",
    "GOOGLE_CLOUD_PROJECT", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS",
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "GRPC_PROXY",
    "GRPC_DNS_RESOLVER", "REQUESTS_CA_BUNDLE", "SSL_CERT_FILE",
]
PACKAGES = [
    "langchain-google-vertexai", "langchain-google-genai", "google-cloud-aiplatform", "google-genai",
    "google-auth", "google-api-core", "requests", "urllib3", "httpx", "httpcore", "grpcio", "python-dotenv",
]

# Error kinds that mean "the name could not be turned into an address".
DNS_KINDS = {"host_not_found", "try_again", "no_recovery", "no_data", "dns", "hung"}
LEVEL_ORDER = {"problem": 0, "warning": 1, "info": 2, "ok": 3}


# --------------------------------------------------------------------------- utilities

def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def ms_since(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


_SECRET_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "[REDACTED]"),
    (re.compile(r"ya29\.[0-9A-Za-z_\-.]+"), "[REDACTED]"),
    (re.compile(r"(?i)bearer\s+[0-9A-Za-z_\-.=]+"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)([a-z][a-z0-9+.\-]*://)[^/\s@]+@"), r"\1[REDACTED]@"),
    (re.compile(r"(?i)([?&](?:key|api_key|access_token)=)[^&\s]+"), r"\1[REDACTED]"),
]


def redact(value: Any) -> Any:
    """Strip API keys, tokens and proxy passwords from anything we save or print."""
    if isinstance(value, str):
        for pattern, replacement in _SECRET_PATTERNS:
            value = pattern.sub(replacement, value)
        secret = os.environ.get("GOOGLE_API_KEY", "")
        if len(secret) >= 8:
            value = value.replace(secret, "[REDACTED]")
        return value
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


def gai_kind(code: Any) -> str:
    """Map a getaddrinfo error number (Windows WSA or POSIX EAI) to a short kind."""
    table = {11001: "host_not_found", 11002: "try_again", 11003: "no_recovery", 11004: "no_data"}
    for name, kind in (("EAI_NONAME", "host_not_found"), ("EAI_AGAIN", "try_again"),
                       ("EAI_FAIL", "no_recovery"), ("EAI_NODATA", "no_data")):
        if hasattr(socket, name):
            table.setdefault(getattr(socket, name), kind)
    try:
        return table.get(int(code), "dns")
    except (TypeError, ValueError):
        return "dns"


KIND_MEANING = {
    "host_not_found": "WSAHOST_NOT_FOUND (11001): Windows got 'no such name' or every DNS server failed",
    "try_again": "WSATRY_AGAIN (11002): temporary failure, DNS server timed out or returned SERVFAIL",
    "no_recovery": "WSANO_RECOVERY (11003): non-recoverable resolver failure",
    "no_data": "WSANO_DATA (11004): the name exists but has no address of that type",
    "dns": "name-resolution error (resolver message, no Windows error number)",
    "hung": "the lookup did not return at all within the time limit",
    "timeout": "timed out (connection/read, or DNS server did not answer)",
    "nxdomain": "DNS server answered NXDOMAIN (name does not exist)",
    "servfail": "DNS server answered SERVFAIL",
    "refused": "DNS server answered REFUSED",
    "unreachable": "DNS server unreachable (ICMP unreachable / no route)",
    "blocked": "the local firewall blocked the query",
    "proxy": "proxy error",
    "tls": "TLS/certificate error",
    "connect": "TCP connection refused/reset/unreachable",
    "quota": "rate limit / quota",
    "auth": "authentication / permission",
    "provider_unavailable": "Google answered 5xx / UNAVAILABLE (busy or down) - the network worked",
}


def classify_text(text: str) -> str:
    t = (text or "").lower()
    match = re.search(r"errno\s*(1100[1-4])", t)
    if match:
        return gai_kind(int(match.group(1)))
    if re.search(r"getaddrinfo|nameresolutionerror|failed to resolve|dns resolution failed|c-ares|"
                 r"name or service not known|nodename nor servname|temporary failure in name resolution|"
                 r"no such host", t):
        return "dns"
    if re.search(r"proxyerror|tunnel connection failed|proxy authentication|\b407\b", t):
        return "proxy"
    if re.search(r"certificate|ssl|tls", t):
        return "tls"
    if re.search(r"timed out|timeout|deadline", t):
        return "timeout"
    if re.search(r"refused|reset|aborted|unreachable|1005[14]|10060|10061|10065", t):
        return "connect"
    if re.search(r"\b429\b|resource_exhausted|quota", t):
        return "quota"
    if re.search(r"\b40[13]\b|unauthenticated|permission|credential|invalid_grant", t):
        return "auth"
    if re.search(r"\b50[0234]\b|\bunavailable\b|high demand|overloaded", t):
        return "provider_unavailable"
    return "other"


def exception_chain(exc: BaseException, limit: int = 12) -> list[BaseException]:
    seen, queue, out = set(), [exc], []
    while queue and len(out) < limit:
        current = queue.pop(0)
        if id(current) in seen:
            continue
        seen.add(id(current))
        out.append(current)
        for attribute in ("__cause__", "__context__", "reason"):
            linked = getattr(current, attribute, None)
            if isinstance(linked, BaseException):
                queue.append(linked)
        for arg in getattr(current, "args", ()) or ():
            if isinstance(arg, BaseException):
                queue.append(arg)
    return out


def classify_exception(exc: BaseException) -> tuple[str, str]:
    chain = exception_chain(exc)
    text = redact(" <- ".join(f"{type(e).__name__}: {e}" for e in chain))[:2000]
    for item in chain:
        if isinstance(item, socket.gaierror):
            return gai_kind(item.errno), text
    return classify_text(text), text


def run_parallel(jobs: dict, timeout: float) -> dict:
    """Run probe functions in daemon threads; a lookup that never returns is reported as hung."""
    results: dict = {}
    lock = threading.Lock()
    threads = []
    for key, (function, args) in jobs.items():
        def target(key=key, function=function, args=args):
            try:
                value = function(*args)
            except BaseException as exc:  # a crashing probe must not kill the run
                value = {"ok": False, "error_kind": "probe_crash", "error": f"{type(exc).__name__}: {exc}"}
            with lock:
                results[key] = value
        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        threads.append(thread)
    deadline = time.monotonic() + timeout
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    with lock:
        out = dict(results)
    for key in jobs:
        if key not in out:
            out[key] = {"ok": False, "error_kind": "hung", "ms": timeout * 1000,
                        "error": f"no answer within {timeout:.0f}s (call still blocked)"}
    return out


class Recorder:
    """Every probe result goes to events.jsonl as it happens and stays in memory for the report."""

    def __init__(self, folder: Path):
        self.records: list[dict] = []
        self._lock = threading.Lock()
        self._stream = (folder / "events.jsonl").open("a", encoding="utf-8")

    def add(self, **record: Any) -> dict:
        record.setdefault("ts", now_iso())
        record = redact(record)
        with self._lock:
            self.records.append(record)
            self._stream.write(json.dumps(record, default=str) + "\n")
            self._stream.flush()
        return record

    def close(self) -> None:
        self._stream.close()


# --------------------------------------------------------------------------- raw DNS (no dependencies)

QTYPES = {"A": 1, "AAAA": 28, "CNAME": 5}
TYPE_NAMES = {1: "A", 28: "AAAA", 5: "CNAME"}
RCODES = {0: "NOERROR", 1: "FORMERR", 2: "SERVFAIL", 3: "NXDOMAIN", 4: "NOTIMP", 5: "REFUSED"}


def build_query(name: str, qtype: int, txid: int) -> bytes:
    """Standard recursive query (RD=1) for one name."""
    packet = bytearray(struct.pack(">HHHHHH", txid, 0x0100, 1, 0, 0, 0))
    for label in name.rstrip(".").split("."):
        raw = label.encode("ascii")  # a non-ASCII character in the name fails loudly here
        if not 0 < len(raw) < 64:
            raise ValueError(f"invalid DNS label {label!r} in {name!r}")
        packet.append(len(raw))
        packet += raw
    packet.append(0)
    packet += struct.pack(">HH", qtype, 1)
    return bytes(packet)


def _read_name(data: bytes, offset: int) -> tuple[str, int]:
    labels, end, hops = [], None, 0
    while True:
        if offset >= len(data):
            raise ValueError("truncated name")
        length = data[offset]
        if length & 0xC0 == 0xC0:
            if offset + 1 >= len(data):
                raise ValueError("truncated pointer")
            if end is None:
                end = offset + 2
            offset = ((length & 0x3F) << 8) | data[offset + 1]
            hops += 1
            if hops > 30:
                raise ValueError("compression loop")
            continue
        if length == 0:
            return ".".join(labels), (end if end is not None else offset + 1)
        labels.append(data[offset + 1:offset + 1 + length].decode("ascii", "replace"))
        offset += 1 + length


def parse_response(data: bytes, txid: int | None = None) -> dict:
    if len(data) < 12:
        raise ValueError("short DNS response")
    rid, flags, qdcount, ancount, _, _ = struct.unpack(">HHHHHH", data[:12])
    if txid is not None and rid != txid:
        raise ValueError("transaction id mismatch")
    offset = 12
    for _ in range(qdcount):
        _, offset = _read_name(data, offset)
        offset += 4
    answers = []
    for _ in range(ancount):
        name, offset = _read_name(data, offset)
        rtype, _, ttl, rdlength = struct.unpack(">HHIH", data[offset:offset + 10])
        offset += 10
        rdata = data[offset:offset + rdlength]
        if rtype == 1 and rdlength == 4:
            value = socket.inet_ntoa(rdata)
        elif rtype == 28 and rdlength == 16:
            value = socket.inet_ntop(socket.AF_INET6, rdata)
        elif rtype == 5:
            value, _ = _read_name(data, offset)
        else:
            value = rdata.hex()
        answers.append({"name": name, "type": TYPE_NAMES.get(rtype, str(rtype)), "ttl": ttl, "value": value})
        offset += rdlength
    rcode = flags & 0x000F
    return {"rcode": RCODES.get(rcode, str(rcode)), "truncated": bool(flags & 0x0200),
            "recursion_available": bool(flags & 0x0080), "answers": answers}


def _server_sockaddr(server: str) -> tuple[int, tuple]:
    family = socket.AF_INET6 if ":" in server else socket.AF_INET
    info = socket.getaddrinfo(server, 53, family, socket.SOCK_DGRAM, 0, socket.AI_NUMERICHOST)
    return family, info[0][4]


def raw_query(server: str, name: str, qtype: str = "A", timeout: float = 2.0) -> dict:
    """Ask one DNS server directly over UDP (TCP if truncated), bypassing the Windows DNS client."""
    start = time.perf_counter()
    result: dict = {"server": server, "qtype": qtype}
    try:
        family, sockaddr = _server_sockaddr(server)
        txid = random.randint(0, 0xFFFF)
        packet = build_query(name, QTYPES[qtype], txid)
        with socket.socket(family, socket.SOCK_DGRAM) as sock:
            deadline = time.perf_counter() + timeout
            sock.settimeout(timeout)
            sock.sendto(packet, sockaddr)
            while True:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    raise socket.timeout("no DNS answer")
                sock.settimeout(remaining)
                data, _ = sock.recvfrom(4096)
                try:
                    parsed = parse_response(data, txid)
                    break
                except ValueError:
                    continue  # stray or mismatched datagram
        if parsed["truncated"]:
            with socket.create_connection(sockaddr[:2], timeout=timeout) as conn:
                conn.sendall(struct.pack(">H", len(packet)) + packet)
                size = struct.unpack(">H", conn.recv(2))[0]
                data = b""
                while len(data) < size:
                    chunk = conn.recv(size - len(data))
                    if not chunk:
                        break
                    data += chunk
                parsed = parse_response(data, txid)
                result["tcp_fallback"] = True
        addresses = [a["value"] for a in parsed["answers"] if a["type"] == qtype]
        result.update(ms=ms_since(start), rcode=parsed["rcode"], addresses=addresses,
                      cnames=[a["value"] for a in parsed["answers"] if a["type"] == "CNAME"],
                      ttl=min((a["ttl"] for a in parsed["answers"]), default=None))
        if parsed["rcode"] == "NOERROR" and addresses:
            result["ok"] = True
        else:
            result["ok"] = False
            result["error_kind"] = {"NXDOMAIN": "nxdomain", "SERVFAIL": "servfail",
                                    "REFUSED": "refused"}.get(parsed["rcode"], "no_data")
            result["error"] = f"rcode={parsed['rcode']}, {len(addresses)} {qtype} records"
    except (socket.timeout, TimeoutError):
        result.update(ok=False, ms=ms_since(start), error_kind="timeout", error=f"no answer within {timeout:.1f}s")
    except ConnectionResetError as exc:  # Windows reports ICMP port-unreachable this way on UDP
        result.update(ok=False, ms=ms_since(start), error_kind="unreachable", error=str(exc))
    except PermissionError as exc:
        result.update(ok=False, ms=ms_since(start), error_kind="blocked", error=str(exc))
    except (OSError, ValueError, UnicodeError) as exc:
        kind = "unreachable" if getattr(exc, "winerror", None) in (10051, 10065) else "other"
        result.update(ok=False, ms=ms_since(start), error_kind=kind, error=f"{type(exc).__name__}: {exc}")
    return result


# --------------------------------------------------------------------------- probes

def probe_getaddrinfo(host: str, family: int = socket.AF_UNSPEC) -> dict:
    start = time.perf_counter()
    try:
        info = socket.getaddrinfo(host, 443, family, socket.SOCK_STREAM)
        return {"ok": True, "ms": ms_since(start), "addresses": sorted({entry[4][0] for entry in info})}
    except Exception as exc:
        kind, text = classify_exception(exc)
        return {"ok": False, "ms": ms_since(start), "error_kind": kind, "error": text,
                "errno": getattr(exc, "errno", None)}


def probe_gethostbyname(host: str) -> dict:
    start = time.perf_counter()
    try:
        return {"ok": True, "ms": ms_since(start), "addresses": [socket.gethostbyname(host)]}
    except Exception as exc:
        kind, text = classify_exception(exc)
        return {"ok": False, "ms": ms_since(start), "error_kind": kind, "error": text}


FRESH_CODE = (
    "import json,socket,sys,time\n"
    "out={}\n"
    "for h in sys.argv[1:]:\n"
    "    t=time.perf_counter()\n"
    "    try:\n"
    "        r=socket.getaddrinfo(h,443,0,socket.SOCK_STREAM)\n"
    "        out[h]={'ok':True,'ms':round((time.perf_counter()-t)*1000,1),'addresses':sorted({x[4][0] for x in r})}\n"
    "    except Exception as e:\n"
    "        out[h]={'ok':False,'ms':round((time.perf_counter()-t)*1000,1),'errno':getattr(e,'errno',None),"
    "'error':type(e).__name__+': '+str(e)}\n"
    "print(json.dumps(out))\n"
)


def probe_fresh_process(hosts: list[str]) -> dict:
    """Resolve the hosts in a brand-new Python process (what Part 2 / the diagnostics worker did)."""
    start = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, "-c", FRESH_CODE, *hosts], capture_output=True, text=True,
                              timeout=40, creationflags=NO_WINDOW)
        data = json.loads((proc.stdout or "").strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        return {h: {"ok": False, "error_kind": "hung", "error": "fresh process did not finish in 40s"} for h in hosts}
    except Exception as exc:
        return {h: {"ok": False, "error_kind": "probe_crash", "error": f"{type(exc).__name__}: {exc}"} for h in hosts}
    for value in data.values():
        value["process_ms"] = ms_since(start)
        if not value.get("ok"):
            value["error_kind"] = gai_kind(value["errno"]) if value.get("errno") else classify_text(value.get("error", ""))
    return data


def probe_https_requests(host: str) -> dict:
    """HTTPS HEAD through requests/urllib3 (the REST transport path), honouring env/registry proxies."""
    try:
        import requests
    except ImportError:
        return {"ok": None, "skipped": "requests not installed"}
    start = time.perf_counter()
    try:
        response = requests.head(f"https://{host}/", timeout=(5, 5), allow_redirects=False)
        return {"ok": True, "ms": ms_since(start), "status": response.status_code}
    except Exception as exc:
        kind, text = classify_exception(exc)
        return {"ok": False, "ms": ms_since(start), "error_kind": kind, "error": text}


def probe_https_httpx(host: str) -> dict:
    """HTTPS HEAD through httpx (the google-genai SDK path)."""
    try:
        import httpx
    except ImportError:
        return {"ok": None, "skipped": "httpx not installed"}
    start = time.perf_counter()
    try:
        response = httpx.head(f"https://{host}/", timeout=5.0)
        return {"ok": True, "ms": ms_since(start), "status": response.status_code}
    except Exception as exc:
        kind, text = classify_exception(exc)
        return {"ok": False, "ms": ms_since(start), "error_kind": kind, "error": text}


GRPC_CODE = r"""
import json, sys, time
import grpc
host = sys.argv[1]
start = time.perf_counter()
channel = grpc.secure_channel(host + ':443', grpc.ssl_channel_credentials())
# Empty, unauthenticated call: reaching the server returns UNAUTHENTICATED/INVALID_ARGUMENT,
# a DNS failure returns UNAVAILABLE with the resolver's message. No model is invoked.
call = channel.unary_unary('/google.cloud.aiplatform.v1.PredictionService/GenerateContent')
try:
    call(b'', timeout=20)
    out = {'ok': True, 'code': 'OK', 'details': ''}
except grpc.RpcError as error:
    code = error.code().name if error.code() else 'UNKNOWN'
    out = {'ok': code not in ('UNAVAILABLE', 'DEADLINE_EXCEEDED', 'UNKNOWN'), 'code': code,
           'details': (error.details() or '')[:800]}
out['ms'] = round((time.perf_counter() - start) * 1000, 1)
out['grpc_version'] = grpc.__version__
print(json.dumps(out))
"""


def probe_grpc(host: str, resolver: str | None) -> dict:
    env = os.environ.copy()
    if resolver:
        env["GRPC_DNS_RESOLVER"] = resolver
    try:
        proc = subprocess.run([sys.executable, "-c", GRPC_CODE, host], capture_output=True, text=True,
                              timeout=45, env=env, creationflags=NO_WINDOW)
        result = json.loads((proc.stdout or "").strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        return {"ok": False, "error_kind": "hung", "error": "gRPC probe did not finish in 45s"}
    except Exception as exc:
        return {"ok": False, "error_kind": "probe_crash", "error": f"{type(exc).__name__}: {exc}"}
    if not result.get("ok"):
        result["error_kind"] = classify_text(result.get("details", "")) if result.get("details") else "timeout"
        result["error"] = f"{result.get('code')}: {result.get('details', '')}"
    return result


# --------------------------------------------------------------------------- PowerShell (read-only)

def run_powershell(script: str, timeout: float, extra_env: dict | None = None) -> dict:
    """Run a read-only PowerShell script that prints JSON. No double quotes (command-line safe)."""
    if not IS_WINDOWS:
        return {"ok": False, "error": "not Windows", "seconds": 0.0}
    assert '"' not in script, "PowerShell scripts here must not contain double quotes"
    env = os.environ.copy()
    env.update(extra_env or {})
    start = time.perf_counter()
    try:
        proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env=env, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"PowerShell did not finish within {timeout:.0f}s",
                "seconds": round(time.perf_counter() - start, 2)}
    except OSError as exc:
        return {"ok": False, "error": f"could not start powershell.exe: {exc}", "seconds": 0.0}
    seconds = round(time.perf_counter() - start, 2)
    text = (proc.stdout or "").replace("\ufeff", "").strip()
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    stderr = redact((proc.stderr or "").strip()[-800:])
    if not starts:
        return {"ok": False, "error": "PowerShell printed no JSON", "stderr": stderr,
                "exit_code": proc.returncode, "seconds": seconds}
    try:
        data = json.loads(text[min(starts):])
    except ValueError as exc:
        return {"ok": False, "error": f"unparseable PowerShell output: {exc}", "stdout_tail": text[-400:],
                "stderr": stderr, "seconds": seconds}
    return {"ok": True, "data": data, "seconds": seconds, "stderr": stderr, "exit_code": proc.returncode}


SNAPSHOT_PS = r"""
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch {}
function ConvertTo-FlatRows($items, $keep) {
  $rows = @()
  foreach ($item in @($items)) {
    if ($null -eq $item) { continue }
    $row = @{}
    foreach ($p in $item.PSObject.Properties) {
      if ($keep -and ($keep -notcontains $p.Name)) { continue }
      if ($p.Name -like 'Cim*' -or $p.Name -like 'PS*') { continue }
      $v = $p.Value
      if ($null -eq $v) { continue }
      if ($v -is [array]) { $row[$p.Name] = @($v | ForEach-Object { [string]$_ }) } else { $row[$p.Name] = [string]$v }
    }
    $rows += $row
  }
  return ,$rows
}
function Invoke-Section([scriptblock]$body) {
  $t0 = Get-Date
  try {
    $d = & $body
    return @{ ok = $true; ms = [int]((Get-Date) - $t0).TotalMilliseconds; data = $d }
  } catch {
    return @{ ok = $false; ms = [int]((Get-Date) - $t0).TotalMilliseconds; error = [string]$_.Exception.Message }
  }
}
$out = @{}
$out['powershell'] = Invoke-Section { @{ language_mode = [string]$ExecutionContext.SessionState.LanguageMode; version = [string]$PSVersionTable.PSVersion } }
$out['adapters'] = Invoke-Section { ConvertTo-FlatRows (Get-NetAdapter) @('Name','InterfaceDescription','ifIndex','Status','LinkSpeed','MediaConnectionState','Virtual') }
$out['ip_interfaces'] = Invoke-Section { ConvertTo-FlatRows (Get-NetIPInterface | Where-Object { [string]$_.ConnectionState -eq 'Connected' }) @('InterfaceAlias','InterfaceIndex','AddressFamily','InterfaceMetric','AutomaticMetric','Dhcp') }
$out['ip_addresses'] = Invoke-Section { ConvertTo-FlatRows (Get-NetIPAddress) @('InterfaceAlias','InterfaceIndex','AddressFamily','IPAddress','PrefixOrigin','AddressState') }
$out['default_routes'] = Invoke-Section { ConvertTo-FlatRows (Get-NetRoute -DestinationPrefix @('0.0.0.0/0','::/0') -ErrorAction SilentlyContinue) @('InterfaceAlias','InterfaceIndex','AddressFamily','NextHop','RouteMetric') }
$out['dns_servers'] = Invoke-Section { ConvertTo-FlatRows (Get-DnsClientServerAddress) @('InterfaceAlias','InterfaceIndex','AddressFamily','ServerAddresses') }
$out['dns_client'] = Invoke-Section { ConvertTo-FlatRows (Get-DnsClient) @('InterfaceAlias','InterfaceIndex','ConnectionSpecificSuffix','ConnectionSpecificSuffixSearchList','RegisterThisConnectionsAddress') }
$out['dns_global'] = Invoke-Section { ConvertTo-FlatRows (Get-DnsClientGlobalSetting) @('SuffixSearchList','UseDevolution','DevolutionLevel') }
$out['nrpt'] = Invoke-Section { ConvertTo-FlatRows (Get-DnsClientNrptPolicy) $null }
$out['doh'] = Invoke-Section { ConvertTo-FlatRows (Get-DnsClientDohServerAddress) $null }
$out['vpn'] = Invoke-Section { ConvertTo-FlatRows (@(Get-VpnConnection -ErrorAction SilentlyContinue) + @(Get-VpnConnection -AllUserConnection -ErrorAction SilentlyContinue)) @('Name','ServerAddress','ConnectionStatus','SplitTunneling','TunnelType') }
$out['dns_cache'] = Invoke-Section { ConvertTo-FlatRows (Get-DnsClientCache | Where-Object { [string]$_.Entry -like '*googleapis*' -or [string]$_.Entry -like '*google.com' }) @('Entry','RecordName','Type','Status','Section','TimeToLive','Data') }
$out['dnscache_service'] = Invoke-Section { ConvertTo-FlatRows (Get-Service Dnscache) @('Name','Status','StartType') }
$out['net_profiles'] = Invoke-Section { ConvertTo-FlatRows (Get-NetConnectionProfile) @('Name','InterfaceAlias','NetworkCategory','IPv4Connectivity','IPv6Connectivity') }
$out['processes'] = Invoke-Section { @(Get-Process | Where-Object { $_.ProcessName -match $env:DNSDBG_AGENT_PATTERN } | ForEach-Object { [string]$_.ProcessName } | Sort-Object -Unique) }
$out['winhttp_proxy'] = Invoke-Section { (netsh winhttp show proxy | Out-String).Trim() }
$out | ConvertTo-Json -Depth 8 -Compress
"""

RESOLVE_PS = r"""
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch {}
$in = $env:DNSDBG_INPUT | ConvertFrom-Json
function Get-DnsProbe($name, $mode, $server) {
  $t0 = Get-Date
  try {
    if ($mode -eq 'default') { $r = @(Resolve-DnsName -Name $name -ErrorAction Stop) }
    elseif ($mode -eq 'dns_only') { $r = @(Resolve-DnsName -Name $name -DnsOnly -NoHostsFile -ErrorAction Stop) }
    else { $r = @(Resolve-DnsName -Name $name -Server $server -DnsOnly -NoHostsFile -QuickTimeout -Type A -ErrorAction Stop) }
    $ips = @($r | Where-Object { $_.IPAddress } | ForEach-Object { [string]$_.IPAddress })
    $cn = @($r | Where-Object { $_.NameHost } | ForEach-Object { [string]$_.NameHost })
    return @{ host = $name; mode = $mode; server = $server; ok = ($ips.Count -gt 0); ms = [int]((Get-Date) - $t0).TotalMilliseconds; addresses = $ips; cnames = $cn }
  } catch {
    $code = ''
    try { $code = [string]$_.Exception.NativeErrorCode } catch {}
    return @{ host = $name; mode = $mode; server = $server; ok = $false; ms = [int]((Get-Date) - $t0).TotalMilliseconds; error = [string]$_.Exception.Message; code = $code }
  }
}
$results = @()
foreach ($h in @($in.hosts | Where-Object { $_ })) {
  foreach ($m in @($in.modes | Where-Object { $_ })) { $results += ,(Get-DnsProbe $h $m $null) }
  foreach ($s in @($in.servers | Where-Object { $_ })) { $results += ,(Get-DnsProbe $h 'server' $s) }
}
$cache = @()
try {
  $cache = @(Get-DnsClientCache | Where-Object { [string]$_.Entry -like '*googleapis*' -or @($in.hosts) -contains [string]$_.Entry } | ForEach-Object { @{ entry = [string]$_.Entry; name = [string]$_.RecordName; type = [string]$_.Type; status = [string]$_.Status; ttl = [string]$_.TimeToLive; data = [string]$_.Data } })
} catch {}
ConvertTo-Json -InputObject @{ results = $results; cache = $cache } -Depth 6 -Compress
"""


def windows_resolve(hosts: list[str], servers: list[str], modes=("default", "dns_only"), timeout: float = 240) -> dict:
    usable = [s for s in servers if "%" not in s]  # Resolve-DnsName -Server takes no zone index
    payload = json.dumps({"hosts": list(hosts), "servers": usable, "modes": list(modes)})
    result = run_powershell(RESOLVE_PS, timeout, {"DNSDBG_INPUT": payload})
    if result.get("ok"):
        data = result["data"] if isinstance(result["data"], dict) else {}
        return {"ok": True, "seconds": result["seconds"], "results": as_list(data.get("results")),
                "cache": as_list(data.get("cache"))}
    return {"ok": False, "seconds": result.get("seconds"), "error": result.get("error"), "stderr": result.get("stderr")}


def as_list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def section(snapshot: dict, name: str) -> list:
    entry = (snapshot or {}).get(name) or {}
    return as_list(entry.get("data")) if entry.get("ok") else []


def doh_for_servers(snapshot: dict, servers: list[dict]) -> list[dict]:
    """DoH templates that belong to a DNS server this PC actually uses (Windows lists many by default)."""
    in_use = {s["address"].split("%")[0].lower() for s in servers if s.get("kind") in ("configured", "manual")}
    return [row for row in section(snapshot, "doh") if str(row.get("ServerAddress", "")).lower() in in_use]


def time_powershell_start(rounds: int = 3) -> list[float]:
    durations = []
    for _ in range(rounds):
        start = time.perf_counter()
        try:
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "exit 0"],
                           capture_output=True, timeout=60, creationflags=NO_WINDOW)
            durations.append(round(time.perf_counter() - start, 2))
        except Exception:
            durations.append(60.0)
    return durations


def legacy_ablation_probes(host: str, rounds: int = 2) -> list[dict]:
    """Run the ablation's own windows_dns / windows_network_configuration probes (4-second limit)."""
    try:
        from src.agents.dye_demo.component_ablation import network_diagnostics as nd
    except Exception as exc:
        return [{"ok": None, "skipped": f"network_diagnostics not importable: {type(exc).__name__}: {exc}"}]

    def wrap(name, function, *args):
        start = time.perf_counter()
        try:
            value = function(*args)
            ok = value.get("ok") if isinstance(value, dict) else None
            return {"check": name, "ok": ok, "seconds": round(time.perf_counter() - start, 2),
                    "outcome": "PASS" if ok is True else "FAIL" if ok is False else "UNKNOWN",
                    "error": value.get("error") if isinstance(value, dict) else None}
        except subprocess.TimeoutExpired:
            # exc.timeout can hold the *remaining* time (e.g. 0.015s), so report the elapsed time instead.
            elapsed = round(time.perf_counter() - start, 2)
            return {"check": name, "ok": False, "seconds": elapsed, "outcome": "FAIL", "timed_out": True,
                    "error": f"still running after {elapsed:.1f}s; the ablation kills it at 4s"}
        except Exception as exc:
            return {"check": name, "ok": False, "seconds": round(time.perf_counter() - start, 2),
                    "outcome": "FAIL", "error": f"{type(exc).__name__}: {exc}"[:300], "timed_out": False}

    out = []
    for round_number in range(1, rounds + 1):
        # The ablation starts these three PowerShell processes at the same moment.
        jobs = {("windows_dns", OAUTH_HOST): (wrap, ("windows_dns", nd._windows_dns, OAUTH_HOST)),
                ("windows_dns", host): (wrap, ("windows_dns", nd._windows_dns, host)),
                ("windows_network_configuration", None): (wrap, ("windows_network_configuration", nd._windows_configuration))}
        for (name, target), value in run_parallel(jobs, 30).items():
            value.update(round=round_number, host=target, check=name)
            out.append(value)
    return out


# --------------------------------------------------------------------------- stage 1: configuration

def describe_value(key: str, value: str | None) -> dict | None:
    if value is None:
        return None
    flags = []
    if value != value.strip():
        flags.append("leading/trailing whitespace")
    if any(ch in value for ch in "\"'"):
        flags.append("quote characters")
    if any(ord(ch) < 32 or ord(ch) == 0xFEFF for ch in value):
        flags.append("control/BOM characters")
    if key in ("GOOGLE_API_KEY", "GOOGLE_CLOUD_PROJECT", "GOOGLE_APPLICATION_CREDENTIALS"):
        shown = f"<set, {len(value)} chars>"
    elif "PROXY" in key:
        shown = redact(value)
    else:
        shown = repr(value)
    return {"shown": shown, "flags": flags}


def inspect_dotenv(path: Path) -> dict:
    if not path.exists():
        return {"exists": False, "path": str(path)}
    raw = path.read_bytes()
    text = raw.decode("utf-8", "replace").lstrip("\ufeff")
    seen: dict[str, int] = Counter()
    values = {}
    for line in text.splitlines():
        match = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$", line)
        if not match:
            continue
        key, value = match.group(1), match.group(2)
        seen[key] += 1
        if key.upper() in ENV_KEYS:
            values[key] = describe_value(key.upper(), value)
    return {"exists": True, "path": str(path), "bom": raw.startswith(b"\xef\xbb\xbf"), "crlf": b"\r\n" in raw,
            "duplicate_keys": sorted(k for k, n in seen.items() if n > 1), "values_as_written": values}


def package_versions() -> dict:
    from importlib import metadata
    out = {}
    for name in PACKAGES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    return out


def effective_proxies(url: str) -> dict:
    out: dict = {}
    try:
        import requests.utils
        out["requests_for_vertex_url"] = redact(requests.utils.get_environ_proxies(url))
    except Exception as exc:
        out["requests_error"] = f"{type(exc).__name__}: {exc}"
    try:
        import urllib.request
        out["urllib_getproxies"] = redact(urllib.request.getproxies())
        if IS_WINDOWS:
            out["windows_registry_proxies"] = redact(urllib.request.getproxies_registry())
    except Exception:
        pass
    return out


def collect_config(args) -> dict:
    before = {k: os.environ.get(k) for k in ENV_KEYS}
    info: dict = {"process_env_before_dotenv": {k: describe_value(k, v) for k, v in before.items() if v is not None},
                  "dotenv": inspect_dotenv(ROOT / ".env")}
    try:
        from src.core.config import Config  # loads .env exactly like the agent does
        provider = Config.get_llm_provider()
        location = Config.get_google_cloud_location()
        transport = Config.get_vertex_api_transport()
        model = Config.get_gemini_model()
        base_url = getattr(Config, "GEMINI_BASE_URL", "") or ""
        info["config_source"] = "src.core.config.Config"
    except Exception as exc:
        info["config_error"] = f"{type(exc).__name__}: {exc}"
        try:
            from dotenv import load_dotenv
            load_dotenv(ROOT / ".env")
        except Exception:
            pass
        provider = (os.getenv("LLM_PROVIDER") or "").strip().lower() or "unknown"
        location = (os.getenv("GOOGLE_CLOUD_LOCATION") or "us-central1").strip()
        transport = (os.getenv("GOOGLE_VERTEX_API_TRANSPORT") or "rest").strip().lower()
        model = (os.getenv("GEMINI_MODEL") or "").strip()
        base_url = (os.getenv("GEMINI_BASE_URL") or "").strip()
        info["config_source"] = "environment fallback"
    if args.location:
        location = args.location
    from src.core.llm_options import vertex_host as endpoint_host
    vertex_host = endpoint_host(location)
    base_host = None
    if base_url:
        from urllib.parse import urlsplit
        base_host = urlsplit(base_url).hostname
    primary = vertex_host if provider == "vertexai" else (base_host or GEMINI_API_HOST)
    info.update(provider=provider, location=location, location_repr=repr(location), transport=transport,
                model=model, vertex_host=vertex_host, primary_host=primary, gemini_base_url_host=base_host,
                vertex_host_valid=bool(re.fullmatch(r"[a-z0-9.\-]+", vertex_host)),
                effective_env={k: describe_value(k, os.environ.get(k)) for k in ENV_KEYS if os.environ.get(k) is not None},
                proxies=effective_proxies(f"https://{primary}/"),
                packages=package_versions(),
                python={"version": sys.version.split()[0], "executable": sys.executable,
                        "conda_env": os.environ.get("CONDA_DEFAULT_ENV"), "platform": platform.platform(),
                        "has_ipv6": socket.has_ipv6})
    return info


# --------------------------------------------------------------------------- stage 2: Windows snapshot

def read_registry() -> dict:
    if not IS_WINDOWS:
        return {}
    import winreg
    keys = {
        "dnscache_parameters": (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\Dnscache\Parameters", None),
        "dns_client_policy": (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Policies\Microsoft\Windows NT\DNSClient", None),
        "tcpip6_parameters": (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters",
                              {"DisabledComponents"}),
        "internet_settings_user": (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
                                   {"ProxyEnable", "ProxyServer", "AutoConfigURL", "ProxyOverride", "AutoDetect"}),
    }
    keep_types = {winreg.REG_DWORD, winreg.REG_SZ, winreg.REG_EXPAND_SZ, winreg.REG_MULTI_SZ, winreg.REG_QWORD}
    out = {}
    for label, (hive, path, wanted) in keys.items():
        values = {}
        try:
            with winreg.OpenKey(hive, path) as key:
                index = 0
                while True:
                    try:
                        name, value, kind = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    index += 1
                    if kind in keep_types and (wanted is None or name in wanted) and not name.startswith("ServiceDll"):
                        values[name] = redact(value) if isinstance(value, str) else value
            out[label] = values
        except OSError:
            out[label] = None  # key absent: no policy set
    return out


def hosts_file_entries() -> dict:
    path = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "drivers" / "etc" / "hosts"
    try:
        lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines()]
    except OSError as exc:
        return {"path": str(path), "error": str(exc)}
    active = [line for line in lines if line and not line.startswith("#")]
    return {"path": str(path), "active_entries": active[:50],
            "google_entries": [line for line in active if "google" in line.lower()]}


def ipconfig_all() -> str:
    if not IS_WINDOWS:
        return ""
    try:
        proc = subprocess.run(["ipconfig", "/all"], capture_output=True, timeout=20, creationflags=NO_WINDOW)
    except Exception:
        return ""
    text = None
    for encoding in ("oem", "mbcs", "utf-8"):
        try:
            text = proc.stdout.decode(encoding, errors="replace")
            break
        except LookupError:
            continue
    if text is None:
        text = proc.stdout.decode("utf-8", errors="replace")
    # Lease times are recomputed on every call and jitter by a second; any line holding a clock time is
    # dropped so only real changes (addresses, DNS servers, adapters up/down) count as a network change.
    return "\n".join(line for line in text.splitlines() if not re.search(r"\d{1,2}:\d{2}:\d{2}", line))


def servers_from_ipconfig(text: str) -> list[str]:
    """English-locale fallback when PowerShell is unavailable."""
    servers, collecting = [], False
    for line in text.splitlines():
        if "DNS Servers" in line and ":" in line:
            collecting = True
            candidate = line.split(":", 1)[1].strip()
        elif collecting and re.match(r"^\s{20,}\S+$", line):
            candidate = line.strip()
        else:
            collecting = False
            continue
        if re.fullmatch(r"[0-9a-fA-F:.%]+", candidate or ""):
            servers.append(candidate)
    return list(dict.fromkeys(servers))


def discover_servers(snapshot: dict, ipconfig_text: str, args) -> list[dict]:
    servers: dict[str, dict] = {}
    connected = {str(row.get("InterfaceIndex")) for row in section(snapshot, "ip_interfaces")}
    for row in section(snapshot, "dns_servers"):
        index = str(row.get("InterfaceIndex"))
        if connected and index not in connected:
            continue
        addresses = row.get("ServerAddresses") or []
        if isinstance(addresses, str):
            addresses = addresses.split()
        for address in addresses:
            address = address.strip()
            if not address:
                continue
            key = f"{address}%{index}" if address.lower().startswith("fe80") and "%" not in address else address
            kind = "placeholder" if address.lower() in PLACEHOLDER_SERVERS else "configured"
            entry = servers.setdefault(key, {"address": key, "kind": kind, "interfaces": []})
            alias = row.get("InterfaceAlias")
            if alias and alias not in entry["interfaces"]:
                entry["interfaces"].append(alias)
    if not servers:
        for address in servers_from_ipconfig(ipconfig_text):
            kind = "placeholder" if address.lower() in PLACEHOLDER_SERVERS else "configured"
            servers.setdefault(address, {"address": address, "kind": kind, "interfaces": ["(from ipconfig)"]})
    for address in args.dns_server or []:
        servers.setdefault(address, {"address": address, "kind": "manual", "interfaces": []})
    if args.public_dns:
        for address in PUBLIC_DNS:
            servers.setdefault(address, {"address": address, "kind": "public", "interfaces": []})
    return list(servers.values())


# --------------------------------------------------------------------------- stage 4: watch

def failure_snapshot(rec: Recorder, hosts: list[str], servers: list[dict], iteration: int) -> None:
    targets = [s["address"] for s in servers if s["kind"] in ("configured", "manual")]
    result = windows_resolve(hosts, targets, modes=("default", "dns_only"), timeout=120)
    rec.add(stage="watch", probe="failure_snapshot", iteration=iteration, hosts=hosts, **result)


def watch(rec: Recorder, ctx: dict, minutes: float, interval: float) -> int:
    google, control, primary = ctx["watch_google_hosts"], ctx["control_hosts"], ctx["primary_host"]
    query_servers = [s for s in ctx["servers"] if s["kind"] != "placeholder"]
    previous_ipconfig = ipconfig_all()
    end = time.monotonic() + minutes * 60
    rounds_total = max(1, int(minutes * 60 // interval))
    iteration, snapshots_taken, failing_rounds = 0, 0, 0
    print(f"  Watching for {minutes:g} min, every {interval:g}s (about {rounds_total} rounds). Ctrl+C stops early.")
    try:
        while time.monotonic() < end:
            iteration += 1
            round_start = time.monotonic()
            jobs: dict = {("getaddrinfo", h): (probe_getaddrinfo, (h,)) for h in google + control}
            jobs[("fresh_process", None)] = (probe_fresh_process, (google + control,))
            jobs[("https_requests", primary)] = (probe_https_requests, (primary,))
            for server in query_servers:
                jobs[("raw_dns", server["address"])] = (raw_query, (server["address"], primary, "A", 2.0))
            results = run_parallel(jobs, 30)
            failures = []
            for (probe, target), value in results.items():
                if probe == "fresh_process":
                    if "hung" == value.get("error_kind") or "probe_crash" == value.get("error_kind"):
                        value = {h: value for h in google + control}
                    for host, item in value.items():
                        rec.add(stage="watch", probe="fresh_process", iteration=iteration, host=host, **item)
                        if not item.get("ok"):
                            failures.append(f"{host} {item.get('error_kind')} (fresh process)")
                elif probe == "raw_dns":
                    rec.add(stage="watch", probe="raw_dns", iteration=iteration, host=primary, **value)
                    if not value.get("ok"):
                        failures.append(f"server {target}: {value.get('error_kind')}")
                else:
                    rec.add(stage="watch", probe=probe, variant="any", iteration=iteration, host=target, **value)
                    if value.get("ok") is False:
                        failures.append(f"{target} {value.get('error_kind')} ({'in-process' if probe == 'getaddrinfo' else 'HTTPS'})")
            current_ipconfig = ipconfig_all()
            changed = bool(previous_ipconfig and current_ipconfig and current_ipconfig != previous_ipconfig)
            if changed:
                diff = list(difflib.unified_diff(previous_ipconfig.splitlines(), current_ipconfig.splitlines(),
                                                 "before", "after", lineterm="", n=0))[:80]
                rec.add(stage="watch", probe="network_change", iteration=iteration, diff=diff)
                previous_ipconfig = current_ipconfig
            name_failures = [f for f in failures if not f.startswith("server ")]
            if name_failures:
                failing_rounds += 1
                if IS_WINDOWS and (snapshots_taken < 5 or failing_rounds % 10 == 0):
                    snapshots_taken += 1
                    failed_hosts = sorted({f.split()[0] for f in name_failures})
                    failure_snapshot(rec, failed_hosts, ctx["servers"], iteration)
            ok_inproc = all(results[("getaddrinfo", h)].get("ok") for h in google + control)
            ok_https = results[("https_requests", primary)].get("ok") is not False
            server_ok = sum(1 for s in query_servers if results[("raw_dns", s["address"])].get("ok"))
            stamp = datetime.now().strftime("%H:%M:%S")
            line = (f"  [{stamp}] #{iteration:<3} in-process {'OK ' if ok_inproc else 'FAIL'}  "
                    f"https {'OK ' if ok_https else 'FAIL'}  dns-servers {server_ok}/{len(query_servers)} OK"
                    f"{'  NETWORK CHANGED' if changed else ''}")
            print(line + (f"  <- {'; '.join(failures[:4])}" if failures else ""), flush=True)
            time.sleep(max(0.0, interval - (time.monotonic() - round_start)))
    except KeyboardInterrupt:
        print("\n  Watch stopped by Ctrl+C; writing the report.")
    return iteration


# --------------------------------------------------------------------------- stage 5: traced model call

class LookupTracer:
    """Wraps socket.getaddrinfo so every lookup the real client makes is logged (host shown with repr)."""

    def __init__(self):
        self.entries: list[dict] = []
        self.label = "init"
        self._original: Callable | None = None
        self._lock = threading.Lock()

    def install(self) -> None:
        original = self._original = socket.getaddrinfo

        def traced(host, port, *args, **kwargs):
            start = time.perf_counter()
            try:
                result = original(host, port, *args, **kwargs)
                self._add(host, port, True, ms_since(start), addresses=sorted({r[4][0] for r in result}))
                return result
            except Exception as exc:
                kind, text = classify_exception(exc)
                self._add(host, port, False, ms_since(start), error_kind=kind, error=text)
                raise

        socket.getaddrinfo = traced

    def uninstall(self) -> None:
        if self._original is not None:
            socket.getaddrinfo = self._original

    def _add(self, host, port, ok, ms, **extra) -> None:
        name = host.decode("ascii", "replace") if isinstance(host, bytes) else str(host)
        with self._lock:
            self.entries.append({"label": self.label, "host": name, "host_repr": repr(name), "port": port,
                                 "ok": ok, "ms": ms, "thread": threading.current_thread().name, **extra})

    def take(self, label: str) -> list[dict]:
        with self._lock:
            return [e for e in self.entries if e["label"] == label]


class StartupTimer:
    """Times the slow, non-network parts of using the client: google.auth.default(), the gcloud subprocess
    google.auth runs to look up the project, and any other subprocess started meanwhile."""

    def __init__(self):
        self.events: list[dict] = []
        self.label = "init"
        self._restore: list[tuple] = []
        self._lock = threading.Lock()

    def _log(self, kind: str, seconds: float, **extra) -> None:
        with self._lock:
            self.events.append({"label": self.label, "kind": kind, "seconds": round(seconds, 2), **extra})

    def _wrap(self, owner, name: str, kind: str) -> None:
        original = getattr(owner, name)

        def wrapped(*args, **kwargs):
            start = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                self._log(kind, time.perf_counter() - start)

        setattr(owner, name, wrapped)
        self._restore.append((owner, name, original))

    def install(self) -> None:
        try:
            import google.auth
            from google.auth import _cloud_sdk
        except Exception:
            return
        self._wrap(google.auth, "default", "google.auth.default")
        self._wrap(_cloud_sdk, "get_project_id", "gcloud project lookup")
        original_init = subprocess.Popen.__init__
        timer = self

        def popen_init(popen, *args, **kwargs):
            command = args[0] if args else kwargs.get("args", "")
            first = command if isinstance(command, str) else (command[0] if command else "")
            timer._log("subprocess started", 0.0, command=Path(str(first)).name[:60])
            return original_init(popen, *args, **kwargs)

        subprocess.Popen.__init__ = popen_init
        self._restore.append((subprocess.Popen, "__init__", original_init))

    def uninstall(self) -> None:
        for owner, name, original in reversed(self._restore):
            setattr(owner, name, original)

    def take(self, label: str) -> list[dict]:
        with self._lock:
            return [e for e in self.events if e["label"] == label]


def summarize_startup(events: list[dict]) -> str:
    parts = []
    for kind in ("google.auth.default", "gcloud project lookup"):
        rows = [e for e in events if e["kind"] == kind]
        if rows:
            parts.append(f"{kind} x{len(rows)} = {sum(e['seconds'] for e in rows):.1f}s")
    commands = Counter(e.get("command") for e in events if e["kind"] == "subprocess started")
    if commands:
        parts.append("subprocesses: " + ", ".join(f"{c} x{n}" for c, n in commands.items()))
    return "; ".join(parts) or "no auth/subprocess activity"


def model_stage(rec: Recorder, calls: int, interval: float, timeout: float) -> None:
    try:
        from src.core.config import Config
        from langchain_core.messages import HumanMessage
    except Exception as exc:
        rec.add(stage="model", probe="model_setup", ok=False, error=f"{type(exc).__name__}: {exc}")
        print(f"  Could not import the agent's LLM factory: {exc}")
        return
    tracer = LookupTracer()
    tracer.install()
    timer = StartupTimer()
    timer.install()  # before the import, so `from google.auth import default` binds the timed version

    # Import time on its own: the factory imports the client library lazily inside get_llm().
    module = "langchain_google_vertexai" if Config.get_llm_provider() == "vertexai" else "langchain_google_genai"
    start = time.perf_counter()
    try:
        __import__(module)
        import_seconds = round(time.perf_counter() - start, 2)
        rec.add(stage="model", probe="model_import", ok=True, module=module, seconds=import_seconds)
        print(f"  import {module}: {import_seconds:.1f}s")
    except Exception as exc:
        rec.add(stage="model", probe="model_import", ok=False, module=module, error=f"{type(exc).__name__}: {exc}")

    def build(label: str):
        tracer.label = timer.label = label
        start = time.perf_counter()
        try:
            llm = Config.get_llm(temperature=0, max_retries=0)
            field = next((k for k in ("timeout", "request_timeout") if k in getattr(type(llm), "model_fields", {})), None)
            if field:
                setattr(llm, field, timeout)
            details = {k: str(getattr(llm, k)) for k in ("model", "model_name", "location", "api_transport",
                                                          "api_endpoint", "base_url") if getattr(llm, k, None)}
            startup = timer.take(label)
            rec.add(stage="model", probe="model_init", variant=label, ok=True, ms=ms_since(start),
                    client=f"{type(llm).__module__}.{type(llm).__name__}", details=details, lookups=tracer.take(label),
                    startup=startup)
            print(f"  client built in {ms_since(start) / 1000:.1f}s ({summarize_startup(startup)})")
            return llm
        except Exception as exc:
            kind, text = classify_exception(exc)
            rec.add(stage="model", probe="model_init", variant=label, ok=False, ms=ms_since(start),
                    error_kind=kind, error=text, lookups=tracer.take(label), startup=timer.take(label))
            print(f"  Client construction failed: {kind}: {text[:200]}")
            return None

    def invoke(llm, label: str, variant: str, call: int) -> bool:
        tracer.label = timer.label = label
        start = time.perf_counter()
        try:
            reply = llm.invoke([HumanMessage(content="Reply with the single word OK.")])
            result = {"ok": True, "reply": str(getattr(reply, "content", ""))[:40]}
        except Exception as exc:
            kind, text = classify_exception(exc)
            result = {"ok": False, "error_kind": kind, "error": text}
        lookups = tracer.take(label)
        startup = timer.take(label)
        rec.add(stage="model", probe="model_call", variant=variant, call=call, ms=ms_since(start),
                lookups=lookups, startup=startup, **result)
        hosts = ", ".join(sorted({f"{e['host_repr']}{'' if e['ok'] else ' FAILED'}" for e in lookups})) or "none seen by Python"
        status = "OK" if result["ok"] else f"FAIL {result['error_kind']}"
        lookup_seconds = sum(e.get("ms", 0) for e in lookups) / 1000
        print(f"  model call {call} ({variant}): {status} in {ms_since(start) / 1000:.1f}s; lookups: {hosts} "
              f"({lookup_seconds:.1f}s in DNS); {summarize_startup(startup)}")
        if not result["ok"]:
            print(f"    error: {result['error'][:300]}")
        return result["ok"]

    try:
        llm = build("init")
        if llm is None:
            return
        fresh_tried = False
        for call in range(1, calls + 1):
            ok = invoke(llm, f"call{call}", "same_client", call)
            if not ok and not fresh_tried:
                fresh_tried = True
                fresh = build(f"call{call}_fresh_init")
                if fresh is not None:
                    invoke(fresh, f"call{call}_fresh", "fresh_client", call)
            if call < calls:
                time.sleep(interval)
    except KeyboardInterrupt:
        print("\n  Model calls stopped by Ctrl+C.")
    finally:
        timer.uninstall()
        tracer.uninstall()


# --------------------------------------------------------------------------- analysis

def _fail_count(rows: list[dict]) -> tuple[int, int]:
    rows = [r for r in rows if r.get("ok") is not None]
    return sum(1 for r in rows if not r.get("ok")), len(rows)


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]


def analyze(records: list[dict], ctx: dict) -> list[dict]:
    """Turn raw probe records into ranked findings: what failed, where it comes from, a band-aid."""
    findings: list[dict] = []

    def add(level, title, detail="", source="", bandaid=""):
        findings.append({"level": level, "title": title, "detail": detail, "source": source, "bandaid": bandaid})

    google = set(ctx.get("google_hosts", []))
    control = set(ctx.get("control_hosts", []))
    config = ctx.get("config", {})
    snapshot = ctx.get("snapshot", {})
    servers = {s["address"]: s for s in ctx.get("servers", [])}

    # ---- configuration
    location = config.get("location", "")
    if location and not re.fullmatch(r"[a-z0-9\-]+", location):
        add("problem", "GOOGLE_CLOUD_LOCATION is not a plain region name",
            f"Value {location!r} makes the agent call {config.get('vertex_host')!r}, which cannot resolve.",
            "configuration (.env, or a terminal/system environment variable that overrides .env)",
            "Set it to a plain region such as us-central1 (no quotes, spaces or comments).")
    for key, desc in (config.get("effective_env") or {}).items():
        if desc and desc.get("flags"):
            add("warning", f"{key} contains {', '.join(desc['flags'])}",
                f"Effective value {desc['shown']}.", "configuration",
                "Remove the stray characters from .env (and from any $env: or system variable).")
    overridden = sorted(set(config.get("process_env_before_dotenv") or {}) & set(
        ((config.get("dotenv") or {}).get("values_as_written") or {})))
    if overridden:
        add("info", "Some settings come from the terminal/system environment, not .env",
            f"{', '.join(overridden)} were already set before .env was read; python-dotenv does not override them.",
            "configuration")
    if (config.get("dotenv") or {}).get("bom"):
        add("warning", ".env starts with a UTF-8 BOM", "The first variable in .env may be ignored by some loaders.",
            "configuration", "Re-save .env as UTF-8 without BOM.")
    if config.get("provider") == "vertexai" and config.get("transport") == "grpc":
        add("warning", "Vertex transport is gRPC",
            "gRPC resolves names with its own resolver (c-ares), which is known to fail on some Windows networks "
            "while the normal Windows resolver works.", "gRPC resolver",
            "Set GOOGLE_VERTEX_API_TRANSPORT=rest in .env (the repo default), or GRPC_DNS_RESOLVER=native.")
    proxies = {k: v for k, v in ((config.get("proxies") or {}).get("requests_for_vertex_url") or {}).items()
               if k.lower() in ("http", "https", "all")}  # "no" is only the NO_PROXY bypass list
    if proxies:
        add("info", "An HTTPS proxy is used for Google requests",
            f"Proxy settings {proxies}. Through a proxy this PC only resolves the PROXY's name; the proxy resolves "
            "Google. A 'failed to resolve' error can then be about the proxy host.", "proxy")

    # ---- traced model calls
    model_calls = [r for r in records if r.get("probe") == "model_call"]
    model_inits = [r for r in records if r.get("probe") == "model_init"]
    for init in model_inits:
        if not init.get("ok"):
            add("problem", f"Building the LLM client failed ({init.get('error_kind')})", init.get("error", "")[:400],
                "client construction (ADC refresh / configuration)")
    import_row = next((r for r in records if r.get("probe") == "model_import" and r.get("ok")), None)
    first_init = next((r for r in model_inits if r.get("ok")), None)
    first_call = next((r for r in records if r.get("probe") == "model_call"), None)
    import_s = (import_row or {}).get("seconds") or 0.0
    init_s = (first_init or {}).get("ms", 0) / 1000
    call_s = (first_call or {}).get("ms", 0) / 1000
    if import_s + init_s + call_s > 30:
        startup = ((first_init or {}).get("startup") or []) + ((first_call or {}).get("startup") or [])
        gcloud_s = sum(e["seconds"] for e in startup if e["kind"] == "gcloud project lookup")
        dns_s = sum(e.get("ms", 0) for e in ((first_call or {}).get("lookups") or [])) / 1000
        add("warning", f"Getting the first model answer takes {import_s + init_s + call_s:.0f}s, and it is not DNS",
            f"Library import {import_s:.1f}s, client construction {init_s:.1f}s, first call {call_s:.1f}s "
            f"(of which DNS {dns_s:.1f}s). Auth/subprocess work: {summarize_startup(startup)}.",
            "client start-up: library import, google.auth.default() and the gcloud CLI it runs",
            ("Most of it is google.auth running the gcloud CLI to look up the project. Pointing GOOGLE_APPLICATION_"
             "CREDENTIALS at a copy of the ADC file (not the default path) should skip that call, since "
             "GOOGLE_CLOUD_PROJECT is already set." if gcloud_s > 0.5 * (init_s + call_s) else
             "Slow imports on a managed laptop usually mean antivirus scanning site-packages; a second run "
             "in the same environment shows whether it is a one-off."))
    if model_calls:
        same = [r for r in model_calls if r.get("variant") == "same_client"]
        fresh = [r for r in model_calls if r.get("variant") == "fresh_client"]
        failed = [r for r in same if not r.get("ok")]
        all_lookups = [e for r in model_calls + model_inits for e in (r.get("lookups") or [])]
        if not failed:
            add("ok", f"All {len(same)} traced model calls worked",
                "The agent's own client resolved and reached Google every time during this run.")
        for r in failed[:3]:
            bad = [e for e in (r.get("lookups") or []) if not e.get("ok")]
            if bad:
                add("problem", f"Model call {r.get('call')} failed because Python could not resolve {bad[0]['host_repr']}",
                    f"{bad[0].get('error_kind')}: {KIND_MEANING.get(bad[0].get('error_kind'), '')}. Error: {r.get('error', '')[:300]}",
                    "Windows resolver (getaddrinfo) as seen by the agent's process")
            elif r.get("error_kind") in DNS_KINDS:
                seen = sorted({e["host_repr"] for e in (r.get("lookups") or [])}) or ["none"]
                add("problem", f"Model call {r.get('call')} failed with a DNS error, but no Python lookup failed",
                    f"Python lookups during the call: {', '.join(seen)}. The failing resolver is outside Python: "
                    "gRPC's own resolver, or the proxy resolving the name.", "gRPC resolver or proxy",
                    "Use REST transport (GOOGLE_VERTEX_API_TRANSPORT=rest) or GRPC_DNS_RESOLVER=native; check the proxy.")
            else:
                add("warning", f"Model call {r.get('call')} failed, but not with a DNS error ({r.get('error_kind')})",
                    r.get("error", "")[:400], "not DNS: see the error kind")
        if any(r.get("error_kind") in DNS_KINDS for r in failed) and fresh and all(r.get("ok") for r in fresh):
            add("problem", "The failure stuck to the client object: a newly built client worked straight away",
                "Retrying with the same client kept failing while a fresh client succeeded at the same moment.",
                "state held by the client inside the long-running process",
                "On a DNS failure, rebuild the LLM client (or restart the session process) instead of retrying the same one.")
        unexpected = sorted({e["host_repr"] for e in all_lookups if e["host"] not in google | control
                             and e["host"] not in ("localhost", "127.0.0.1")})
        if unexpected:
            add("info", "The real client looked up hosts the probes did not test", ", ".join(unexpected),
                "client endpoint selection", "Rerun with --extra-host for each of these names.")

    # ---- in-process vs fresh process, Google vs control
    inproc = [r for r in records if r.get("probe") == "getaddrinfo" and r.get("variant", "any") == "any"]
    fresh_rows = [r for r in records if r.get("probe") == "fresh_process"]
    https_rows = [r for r in records if r.get("probe") == "https_requests" and r.get("host") in google]
    g_fail, g_total = _fail_count([r for r in inproc if r.get("host") in google])
    f_fail, f_total = _fail_count([r for r in fresh_rows if r.get("host") in google])
    https_dns = [r for r in https_rows if r.get("ok") is False and r.get("error_kind") in DNS_KINDS]
    model_failed = any(not r.get("ok") for r in model_calls)
    if g_total and g_fail == 0 and f_fail == 0 and not https_dns and not model_failed:
        add("ok", "No DNS failure reproduced",
            f"{g_total} in-process lookups, {f_total} fresh-process lookups and {len(https_rows)} HTTPS requests to "
            f"Google all worked over {ctx.get('rounds', 0)} watch rounds.", "",
            "Run the watch in a second terminal WHILE the ablation runs, so the failure is caught in the act.")

    by_round: dict[int, list[dict]] = defaultdict(list)
    for r in records:
        if r.get("stage") == "watch" and r.get("iteration") is not None:
            by_round[r["iteration"]].append(r)

    def round_failed(rows, probe, hosts):
        return {r["host"] for r in rows if r.get("probe") == probe and r.get("host") in hosts and r.get("ok") is False}

    failing_rounds = {i for i, rows in by_round.items()
                      if round_failed(rows, "getaddrinfo", google) or round_failed(rows, "fresh_process", google)}
    if failing_rounds:
        with_control = {i for i in failing_rounds if round_failed(by_round[i], "getaddrinfo", control)
                        or round_failed(by_round[i], "fresh_process", control)}
        kinds = Counter(r.get("error_kind") for i in failing_rounds for r in by_round[i]
                        if r.get("probe") in ("getaddrinfo", "fresh_process") and r.get("ok") is False)
        kind_text = ", ".join(f"{k} x{n} ({KIND_MEANING.get(k, '')})" for k, n in kinds.most_common(3))
        if len(with_control) >= max(1, len(failing_rounds) // 2):
            add("problem", "Google AND non-Google names fail at the same moments",
                f"{len(with_control)}/{len(failing_rounds)} failing rounds also failed the control names "
                f"{', '.join(sorted(control))}. Errors: {kind_text}.",
                "this PC's DNS servers or the network path to them (not Google-specific)",
                "See the per-server results below; a stable network/DNS server, or pinning the Google hosts "
                "in the hosts file, works around it.")
        else:
            add("problem", "Only Google API names fail; other names keep resolving",
                f"{len(failing_rounds)} failing rounds, control names fine in "
                f"{len(failing_rounds) - len(with_control)} of them. Errors: {kind_text}.",
                "name-specific: split DNS / NRPT rule, DNS filtering of googleapis.com, or the server that answers it",
                "Pin oauth2/aiplatform hosts in the hosts file temporarily; ask IT whether googleapis.com is filtered.")
        inproc_only, fresh_only, both = 0, 0, 0
        for i in failing_rounds:
            a = round_failed(by_round[i], "getaddrinfo", google)
            b = round_failed(by_round[i], "fresh_process", google)
            inproc_only += len(a - b)
            fresh_only += len(b - a)
            both += len(a & b)
        if inproc_only and not fresh_only and not both:
            add("problem", "Only this long-running process fails; a fresh process resolves the same name at the same moment",
                f"{inproc_only} in-process failures with the fresh process succeeding alongside.",
                "inside the long-running Python process", "Restart the process / rebuild the client on DNS failure.")
        elif both:
            add("info", "Fresh processes fail at the same moments as this process",
                f"{both} host-rounds failed in both. The problem is system-wide (Windows DNS client / servers), not Python.",
                "Windows DNS client or DNS servers")

    # ---- per DNS server (direct queries, bypassing the Windows DNS client)
    raw = [r for r in records if r.get("probe") == "raw_dns" and r.get("qtype", "A") == "A"]
    stats = {}
    for address, meta in servers.items():
        rows = [r for r in raw if r.get("server") == address]
        if not rows:
            continue
        fails, total = _fail_count(rows)
        p95 = _p95([r["ms"] for r in rows if r.get("ok") and r.get("ms") is not None])
        kinds = Counter(r.get("error_kind") for r in rows if not r.get("ok"))
        stats[address] = {"fails": fails, "total": total, "p95": p95, "kinds": kinds, "kind": meta["kind"],
                          "interfaces": meta.get("interfaces", []),
                          "nx_google": any(r.get("error_kind") == "nxdomain" and r.get("host") in google for r in rows)}
    configured = {a: s for a, s in stats.items() if s["kind"] in ("configured", "manual")}
    good = [a for a, s in configured.items() if s["total"] and s["fails"] / s["total"] <= 0.02]
    bad = [a for a, s in configured.items() if s["total"] and s["fails"] / s["total"] >= 0.10]
    for address in bad:
        s = stats[address]
        kinds = ", ".join(f"{k} x{n}" for k, n in s["kinds"].most_common(3))
        add("problem", f"DNS server {address} failed {s['fails']}/{s['total']} direct queries ({kinds})",
            f"Used by: {', '.join(s['interfaces']) or 'n/a'}. "
            + (f"Other servers ({', '.join(good)}) answered reliably at the same time." if good
               else "No configured server was reliable."),
            f"DNS server {address}" + (f" on {', '.join(s['interfaces'])}" if s["interfaces"] else ""),
            "Windows sends queries to this server too; when it times out the lookup can fail. Ask IT to fix or "
            "remove it, use another network, or pin the Google hosts in the hosts file.")
    for address, s in configured.items():
        if s["nx_google"]:
            add("problem", f"DNS server {address} says a Google API name does not exist (NXDOMAIN)",
                "A healthy resolver never returns NXDOMAIN for googleapis.com names.",
                f"DNS filtering / split-DNS on {address}", "Ask IT to allow *.googleapis.com; pin the hosts meanwhile.")
        elif s["p95"] and s["p95"] > 800 and address not in bad:
            add("warning", f"DNS server {address} is slow (95th percentile {s['p95']:.0f} ms)", "",
                f"DNS server {address}", "Slow answers make Windows retry other servers and can end in a timeout.")
    public = {a: s for a, s in stats.items() if s["kind"] == "public"}
    if public:
        public_ok = [a for a, s in public.items() if s["total"] and s["fails"] / s["total"] <= 0.02]
        if public_ok and bad:
            add("problem", "Public DNS answered reliably while this PC's own DNS server(s) failed",
                f"Reliable: {', '.join(public_ok)}; failing: {', '.join(bad)}.", "this network's DNS servers")
        if not public_ok and all(s["kinds"] and set(s["kinds"]) <= {"timeout", "unreachable", "blocked"} for s in public.values()):
            add("info", "Direct queries to public DNS are blocked on this network",
                "Normal on managed networks; it does not by itself explain the failures.", "network policy")
    placeholders = [a for a, s in stats.items() if s["kind"] == "placeholder"]
    if placeholders:
        add("info", "fec0:0:0:ffff::1-3 are Windows placeholder IPv6 DNS servers",
            "They usually answer nothing; Windows only uses them when it has no other IPv6 DNS server.", "")

    # ---- Windows resolver vs Python (one-shot matrix)
    matrix = [r for r in records if r.get("stage") == "matrix"]
    for host in sorted(google):
        win = [r for r in matrix if r.get("probe") == "windows_resolve" and r.get("host") == host and r.get("variant") == "default"]
        py = [r for r in matrix if r.get("probe") == "getaddrinfo" and r.get("host") == host and r.get("variant") == "any"]
        if win and py and win[0].get("ok") and py[0].get("ok") is False:
            add("problem", f"Windows Resolve-DnsName resolved {host} but Python getaddrinfo did not",
                py[0].get("error", "")[:300], "Python/Winsock path (hosts file, IPv6 ordering, or Winsock LSP)")
        if win and py and win[0].get("ok") is False and py[0].get("ok"):
            add("info", f"Resolve-DnsName failed for {host} while Python resolved it",
                str(win[0].get("error", ""))[:200], "Windows tool only; not what the agent uses")

    # ---- IPv6
    v4_fail = [r for r in matrix if r.get("probe") == "getaddrinfo" and r.get("variant") == "ipv4" and r.get("host") in google and r.get("ok") is False]
    v6 = [r for r in matrix if r.get("probe") == "getaddrinfo" and r.get("variant") == "ipv6" and r.get("host") in google]
    v4 = [r for r in matrix if r.get("probe") == "getaddrinfo" and r.get("variant") == "ipv4" and r.get("host") in google]
    has_global_v6 = any(str(a.get("AddressFamily")) in ("IPv6", "23") and str(a.get("PrefixOrigin")) != "WellKnown"
                        and not str(a.get("IPAddress", "")).lower().startswith(("fe80", "::1"))
                        for a in section(snapshot, "ip_addresses"))
    v6_fail = [r for r in v6 if r.get("ok") is False]
    # Without a global IPv6 address Windows answers AF_INET6 lookups with WSANO_DATA: expected, not a fault.
    v6_real = [r for r in v6_fail if r.get("error_kind") != "no_data" or has_global_v6]
    if v6 and not v4_fail and v6_real:
        add("warning", "IPv6 (AAAA) lookups fail while IPv4 works",
            "; ".join(f"{r['host']}: {r.get('error_kind')}" for r in v6_real),
            "IPv6 DNS path", "Force IPv4 in Python (patch urllib3 to IPv4 only) or disable IPv6 on the adapter (IT).")
    elif v6_fail and not has_global_v6 and section(snapshot, "ip_addresses"):
        add("info", "This network is IPv4-only", "Windows returns no IPv6 answers here; that is expected.", "")
    slow_v6 = [r for r in v6 if r.get("ok") and r.get("ms", 0) > 1000]
    if slow_v6 and v4 and all(r.get("ms", 0) < 300 for r in v4 if r.get("ok")):
        add("warning", "IPv6 lookups are slow while IPv4 is fast", f"{len(slow_v6)} slow IPv6 lookups.", "IPv6 DNS path")

    # ---- latency / hangs (in-process)
    latencies = [r["ms"] for r in inproc if r.get("ok") and r.get("host") in google and r.get("ms") is not None]
    p95 = _p95(latencies)
    if p95 and p95 > 1000:
        add("warning", f"Slow lookups: 95th percentile {p95:.0f} ms for Google names",
            "Windows waits on a server that does not answer before trying the next one.", "DNS server timeouts")
    hung = [r for r in inproc if r.get("error_kind") == "hung"]
    if hung:
        add("problem", f"{len(hung)} lookups never returned within the time limit",
            "getaddrinfo blocked, which looks like a hang to the agent.", "Windows DNS client waiting on unresponsive servers")

    # ---- network changes
    changes = [r for r in records if r.get("probe") == "network_change"]
    if changes:
        change_rounds = {r["iteration"] for r in changes}
        near = {i for i in failing_rounds if any(abs(i - c) <= 2 for c in change_rounds)}
        level = "problem" if near else "info"
        add(level, f"The network configuration changed {len(changes)} time(s) during the watch",
            (f"{len(near)}/{len(failing_rounds)} failing rounds were within two rounds of a change. " if failing_rounds else "")
            + "See events.jsonl (probe=network_change) for the ipconfig diff.",
            "network changes (VPN reconnect, Wi-Fi roaming, DHCP renewal)" if near else "",
            "Use a wired/stable connection; keep VPN state constant during runs." if near else "")

    # ---- negative cache at failure time
    negative = []
    for r in records:
        if r.get("probe") == "failure_snapshot":
            for entry in r.get("cache") or []:
                if str(entry.get("status")) not in ("0", "Success", "") and any(h in str(entry.get("entry")) for h in google):
                    negative.append(entry)
    if negative:
        add("problem", "Windows cached a negative answer for a Google name",
            f"{len(negative)} cache entries with status {sorted({str(e.get('status')) for e in negative})}.",
            "Windows DNS client cache", "Run 'ipconfig /flushdns' when it happens (may need an admin prompt).")

    # ---- gRPC
    grpc_rows = {r.get("variant"): r for r in records if r.get("probe") == "grpc"}
    if grpc_rows:
        default, native = grpc_rows.get("default"), grpc_rows.get("native")
        if default and native and default.get("ok") is False and native.get("ok"):
            add("problem", "gRPC's default resolver fails but its native resolver works",
                default.get("error", "")[:300], "gRPC c-ares resolver",
                "Keep GOOGLE_VERTEX_API_TRANSPORT=rest, or set GRPC_DNS_RESOLVER=native.")
        elif all(r.get("ok") is False for r in grpc_rows.values()):
            add("warning", "All gRPC probes failed", "; ".join(f"{k}: {v.get('error', '')[:120]}" for k, v in grpc_rows.items()),
                "gRPC path (DNS, proxy or firewall)", "Use REST transport.")

    # ---- HTTPS failing although DNS works
    https_other = [r for r in https_rows if r.get("ok") is False and r.get("error_kind") not in DNS_KINDS]
    if https_other:
        kinds = Counter(r.get("error_kind") for r in https_other)
        add("warning", f"HTTPS to Google failed {len(https_other)} time(s) without a DNS error",
            f"Kinds: {dict(kinds)}. Example: {https_other[0].get('error', '')[:200]}",
            "proxy / TLS inspection / firewall rather than DNS")
    if https_dns and not g_fail:
        add("problem", "HTTPS requests hit name-resolution errors while plain lookups worked",
            https_dns[0].get("error", "")[:300], "proxy name resolution, or a different host inside the request path")

    # ---- the ablation's PowerShell probes
    ps = ctx.get("powershell") or {}
    starts = ps.get("start_seconds") or []
    legacy = [r for r in ps.get("legacy") or [] if r.get("ok") is not None]
    legacy_fail = [r for r in legacy if r.get("ok") is False]
    if legacy_fail or (starts and statistics.median(starts) > 3.5):
        timed_out = [r for r in legacy_fail if r.get("timed_out")]
        slow = {name: (snapshot.get(name) or {}).get("ms") for name in ("adapters", "dns_servers", "ip_interfaces")}
        slow_text = ", ".join(f"{k} {v / 1000:.1f}s" for k, v in slow.items() if isinstance(v, (int, float)))
        always = len(legacy_fail) == len(legacy)
        add("info", "The ablation's windows_dns / windows_network_configuration FAIL lines are not evidence of DNS failure",
            f"{len(legacy_fail)}/{len(legacy)} of its own probes failed here ({len(timed_out)} by its 4-second limit) "
            f"while every real lookup worked. PowerShell itself starts in {', '.join(f'{s:.1f}s' for s in starts)}; "
            f"the slow part is Windows' network cmdlets ({slow_text or 'n/a'})."
            + (" On this PC those lines will say FAIL every time." if always else ""),
            "the diagnostics' own 4-second PowerShell limit", "Ignore those two lines; python_dns is the meaningful check.")
    elif legacy and not legacy_fail:
        add("info", "The ablation's PowerShell probes pass here", "So earlier FAIL lines were momentary.", "")

    # ---- environment that can intercept DNS
    vpn_adapters = [a for a in section(snapshot, "adapters")
                    if str(a.get("Status")) == "Up" and re.search(VPN_ADAPTER_PATTERN, str(a.get("InterfaceDescription", "")) + " " + str(a.get("Name", "")), re.I)]
    if vpn_adapters:
        add("info", "VPN / virtual adapters are up", ", ".join(f"{a.get('Name')} ({a.get('InterfaceDescription')})" for a in vpn_adapters),
            "possible source: VPN/virtual adapters add their own DNS servers")
    agents = as_list(((snapshot.get("processes") or {}).get("data")))
    if agents:
        vpn_clients = [a for a in map(str, agents) if re.search(r"^(pangp|vpnagent|vpnui|csc_ui|forti|pulse|openvpn|wireguard|nordvpn|expressvpn)", a, re.I)]
        tunnel_note = (" VPN client service(s) are running but no VPN adapter is up: a background connect attempt, "
                       "network check or reconnect would rewrite DNS settings for a moment."
                       if vpn_clients and not vpn_adapters else "")
        add("info", "Network/security software that can intercept DNS is running", describe_agents(agents) + "." + tunnel_note,
            "possible source: VPN client or DNS filtering software")
    if section(snapshot, "nrpt"):
        add("info", "Name Resolution Policy Table (NRPT) rules are active",
            f"{len(section(snapshot, 'nrpt'))} rule(s): some names go to specific DNS servers (typical of VPN/DirectAccess).",
            "possible source: NRPT routing of names")
    doh_in_use = doh_for_servers(snapshot, ctx.get("servers", []))
    if doh_in_use:
        add("info", "A DNS server in use has a DNS-over-HTTPS template",
            "; ".join(f"{row.get('ServerAddress')} -> {row.get('DohTemplate')}" for row in doh_in_use),
            "possible source: encrypted DNS to that server (blocked HTTPS to it looks like a DNS failure)")
    hosts_google = (ctx.get("hosts_file") or {}).get("google_entries") or []
    if hosts_google:
        add("warning", "The hosts file has Google entries", "; ".join(hosts_google[:5]), "hosts file",
            "Stale pinned addresses break lookups when Google changes IPs; remove them when done.")

    findings.sort(key=lambda f: LEVEL_ORDER.get(f["level"], 9))
    return findings


# --------------------------------------------------------------------------- report

def _cell(r: dict | None, https: bool = False) -> str:
    if not r or r.get("ok") is None:
        return "-"
    if r.get("ok"):
        return f"OK {r.get('status')}" if https else f"OK {r.get('ms', 0):.0f}ms"
    return f"FAIL {r.get('error_kind', '?')}"


def render_report(ctx: dict, records: list[dict], findings: list[dict], folder: Path) -> str:
    wrap = lambda text, indent: textwrap.fill(str(text), width=100, initial_indent=indent, subsequent_indent=indent)
    config, snapshot = ctx.get("config", {}), ctx.get("snapshot", {})
    out = ["=" * 100, "DNS DEBUG REPORT", "=" * 100,
           f"Folder:   {folder}", f"Started:  {ctx.get('started')}", f"Finished: {ctx.get('finished')}",
           f"Python:   {config.get('python', {}).get('version')}  env={config.get('python', {}).get('conda_env')}  "
           f"{config.get('python', {}).get('executable')}", ""]

    problems = [f for f in findings if f["level"] == "problem"]
    out.append("VERDICT")
    if problems:
        out.append(wrap(f"Most likely source: {problems[0]['source'] or problems[0]['title']}", "  "))
        out.append(wrap(f"Because: {problems[0]['title']}", "  "))
    elif any(f["level"] == "warning" for f in findings):
        out.append("  No hard DNS failure caught; see the warnings below.")
    else:
        out.append("  No DNS failure reproduced in this run.")
    out.append("")
    out.append("FINDINGS (most important first)")
    for number, f in enumerate(findings, 1):
        out.append(wrap(f"{number}. [{f['level'].upper()}] {f['title']}", "  "))
        if f.get("detail"):
            out.append(wrap(f["detail"], "       "))
        if f.get("source"):
            out.append(wrap(f"Where it comes from: {f['source']}", "       "))
        if f.get("bandaid"):
            out.append(wrap(f"Band-aid: {f['bandaid']}", "       "))
    out.append("")

    out.append("CONFIGURATION (what the agent would use)")
    for key in ("provider", "location_repr", "transport", "model", "vertex_host", "primary_host", "config_source", "config_error"):
        if config.get(key) not in (None, ""):
            out.append(f"  {key:<16} {config.get(key)}")
    for key, desc in (config.get("effective_env") or {}).items():
        out.append(f"  env {key:<28} {desc['shown']}{'  !! ' + ', '.join(desc['flags']) if desc['flags'] else ''}")
    dotenv = config.get("dotenv") or {}
    out.append(f"  .env: exists={dotenv.get('exists')} bom={dotenv.get('bom')} crlf={dotenv.get('crlf')} "
               f"duplicates={dotenv.get('duplicate_keys')}")
    out.append(f"  proxies: {json.dumps(config.get('proxies'), default=str)}")
    out.append(f"  packages: {', '.join(f'{k}={v}' for k, v in (config.get('packages') or {}).items() if v)}")
    out.append("")

    out.append("NETWORK SNAPSHOT")
    if not snapshot:
        out.append("  (skipped or unavailable)")
    ps_info = (snapshot.get("powershell") or {}).get("data") or {}
    if ps_info:
        out.append(f"  PowerShell {ps_info.get('version')} language mode {ps_info.get('language_mode')}")
    for a in section(snapshot, "adapters"):
        if str(a.get("Status")) == "Up":
            out.append(f"  adapter UP  #{a.get('ifIndex'):<4} {a.get('Name')}  ({a.get('InterfaceDescription')})  {a.get('LinkSpeed')}")
    for r in section(snapshot, "default_routes"):
        out.append(f"  default route #{r.get('InterfaceIndex'):<4} {r.get('InterfaceAlias')} via {r.get('NextHop')} metric {r.get('RouteMetric')}")
    for s in ctx.get("servers", []):
        out.append(f"  DNS server  {s['address']:<28} {s['kind']:<11} {', '.join(s.get('interfaces', []))}")
    for label in ("nrpt", "vpn"):
        for row in section(snapshot, label):
            out.append(f"  {label}: {json.dumps(row)[:200]}")
    doh_rows = section(snapshot, "doh")
    doh_used = doh_for_servers(snapshot, ctx.get("servers", []))
    out.append(f"  DNS-over-HTTPS: {len(doh_rows)} known templates (Windows ships a built-in list); "
               f"{'in use for ' + ', '.join(str(r.get('ServerAddress')) for r in doh_used) if doh_used else 'none for the DNS servers in use'}")
    timings = {name: (snapshot.get(name) or {}).get("ms") for name in ("adapters", "dns_servers", "ip_interfaces")}
    out.append(f"  PowerShell section times (ms): {timings}")
    agents = as_list((snapshot.get("processes") or {}).get("data"))
    out.append(f"  DNS-capable network/security software running: {describe_agents(agents) or 'none matched'}")
    hosts_info = ctx.get("hosts_file") or {}
    out.append(f"  hosts file google entries: {hosts_info.get('google_entries') or 'none'}")
    for entry in section(snapshot, "dns_cache")[:10]:
        out.append(f"  cache: {entry.get('Entry')} type={entry.get('Type')} status={entry.get('Status')} "
                   f"ttl={entry.get('TimeToLive')} {entry.get('Data')}")
    registry = ctx.get("registry") or {}
    for label, values in registry.items():
        if values:
            out.append(f"  registry {label}: {json.dumps(values, default=str)[:300]}")
    out.append("")

    matrix = [r for r in records if r.get("stage") == "matrix"]
    if matrix:
        out.append("RESOLVER MATRIX (one shot; win = Windows Resolve-DnsName)")
        cols = [("getaddrinfo", "any", "py-any"), ("getaddrinfo", "ipv4", "py-v4"), ("getaddrinfo", "ipv6", "py-v6"),
                ("gethostbyname", None, "gethostbyname"), ("windows_resolve", "default", "win"),
                ("windows_resolve", "dns_only", "win-dnsonly"), ("https_requests", None, "requests"),
                ("https_httpx", None, "httpx")]
        out.append("  " + f"{'host':<40}" + "".join(f"{c[2]:<19}" for c in cols))
        for host in ctx.get("matrix_hosts", []):
            cells = []
            for probe, variant, _ in cols:
                hit = next((r for r in matrix if r.get("probe") == probe and r.get("host") == host
                            and (variant is None or r.get("variant") == variant)), None)
                cells.append(_cell(hit, https=probe.startswith("https")))
            out.append("  " + f"{host:<40}" + "".join(f"{c:<19}" for c in cells))
        out.append("")

    raw = [r for r in records if r.get("probe") == "raw_dns"]
    if raw:
        out.append("DIRECT QUERIES TO EACH DNS SERVER (bypass the Windows DNS client)")
        out.append(f"  {'server':<30}{'kind':<12}{'A fail':<10}{'AAAA fail':<11}{'p50 ms':<9}{'p95 ms':<9}errors")
        for s in ctx.get("servers", []):
            rows = [r for r in raw if r.get("server") == s["address"]]
            if not rows:
                continue
            a_f, a_t = _fail_count([r for r in rows if r.get("qtype", "A") == "A"])
            q_f, q_t = _fail_count([r for r in rows if r.get("qtype") == "AAAA"])
            ok_ms = [r["ms"] for r in rows if r.get("ok") and r.get("ms") is not None]
            p50 = f"{statistics.median(ok_ms):.0f}" if ok_ms else "-"
            p95 = f"{_p95(ok_ms):.0f}" if ok_ms else "-"
            errors = Counter(r.get("error_kind") for r in rows if not r.get("ok"))
            out.append(f"  {s['address']:<30}{s['kind']:<12}{f'{a_f}/{a_t}':<10}{f'{q_f}/{q_t}' if q_t else '-':<11}"
                       f"{p50:<9}{p95:<9}{dict(errors) if errors else ''}")
        out.append("")

    watch_rows = [r for r in records if r.get("stage") == "watch"]
    if watch_rows:
        out.append(f"WATCH ({ctx.get('rounds', 0)} rounds)")
        for probe in ("getaddrinfo", "fresh_process", "https_requests", "raw_dns"):
            rows = [r for r in watch_rows if r.get("probe") == probe]
            if rows:
                fails, total = _fail_count(rows)
                ok_ms = [r["ms"] for r in rows if r.get("ok") and r.get("ms") is not None]
                p95 = f", p95 {_p95(ok_ms):.0f} ms" if ok_ms else ""
                out.append(f"  {probe:<16} {fails}/{total} failed{p95}")
        failures = [r for r in watch_rows if r.get("ok") is False and r.get("probe") in
                    ("getaddrinfo", "fresh_process", "https_requests", "raw_dns")]
        if failures:
            out.append("  Failure timeline (first 40):")
            for r in failures[:40]:
                where = r.get("server") or r.get("host")
                out.append(f"    {r.get('ts')}  #{r.get('iteration'):<4} {r.get('probe'):<15} {where:<38} "
                           f"{r.get('error_kind')}  {str(r.get('error', ''))[:90]}")
        for change in [r for r in watch_rows if r.get("probe") == "network_change"][:10]:
            out.append(f"  network change at {change.get('ts')} (round {change.get('iteration')}):")
            for line in (change.get("diff") or [])[:12]:
                out.append(f"      {line}")
        out.append("")

    grpc_rows = [r for r in records if r.get("probe") == "grpc"]
    if grpc_rows:
        out.append("gRPC (unauthenticated empty call; reaching the server = OK)")
        for r in grpc_rows:
            out.append(f"  resolver={r.get('variant'):<8} {'OK' if r.get('ok') else 'FAIL'} code={r.get('code')} "
                       f"{r.get('ms', '')}ms {str(r.get('details') or r.get('error') or '')[:150]}")
        out.append("")

    model_rows = [r for r in records if r.get("stage") == "model"]
    if model_rows:
        out.append("TRACED MODEL CALLS")
        for r in model_rows:
            if r.get("probe") == "model_import":
                out.append(f"  import      {r.get('module')}: {'OK' if r.get('ok') else 'FAIL'} in {r.get('seconds', 0) or 0:.1f}s")
                continue
            looked = ", ".join(f"{e['host_repr']}{'' if e['ok'] else ' FAILED(' + str(e.get('error_kind')) + ')'}"
                               for e in (r.get("lookups") or [])) or "no Python lookups"
            status = "OK" if r.get("ok") else f"FAIL {r.get('error_kind')}"
            out.append(f"  {r.get('probe'):<11} {str(r.get('variant')):<20} {status:<22} {r.get('ms', 0) / 1000:.1f}s  lookups: {looked[:200]}")
            if r.get("startup") is not None:
                out.append(f"      start-up work: {summarize_startup(r.get('startup') or [])}")
            if r.get("details"):
                out.append(f"      client {r.get('client')} {r.get('details')}")
            if not r.get("ok") and r.get("error"):
                out.append(wrap(f"error: {r.get('error')[:400]}", "      "))
        out.append("")

    ps = ctx.get("powershell") or {}
    if ps:
        out.append("POWERSHELL / ABLATION PROBES")
        out.append(f"  cold start seconds: {ps.get('start_seconds')}  (the ablation's probes allow 4s)")
        for r in ps.get("legacy") or []:
            out.append(f"  round {r.get('round')} {r.get('check')}@{r.get('host')}: {r.get('outcome', r.get('skipped'))} "
                       f"in {r.get('seconds')}s {r.get('error') or ''}")
        out.append("")

    out.append("BAND-AID MENU (pick the one that matches the finding above)")
    for line in [
        "a) Fresh process / fresh client on DNS failure: Part 2 (a new process) worked in the failed run.",
        "b) Pin the Google hosts in C:\\Windows\\System32\\drivers\\etc\\hosts (admin) using addresses this report "
        "shows as working. Temporary only: Google rotates addresses; remove the lines afterwards.",
        "c) 'ipconfig /flushdns' if a negative cache entry was found.",
        "d) Different network path: wired instead of Wi-Fi, VPN off (or always on) for the whole run.",
        "e) Keep GOOGLE_VERTEX_API_TRANSPORT=rest; use GRPC_DNS_RESOLVER=native if gRPC is required.",
        "f) Longer retry backoff in the ablation (--max-retries / backoff) to ride out short outages.",
    ]:
        out.append(wrap(line, "  "))
    out.append("")
    out.append(f"Raw data: {folder / 'events.jsonl'} and {folder / 'snapshot.json'}")
    return "\n".join(out)


# --------------------------------------------------------------------------- main

def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Read-only DNS debugger for the Google endpoints the agent uses (no robot, no settings changes).")
    parser.add_argument("--minutes", type=float, default=10.0, help="Watch duration in minutes (0 skips the watch). Default 10.")
    parser.add_argument("--interval", type=float, default=10.0, help="Seconds between watch rounds. Default 10.")
    parser.add_argument("--quick", action="store_true", help="Smoke test: 1-minute watch every 5 s.")
    parser.add_argument("--model-call", type=int, default=0, metavar="N",
                        help="Also send N tiny 'Reply OK' prompts through the agent's own LLM client, DNS-traced.")
    parser.add_argument("--model-interval", type=float, default=15.0, help="Seconds between traced model calls.")
    parser.add_argument("--public-dns", action="store_true",
                        help="Also query 8.8.8.8 and 1.1.1.1 directly (may be blocked or flagged on managed networks).")
    parser.add_argument("--dns-server", action="append", help="Extra DNS server IP to query directly (repeatable).")
    parser.add_argument("--extra-host", action="append", help="Extra hostname to test (repeatable).")
    parser.add_argument("--location", help="Override GOOGLE_CLOUD_LOCATION for the Vertex host.")
    parser.add_argument("--skip-windows", action="store_true", help="Skip PowerShell/registry sections.")
    parser.add_argument("--skip-grpc", action="store_true", help="Skip the gRPC resolver probes.")
    parser.add_argument("--output", help="Output folder (default runs/dns_debug/<timestamp>).")
    args = parser.parse_args(argv)
    if args.quick:
        args.minutes, args.interval = 1.0, 5.0
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    folder = Path(args.output) if args.output else ROOT / "runs" / "dns_debug" / datetime.now().strftime("%Y%m%d_%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    rec = Recorder(folder)
    ctx: dict = {"started": now_iso(), "control_hosts": list(CONTROL_HOSTS)}
    print("DNS debug - read-only, no robot, no settings changes." + (
        f" Sends {args.model_call} tiny model request(s)." if args.model_call else " No model requests."))
    print(f"Output: {folder}\n")

    print("[1/6] Configuration")
    config = ctx["config"] = collect_config(args)
    primary = config["primary_host"]
    ctx["primary_host"] = primary
    extra = [h.strip() for h in (args.extra_host or []) if h.strip()]
    ctx["google_hosts"] = list(dict.fromkeys([OAUTH_HOST, config["vertex_host"], GLOBAL_VERTEX_HOST, GEMINI_API_HOST, primary] + extra))
    ctx["watch_google_hosts"] = list(dict.fromkeys([OAUTH_HOST, primary] + extra))
    ctx["matrix_hosts"] = ctx["google_hosts"] + CONTROL_HOSTS
    print(f"  provider={config['provider']} location={config['location_repr']} transport={config['transport']} "
          f"model={config['model']!r}")
    print(f"  agent host: {primary}   proxies: {config['proxies'].get('requests_for_vertex_url') or 'none'}")

    print("[2/6] Windows network snapshot")
    snapshot: dict = {}
    ipconfig_text = ipconfig_all()
    if IS_WINDOWS and not args.skip_windows:
        result = run_powershell(SNAPSHOT_PS, 120, {"DNSDBG_AGENT_PATTERN": INTERCEPTOR_PATTERN})
        if result.get("ok") and isinstance(result.get("data"), dict):
            snapshot = result["data"]
            print(f"  PowerShell snapshot took {result['seconds']}s")
        else:
            print(f"  PowerShell snapshot failed: {result.get('error')} {result.get('stderr', '')[:200]}")
            rec.add(stage="snapshot", probe="powershell_snapshot", ok=False, error=result.get("error"), stderr=result.get("stderr"))
        ctx["registry"] = read_registry()
        ctx["hosts_file"] = hosts_file_entries()
    ctx["snapshot"] = snapshot
    ctx["servers"] = discover_servers(snapshot, ipconfig_text, args)
    for a in section(snapshot, "adapters"):
        if str(a.get("Status")) == "Up":
            print(f"  adapter up: {a.get('Name')} ({a.get('InterfaceDescription')})")
    for s in ctx["servers"]:
        print(f"  DNS server: {s['address']} [{s['kind']}] {', '.join(s.get('interfaces', []))}")
    if not ctx["servers"]:
        print("  No DNS servers found; pass --dns-server <ip> to test one directly.")

    print("[3/6] Resolver matrix (each path once per host)")
    for host in ctx["matrix_hosts"]:
        jobs: dict = {("getaddrinfo", "any"): (probe_getaddrinfo, (host, socket.AF_UNSPEC)),
                      ("getaddrinfo", "ipv4"): (probe_getaddrinfo, (host, socket.AF_INET)),
                      ("getaddrinfo", "ipv6"): (probe_getaddrinfo, (host, socket.AF_INET6)),
                      ("gethostbyname", None): (probe_gethostbyname, (host,)),
                      ("https_requests", None): (probe_https_requests, (host,)),
                      ("https_httpx", None): (probe_https_httpx, (host,))}
        for server in ctx["servers"]:
            for qtype in ("A", "AAAA"):
                jobs[("raw_dns", (server["address"], qtype))] = (raw_query, (server["address"], host, qtype, 2.0))
        results = run_parallel(jobs, 30)
        line = []
        for (probe, variant), value in results.items():
            if probe == "raw_dns":
                rec.add(stage="matrix", probe="raw_dns", host=host, **value)
            else:
                rec.add(stage="matrix", probe=probe, variant=variant, host=host, **value)
        any_v = results[("getaddrinfo", "any")]
        line.append(f"python {_cell(any_v)}")
        line.append(f"https {_cell(results[('https_requests', None)], https=True)}")
        real = {s["address"] for s in ctx["servers"] if s["kind"] != "placeholder"}
        raw_ok = sum(1 for (p, v), r in results.items() if p == "raw_dns" and v[1] == "A" and v[0] in real and r.get("ok"))
        line.append(f"dns-servers {raw_ok}/{len(real)}")
        print(f"  {host:<40} " + "  ".join(line))
    if IS_WINDOWS and not args.skip_windows:
        targets = [s["address"] for s in ctx["servers"] if s["kind"] in ("configured", "manual")]
        win = windows_resolve(ctx["matrix_hosts"], targets)
        if win.get("ok"):
            for r in win["results"]:
                variant = r.get("mode") if r.get("mode") != "server" else f"server:{r.get('server')}"
                rec.add(stage="matrix", probe="windows_resolve", variant=variant, host=r.get("host"), ok=r.get("ok"),
                        ms=r.get("ms"), addresses=r.get("addresses"), error=r.get("error"), code=r.get("code"),
                        error_kind=None if r.get("ok") else ("timeout" if "timeout" in str(r.get("error", "")).lower()
                                                            else "nxdomain" if str(r.get("code")) == "9003" else "dns"))
            win_fail = [r for r in win["results"] if not r.get("ok")]
            print(f"  Windows Resolve-DnsName: {len(win['results']) - len(win_fail)}/{len(win['results'])} OK in {win['seconds']}s")
        else:
            print(f"  Windows Resolve-DnsName batch failed: {win.get('error')}")
        print("  Timing PowerShell start-up and re-running the ablation's own Windows probes...")
        ctx["powershell"] = {"start_seconds": time_powershell_start(), "legacy": legacy_ablation_probes(config["vertex_host"])}
        for r in ctx["powershell"]["legacy"]:
            rec.add(stage="matrix", probe="ablation_powershell_probe", **r)
        print(f"  PowerShell cold start: {ctx['powershell']['start_seconds']} s (ablation limit 4 s)")
    if not args.skip_grpc:
        try:
            import grpc  # noqa: F401
            has_grpc = True
        except ImportError:
            has_grpc = False
        if has_grpc:
            target = config["vertex_host"]
            default_label = os.environ.get("GRPC_DNS_RESOLVER") or "default"
            for variant, resolver in (("default", None), ("native", "native"), ("ares", "ares")):
                value = probe_grpc(target, resolver)
                rec.add(stage="matrix", probe="grpc", variant=variant, host=target,
                        resolver_env=resolver or default_label, **value)
                print(f"  gRPC resolver={variant:<8} {'OK' if value.get('ok') else 'FAIL'} {value.get('code', '')} "
                      f"{str(value.get('details') or value.get('error') or '')[:100]}")
        else:
            print("  gRPC not installed; skipped.")

    print("[4/6] Watch")
    ctx["rounds"] = watch(rec, ctx, args.minutes, args.interval) if args.minutes > 0 else 0

    print("[5/6] Traced model call")
    if args.model_call > 0:
        model_stage(rec, args.model_call, args.model_interval, 60.0)
    else:
        print("  skipped (add --model-call 3 to trace the agent's real client)")

    print("[6/6] Report")
    ctx["finished"] = now_iso()
    findings = analyze(rec.records, ctx)
    report = render_report(ctx, rec.records, findings, folder)
    (folder / "report.txt").write_text(report, encoding="utf-8")
    (folder / "snapshot.json").write_text(json.dumps(redact({k: v for k, v in ctx.items()}), indent=2, default=str),
                                          encoding="utf-8")
    (folder / "findings.json").write_text(json.dumps(findings, indent=2, default=str), encoding="utf-8")
    rec.close()
    print()
    print(report)
    print(f"\nSaved: {folder / 'report.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
