"""What the sample did inside the VM, from the guest monitor's log.

The log is read from the clone's disk after the hard stop, through libguestfs:
its filesystem driver runs in a throwaway appliance VM, so a hostile
filesystem is not parsed by this host's kernel. The contents were written on a
machine the sample controlled, so they are untrusted text: capped, validated,
and never used as a path or a command.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field

TRACE_PATH = "/PalestrIX/trace.bin"
MAX_BYTES = 4 * 1024 * 1024
MAX_EVENTS = 300

# (pattern on the command line, technique, points, what it means)
COMMANDS = [
    (r"vssadmin(\.exe)?\"?\s+delete|wmic.+shadowcopy.+delete|bcdedit.+recoveryenabled\s+no", "T1490", 40, "deletes backups or disables recovery"),
    (r"\breg(\.exe)?\"?\s+save\s+hklm\\(sam|system|security)|lsass|sekurlsa", "T1003", 40, "reaches for stored credentials"),
    (r"set-mppreference|add-mppreference|\bnetsh\b.+firewall.+(off|disable)", "T1562", 30, "weakens the system's defences"),
    (r"\bschtasks(\.exe)?\"?\s+/create", "T1053.005", 25, "creates a scheduled task"),
    (r"\bsc(\.exe)?\"?\s+create|new-service", "T1543.003", 25, "installs a service"),
    (r"\breg(\.exe)?\"?\s+add\b.+\\run(once)?\b", "T1547.001", 25, "adds itself to startup"),
    (r"certutil.+-(urlcache|decode)|bitsadmin.+/transfer|\bmshta\b|regsvr32.+scrobj", "T1218", 25, "abuses a built-in Windows tool"),
    (r"-e(nc|ncodedcommand)?\s+[a-z0-9+/=]{40,}", "T1027", 20, "runs an encoded command"),
    (r"\b(whoami|systeminfo|ipconfig|nltest|net1?(\.exe)?\"?\s+(user|group|view|localgroup))\b", "T1082", 10, "looks around the system"),
]
IMAGES = {
    "powershell.exe": "T1059.001",
    "pwsh.exe": "T1059.001",
    "cmd.exe": "T1059.003",
    "wscript.exe": "T1059.005",
    "cscript.exe": "T1059.005",
    "mshta.exe": "T1218.005",
    "rundll32.exe": "T1218.011",
    "regsvr32.exe": "T1218.010",
}
PERSIST = {
    "runkey": ("T1547.001", "registry startup entry"),
    "service": ("T1543.003", "new service"),
    "task": ("T1053.005", "new scheduled task"),
}
EXECUTABLE = re.compile(r"\.(exe|dll|scr|sys|ps1|vbs|js|bat|cmd|hta|msi|jar)$", re.I)
RANSOM = re.compile(r"\.(locked|encrypted|crypt|enc|crypted)$", re.I)


@dataclass
class GuestFacts:
    monitored: bool = False  # the monitor ran, so Windows signed in
    started: bool = False  # the sample was launched
    network_ready: bool = False
    error: str = ""
    seconds: float = 0.0  # how long the monitor kept watching
    processes: int = 0
    score: int = 0
    mitre: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def read_trace(disk: str) -> bytes:
    """The raw log from a stopped VM's disk; empty when there is none."""
    proc = subprocess.run(
        ["virt-cat", "--format=raw", "-a", disk, TRACE_PATH], capture_output=True, timeout=120
    )
    return proc.stdout[:MAX_BYTES] if proc.returncode == 0 else b""


def _records(raw: bytes) -> list[dict]:
    out = []
    # The preallocated file is padded, and a power cut can leave half a line.
    for line in raw.replace(b"\x00", b" ").splitlines():
        line = line.strip()
        if not line.startswith(b"{"):
            continue
        try:
            row = json.loads(line.decode("utf-8", "replace"))
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict) and isinstance(row.get("k"), str):
            out.append(row)
    return out


def _text(row: dict, key: str, limit: int = 400) -> str:
    return "".join(c if c.isprintable() else " " for c in str(row.get(key) or ""))[:limit]


def _number(row: dict, key: str) -> float:
    value = row.get(key)
    return max(0.0, float(value)) if isinstance(value, (int, float)) and value == value else 0.0


def parse(raw: bytes) -> tuple[GuestFacts, list[dict]]:
    facts = GuestFacts()
    events: list[dict] = []
    scored: dict[str, tuple[int, str]] = {}  # each technique counts once
    dropped = renamed = 0

    def note(category: str, level: str, msg: str, **data) -> None:
        if len(events) < MAX_EVENTS:
            events.append({"category": category, "level": level, "msg": msg[:400], "data": data})

    def finding(technique: str, points: int, reason: str) -> None:
        if points > scored.get(technique, (-1, ""))[0]:
            scored[technique] = (points, reason)

    for row in _records(raw):
        kind, at = row["k"], _number(row, "t")
        facts.seconds = max(facts.seconds, at)
        if kind == "monitor":
            facts.monitored = True
        elif kind == "network":
            facts.network_ready = row.get("ready") is True
        elif kind == "sample":
            facts.started = row.get("started") is True
            facts.error = _text(row, "error", 200)
        elif kind == "process":
            facts.processes += 1
            image, cmd = _text(row, "image", 100), _text(row, "cmd", 1500)
            technique, level = IMAGES.get(image.lower()), "info"
            if technique and facts.processes > 1:  # the first is how we started it
                finding(technique, 5, f"started {image}")
            for pattern, tech, points, meaning in COMMANDS:
                if re.search(pattern, cmd, re.I):
                    level = "alert"
                    finding(tech, points, meaning)
            note("process", level, f"{image} started: {cmd or _text(row, 'path')}", at=at, image=image,
                 pid=int(_number(row, "pid")), ppid=int(_number(row, "ppid")), path=_text(row, "path"), cmd=cmd)
        elif kind == "file":
            path, op = _text(row, "path"), _text(row, "op", 20).lower()
            renamed += op == "renamed" and bool(RANSOM.search(path))
            program = op == "created" and bool(EXECUTABLE.search(path))
            dropped += program
            note("file", "warn" if program else "info", f"{op} {path}", path=path, op=op, at=at)
        elif kind == "persist":
            technique, label = PERSIST.get(_text(row, "type", 20), ("T1547", "startup change"))
            finding(technique, 25, f"persists through a {label}")
            where, value = _text(row, "where"), _text(row, "value")
            note("file", "alert", f"{label}: {where}" + (f" = {value}" if value else ""), where=where, value=value, at=at)

    if dropped:
        finding("T1105", 10, f"dropped {dropped} program or script file(s)")
    if renamed >= 10:
        finding("T1486", 60, f"renamed {renamed} files the way ransomware does")
    facts.score = sum(points for points, _ in scored.values())
    facts.mitre = sorted(scored)
    facts.reasons = [reason for _, reason in sorted(scored.values(), reverse=True)]

    if not facts.monitored:
        headline = ("alert", "the sample did NOT run: Windows never reached its desktop, so this run says nothing about the sample")
    elif not facts.started:
        headline = ("alert", "the sample did NOT run: Windows could not open it" + (f" ({facts.error})" if facts.error else ""))
    else:
        headline = ("ok", f"the sample ran and was watched for {facts.seconds:.0f}s inside the VM")
    events.insert(0, {"category": "system", "level": headline[0], "msg": headline[1], "data": {}})
    return facts, events
