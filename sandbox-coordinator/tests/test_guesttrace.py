"""What the guest monitor's log turns into. The sample trace is from a real run
of a harmless test script on the Windows template."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from coordinator import guesttrace, vm  # noqa: E402
from coordinator.domains import looks_like_domain  # noqa: E402
from coordinator.payload import runnable_name  # noqa: E402
from coordinator.pcapparse import NetFacts, is_plumbing, is_windows_name  # noqa: E402
from coordinator.verdict import assess  # noqa: E402

TEMP = r"C:\Users\analyst\AppData\Local\Temp"
RUN = [
    {"k": "monitor", "t": 0.1, "user": "analyst", "version": 1},
    {"k": "network", "t": 15.0, "ready": True},
    {"k": "sample", "t": 16.7, "name": "payload.ps1", "started": True, "pid": 3120, "error": ""},
]
BEHAVIOUR = [
    {"k": "process", "t": 17.5, "pid": 3120, "ppid": 5488, "image": "powershell.exe", "cmd": "powershell.exe -File payload.ps1"},
    {"k": "file", "t": 19.2, "op": "Created", "path": TEMP + r"\dropped.exe"},
    {"k": "process", "t": 20.0, "pid": 984, "ppid": 6640, "image": "schtasks.exe", "cmd": "schtasks  /create /tn PlxCheck /tr notepad.exe /sc daily /f"},
    {"k": "persist", "t": 21.0, "type": "runkey", "where": r"HKCU:\Software\...\Run\PlxCheck", "value": TEMP + r"\dropped.exe"},
    {"k": "alive", "t": 163.0, "others": 9},
]


def _raw(rows, tail=b""):
    return b"".join(json.dumps(r).encode() + b"\n" for r in rows) + tail + b" " * 5000


def _assess(facts):
    return assess({"packed": False, "eicar": False}, NetFacts(packets=5), facts.started,
                  extra_score=facts.score, extra_mitre=tuple(facts.mitre), extra_reasons=tuple(facts.reasons))


def test_behaviour_becomes_events_techniques_and_a_verdict():
    facts, events = guesttrace.parse(_raw(RUN + BEHAVIOUR, tail=b'{"k":"process","cm'))  # cut off by the power-off
    assert facts.started and facts.network_ready and facts.seconds == 163
    assert facts.mitre == ["T1053.005", "T1105", "T1547.001"]
    assert events[0]["level"] == "ok" and "watched for 163s" in events[0]["msg"]
    assert [e["category"] for e in events[1:]] == ["process", "file", "process", "file"]
    out = _assess(facts)
    assert out["verdict"] == "malicious" and "startup" in out["summary"]


def test_a_harmless_program_is_not_accused():
    quiet = [{"k": "process", "t": 17.5, "pid": 1, "ppid": 2, "image": "notepad.exe", "cmd": "notepad.exe"}]
    out = _assess(guesttrace.parse(_raw(RUN + quiet))[0])
    assert (out["verdict"], out["score"], out["mitre"]) == ("unknown", 0, [])
    assert "ran and did nothing" in out["summary"]


@pytest.mark.parametrize("rows,why", [
    ([], "never reached its desktop"),  # an expired password looked like this for weeks
    (RUN[:2], "could not open it"),
    (RUN[:2] + [{"k": "sample", "started": False, "error": "no application is associated"}], "no application is associated"),
])
def test_a_sample_that_never_ran_is_said_to_have_not_run(rows, why):
    facts, events = guesttrace.parse(_raw(rows))
    assert not facts.started and events[0]["level"] == "alert" and why in events[0]["msg"]
    out = _assess(facts)
    assert out["verdict"] == "unknown" and out["summary"].startswith("the sample did not run")


def test_a_hostile_log_cannot_break_or_flood_the_report():
    junk = [{"k": "process", "t": "NaN", "pid": "x", "image": ["a"], "cmd": "A" * 9999 + "\x1b[2J"}, {"k": 5}, [1], "x"]
    raw = _raw(RUN + junk) + b"[" * 100_000 + b"\n" + _raw([{"k": "file", "op": "Created", "path": f"C:\\{i}"} for i in range(2000)])
    facts, events = guesttrace.parse(raw)
    assert facts.started and len(events) <= guesttrace.MAX_EVENTS + 1
    assert all("\x1b" not in e["msg"] and len(e["msg"]) <= 400 for e in events)


def test_file_and_class_names_are_not_domains():
    for name in ("notepad.exe", "plxcheck.txt", "Net.Sockets.TcpClient", "kernel32.dll", "module.py", "1.2.3.4"):
        assert not looks_like_domain(name), name
    for name in ("evil.example", "c2.bad-host.ru", "update.service.top", "a.b.co.uk"):
        assert looks_like_domain(name), name


def test_windows_and_plumbing_are_told_apart_from_the_sample():
    assert is_windows_name("www.msftconnecttest.com") and not is_windows_name("notmicrosoft.com")
    assert is_plumbing("10.66.6.53") and not is_plumbing("203.0.113.10")


def test_samples_without_an_extension_get_one_windows_can_open():
    assert runnable_name("a1b2c3", b"MZ\x90") == "a1b2c3.exe"
    assert runnable_name("sample.bin", b"%PDF-1.7") == "sample.bin.pdf"
    assert runnable_name("invoice.js", b"MZ") == "invoice.js"


def test_destroy_stops_a_running_clone_first(monkeypatch):
    calls = []
    monkeypatch.setattr(vm, "_qm", lambda *a, **k: calls.append(a[0]) or "")
    vm.destroy(9000)
    assert calls == ["stop", "destroy"]
