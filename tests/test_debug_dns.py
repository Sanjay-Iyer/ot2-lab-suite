"""Offline tests for scripts/maintenance/debug_dns.py (no network, no PowerShell)."""
from __future__ import annotations

import importlib.util
import socket
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("debug_dns", REPO / "scripts" / "maintenance" / "debug_dns.py")
dns = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dns)

GOOGLE = ["oauth2.googleapis.com", "us-central1-aiplatform.googleapis.com"]
CONTROL = ["www.google.com", "www.microsoft.com"]


def response_for(query: bytes, flags: int, answers: bytes, count: int) -> bytes:
    header = struct.pack(">HHHHHH", struct.unpack(">H", query[:2])[0], flags, 1, count, 0, 0)
    return header + query[12:] + answers


def test_query_and_response_round_trip_with_compression():
    query = dns.build_query("oauth2.googleapis.com", 1, 0x1234)
    a_record = b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, 300, 4) + socket.inet_aton("142.250.1.10")
    parsed = dns.parse_response(response_for(query, 0x8180, a_record, 1), 0x1234)
    assert parsed["rcode"] == "NOERROR"
    assert parsed["answers"] == [{"name": "oauth2.googleapis.com", "type": "A", "ttl": 300, "value": "142.250.1.10"}]


def test_nxdomain_and_wrong_transaction_id():
    query = dns.build_query("example.invalid", 1, 7)
    reply = response_for(query, 0x8183, b"", 0)
    assert dns.parse_response(reply, 7)["rcode"] == "NXDOMAIN"
    with pytest.raises(ValueError):
        dns.parse_response(reply, 8)


def test_build_query_rejects_non_ascii_and_empty_labels():
    with pytest.raises(UnicodeError):
        dns.build_query("us-central1 -aiplatform.googleapis.com", 1, 1)
    with pytest.raises(ValueError):
        dns.build_query("bad..name", 1, 1)


def test_error_classification():
    assert dns.gai_kind(11001) == "host_not_found"
    assert dns.gai_kind(11002) == "try_again"
    assert dns.classify_text("NameResolutionError: Failed to resolve 'x' ([Errno 11001] getaddrinfo failed)") == "host_not_found"
    assert dns.classify_text("UNAVAILABLE: DNS resolution failed for x:443: C-ares status is not ARES_SUCCESS") == "dns"
    assert dns.classify_text("ProxyError('Unable to connect to proxy')") == "proxy"
    try:
        try:
            raise socket.gaierror(11002, "getaddrinfo failed")
        except socket.gaierror as inner:
            raise ConnectionError("wrapped") from inner
    except ConnectionError as outer:
        kind, text = dns.classify_exception(outer)
    assert kind == "try_again" and "gaierror" in text


def test_redact_removes_keys_tokens_and_proxy_passwords():
    text = "key AIza" + "x" * 30 + " Bearer ya29.abc http://user:pw@proxy.corp:8080"
    cleaned = dns.redact(text)
    assert "AIza" not in cleaned and "ya29" not in cleaned and "user:pw" not in cleaned


def test_servers_from_ipconfig_and_discovery():
    text = ("   DNS Servers . . . . . . . . . . . : 10.0.0.2\n"
            "                                       10.0.0.3\n"
            "   NetBIOS over Tcpip. . . . . . . . : Enabled\n")
    assert dns.servers_from_ipconfig(text) == ["10.0.0.2", "10.0.0.3"]
    snapshot = {
        "ip_interfaces": {"ok": True, "data": [{"InterfaceIndex": "12"}]},
        "dns_servers": {"ok": True, "data": [
            {"InterfaceAlias": "Wi-Fi", "InterfaceIndex": "12", "ServerAddresses": ["10.0.0.2", "fe80::1"]},
            {"InterfaceAlias": "Loopback", "InterfaceIndex": "1", "ServerAddresses": ["fec0:0:0:ffff::1"]},
            {"InterfaceAlias": "Wi-Fi", "InterfaceIndex": "12", "ServerAddresses": ["fec0:0:0:ffff::1"]}]},
    }
    args = SimpleNamespace(dns_server=None, public_dns=False)
    found = {s["address"]: s["kind"] for s in dns.discover_servers(snapshot, "", args)}
    assert found == {"10.0.0.2": "configured", "fe80::1%12": "configured", "fec0:0:0:ffff::1": "placeholder"}


def ctx(**extra):
    base = {"google_hosts": GOOGLE, "control_hosts": CONTROL, "config": {"location": "us-central1"},
            "snapshot": {}, "servers": [], "rounds": 3}
    base.update(extra)
    return base


def watch_round(i, failing=(), fresh_failing=(), control_failing=()):
    rows = []
    for host in GOOGLE + CONTROL:
        bad = host in failing or host in control_failing
        rows.append({"stage": "watch", "probe": "getaddrinfo", "variant": "any", "iteration": i, "host": host,
                     "ok": not bad, "ms": 5, **({"error_kind": "host_not_found"} if bad else {})})
        bad_fresh = host in fresh_failing
        rows.append({"stage": "watch", "probe": "fresh_process", "iteration": i, "host": host, "ok": not bad_fresh,
                     "ms": 5, **({"error_kind": "host_not_found"} if bad_fresh else {})})
    return rows


def titles(findings):
    return [f["title"] for f in findings]


def test_clean_run_reports_not_reproduced():
    records = [r for i in (1, 2, 3) for r in watch_round(i)]
    found = dns.analyze(records, ctx())
    assert any("No DNS failure reproduced" in t for t in titles(found))
    assert not [f for f in found if f["level"] == "problem"]


def test_only_long_running_process_fails():
    records = watch_round(1) + watch_round(2, failing=[GOOGLE[1]]) + watch_round(3, failing=[GOOGLE[1]])
    found = dns.analyze(records, ctx())
    assert any("Only this long-running process fails" in t for t in titles(found))
    assert any("Only Google API names fail" in t for t in titles(found))


def test_system_wide_failure_with_control_names():
    records = watch_round(1, failing=GOOGLE, fresh_failing=GOOGLE, control_failing=CONTROL)
    found = dns.analyze(records, ctx())
    assert any("Google AND non-Google names fail" in t for t in titles(found))
    assert any("Fresh processes fail at the same moments" in t for t in titles(found))


def test_one_bad_dns_server_is_named():
    servers = [{"address": "10.0.0.2", "kind": "configured", "interfaces": ["Wi-Fi"]},
               {"address": "10.0.0.3", "kind": "configured", "interfaces": ["Wi-Fi"]}]
    records = []
    for i in range(10):
        records.append({"stage": "watch", "probe": "raw_dns", "server": "10.0.0.2", "qtype": "A", "host": GOOGLE[1],
                        "iteration": i, "ok": True, "ms": 20})
        bad = i % 2 == 0
        records.append({"stage": "watch", "probe": "raw_dns", "server": "10.0.0.3", "qtype": "A", "host": GOOGLE[1],
                        "iteration": i, "ok": not bad, "ms": 20, **({"error_kind": "timeout"} if bad else {})})
    found = dns.analyze(records, ctx(servers=servers))
    problems = [f for f in found if f["level"] == "problem"]
    assert problems and problems[0]["title"].startswith("DNS server 10.0.0.3 failed 5/10")


def test_model_dns_error_without_python_lookup_failure_points_outside_python():
    records = [{"stage": "model", "probe": "model_call", "variant": "same_client", "call": 1, "ok": False,
                "error_kind": "dns", "error": "UNAVAILABLE: DNS resolution failed",
                "lookups": [{"host": GOOGLE[0], "host_repr": repr(GOOGLE[0]), "ok": True}]}]
    found = dns.analyze(records, ctx())
    assert any("no Python lookup failed" in t for t in titles(found))


def test_provider_503_is_not_blamed_on_the_client_or_dns():
    assert dns.classify_text("ServerError: 503 UNAVAILABLE. This model is currently experiencing high demand") == "provider_unavailable"
    records = [{"stage": "model", "probe": "model_call", "variant": "same_client", "call": 1, "ok": False,
                "error_kind": "provider_unavailable", "error": "503 UNAVAILABLE", "lookups": []},
               {"stage": "model", "probe": "model_call", "variant": "fresh_client", "call": 1, "ok": True, "lookups": []}]
    found = dns.analyze(records, ctx())
    assert not any("stuck to the client" in t for t in titles(found))
    assert any("not with a DNS error (provider_unavailable)" in t for t in titles(found))


def test_bad_location_value_is_a_problem():
    found = dns.analyze([], ctx(config={"location": "us-central1 ", "vertex_host": "us-central1 -aiplatform.googleapis.com"}))
    assert found[0]["level"] == "problem" and "GOOGLE_CLOUD_LOCATION" in found[0]["title"]


def test_ipv6_no_data_on_ipv4_only_network_is_not_a_warning():
    records = []
    for host in GOOGLE:
        records.append({"stage": "matrix", "probe": "getaddrinfo", "variant": "ipv4", "host": host, "ok": True, "ms": 3})
        records.append({"stage": "matrix", "probe": "getaddrinfo", "variant": "ipv6", "host": host, "ok": False,
                        "ms": 3, "error_kind": "no_data"})
    snapshot = {"ip_addresses": {"ok": True, "data": [{"AddressFamily": "IPv6", "IPAddress": "fe80::1%3", "PrefixOrigin": "WellKnown"}]}}
    found = dns.analyze(records, ctx(snapshot=snapshot))
    assert not any("IPv6 (AAAA) lookups fail" in t for t in titles(found))
    assert any("IPv4-only" in t for t in titles(found))


def test_interceptor_pattern_matches_whole_names_only():
    import re
    assert re.search(dns.INTERCEPTOR_PATTERN, "CodeSetup-stable-661626d0e72f", re.I) is None
    for name in ("PanGPS", "PanGPA", "vpnagent", "ZSATunnel", "ekrn"):
        assert re.search(dns.INTERCEPTOR_PATTERN, name, re.I), name
    assert "GlobalProtect" in dns.describe_agents(["PanGPS"]) and "AnyConnect" in dns.describe_agents(["vpnagent"])


def test_slow_first_answer_is_reported_as_not_dns():
    records = [{"stage": "model", "probe": "model_import", "ok": True, "seconds": 5.0},
               {"stage": "model", "probe": "model_init", "variant": "init", "ok": True, "ms": 80000,
                "startup": [{"label": "init", "kind": "gcloud project lookup", "seconds": 70.0},
                            {"label": "init", "kind": "google.auth.default", "seconds": 72.0}], "lookups": []},
               {"stage": "model", "probe": "model_call", "variant": "same_client", "call": 1, "ok": True, "ms": 20000,
                "startup": [], "lookups": [{"host": GOOGLE[0], "host_repr": repr(GOOGLE[0]), "ok": True, "ms": 40}]}]
    found = [f for f in dns.analyze(records, ctx()) if "first model answer" in f["title"]]
    assert found and "gcloud" in found[0]["bandaid"]
    assert "gcloud project lookup x1 = 70.0s" in dns.summarize_startup(records[1]["startup"])


def test_report_renders_from_synthetic_data(tmp_path):
    records = watch_round(1) + watch_round(2, failing=[GOOGLE[0]])
    context = ctx(matrix_hosts=GOOGLE + CONTROL, started="s", finished="f")
    report = dns.render_report(context, records, dns.analyze(records, context), tmp_path)
    assert "VERDICT" in report and "WATCH" in report and "Failure timeline" in report
