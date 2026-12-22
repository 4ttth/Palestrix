"""M5: the Proxmox calls lab authoring needs (docs/roadmap-authoring-and-courses.md),
each against an httpx.MockTransport so no test needs a real cluster."""

import base64
import gzip
import random
import re
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from palestrix.orchestration.proxmox import AGENT_CHUNK, AGENT_OUTPUT_CAP, ProxmoxError, ProxmoxProvider, parse_ausearch
from palestrix.providers import MissingPrivilege

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "ausearch-raw.txt"


class Cluster:
    """A scripted PVE node: records every request, answers the authoring routes."""

    def __init__(self, exec_status=None, perms=None):
        self.requests: list[tuple[str, str, dict]] = []
        self.exec_status = list(exec_status or [])
        self.perms = perms

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api2/json")
        form = parse_qs(request.content.decode()) if request.content else {}
        self.requests.append((request.method, path, form))
        ok = lambda data: httpx.Response(200, json={"data": data})  # noqa: E731
        if "/tasks/" in path and path.endswith("/status"):
            return ok({"status": "stopped", "exitstatus": "OK"})
        if path == "/nodes/pve/qemu":
            return ok([{"vmid": 8101, "name": "author-lab-7", "template": 0}])
        if path.endswith("/agent/exec") and request.method == "POST":
            return ok({"pid": 4242})
        if path.endswith("/agent/exec-status"):
            return ok(self.exec_status.pop(0) if self.exec_status else {"exited": 1, "exitcode": 0})
        if path == "/access/permissions":
            if self.perms is None:
                return httpx.Response(403, json={"errors": "nope"})
            return ok(self.perms)
        if path == "/version":
            return ok({"version": "9.1.1"})
        if path.endswith("/template") and request.method == "POST":
            return ok("UPID:pve:template")
        if request.method in ("POST", "DELETE"):
            return ok("UPID:pve:task")
        return httpx.Response(500, json={"errors": f"unmocked {path}"})

    def provider(self) -> ProxmoxProvider:
        client = httpx.Client(transport=httpx.MockTransport(self.handler), base_url="https://pve:8006/api2/json")
        return ProxmoxProvider(client=client, poll_seconds=0)

    def calls(self, method: str) -> list[tuple[str, dict]]:
        return [(p, f) for m, p, f in self.requests if m == method]


def test_snapshot_rollback_delete():
    c = Cluster()
    pve = c.provider()
    pve.snapshot(8101, "unsolved", "what students start from")
    pve.rollback(8101, "unsolved")
    pve.delete_snapshot(8101, "idle-20261222")
    posts = c.calls("POST")
    assert posts[0][0] == "/nodes/pve/qemu/8101/snapshot"
    assert posts[0][1] == {"snapname": ["unsolved"], "vmstate": ["0"], "description": ["what students start from"]}
    assert posts[1][0] == "/nodes/pve/qemu/8101/snapshot/unsolved/rollback"
    assert c.calls("DELETE")[0][0] == "/nodes/pve/qemu/8101/snapshot/idle-20261222"
    # every mutation waited for its task
    assert sum(1 for m, p, _ in c.requests if "/tasks/" in p) == 3


def test_clone_from_snapshot_is_full_and_named():
    c = Cluster()
    c.provider().clone_from_snapshot(8101, "unsolved", 8150, "authored-hello-1")
    path, form = c.calls("POST")[0]
    assert path == "/nodes/pve/qemu/8101/clone"
    assert form == {"newid": ["8150"], "name": ["authored-hello-1"], "full": ["1"], "snapname": ["unsolved"]}


def test_convert_to_template_and_start():
    c = Cluster()
    pve = c.provider()
    pve.convert_to_template(8150)
    pve.start(8150)
    assert [p for p, _ in c.calls("POST")] == ["/nodes/pve/qemu/8150/template", "/nodes/pve/qemu/8150/status/start"]


def test_agent_exec_polls_until_exited_and_repeats_command():
    c = Cluster(exec_status=[{"exited": 0}, {"exited": 0}, {"exited": 1, "exitcode": 3, "out-data": "hi\n", "err-data": "warn"}])
    code, out, err = c.provider().agent_exec(8101, ["ls", "-la", "/home/student"])
    assert (code, out, err) == (3, "hi\n", "warn")
    path, form = c.calls("POST")[0]
    assert path == "/nodes/pve/qemu/8101/agent/exec"
    assert form == {"command": ["ls", "-la", "/home/student"]}
    assert sum(1 for m, p, _ in c.requests if p.endswith("/agent/exec-status")) == 3


def test_agent_exec_refuses_truncated_or_oversized_output():
    c = Cluster(exec_status=[{"exited": 1, "exitcode": 0, "out-data": "x", "out-truncated": 1}])
    with pytest.raises(ProxmoxError, match="truncated"):
        c.provider().agent_exec(8101, ["find", "/"])
    c = Cluster(exec_status=[{"exited": 1, "exitcode": 0, "out-data": "x" * (AGENT_OUTPUT_CAP + 1)}])
    with pytest.raises(ProxmoxError, match="over 8 MB"):
        c.provider().agent_exec(8101, ["find", "/"])


def test_agent_exec_times_out():
    c = Cluster(exec_status=[{"exited": 0}] * 50)
    with pytest.raises(ProxmoxError, match="timed out"):
        c.provider().agent_exec(8101, ["sleep", "999"], timeout=0)


def test_parse_ausearch_real_capture():
    """The fixture is `ausearch -k palestrix --raw | grep ^type=EXECVE` from a
    debian12-author VM: an SSH session, a reboot, and a second session."""
    events = parse_ausearch(FIXTURE.read_text(encoding="utf-8"))
    argvs = [e["argv"] for e in events]
    assert ["/bin/cat", "/home/student/hello world.txt"] in argvs  # a space survives
    assert ["grep", "-c", "Failed password", "/etc/passwd"] in argvs
    assert ["sudo", "touch", "/etc/solved.conf"] in argvs and ["touch", "/etc/solved.conf"] in argvs
    assert any(a[0] == "/bin/echo" and a[2:] == ["", "end"] for a in argvs)  # an empty argument too
    serials = [e["serial"] for e in events]
    assert serials != sorted(serials)  # the reboot restarted them
    times = [float(e["time"]) for e in events]
    assert times == sorted(times)


def test_parse_ausearch_joins_split_records_and_keeps_boots_apart():
    text = "\n".join([
        'type=PROCTITLE msg=audit(100.000:80): proctitle="echo"',
        'type=EXECVE msg=audit(100.000:80): argc=3 a0="echo" a1_len=8 a1[0]=6162',
        "type=EXECVE msg=audit(100.000:80):  a1[1]=2063",
        'type=EXECVE msg=audit(100.000:80):  a2="a1=\'x"',
        'type=EXECVE msg=audit(200.000:80): argc=1 a0="ls"',  # same serial, next boot
        "type=EXECVE msg=audit(201.000:81): argc=2 a0=\"cat\" a1=C3A9",
    ])
    assert [e["argv"] for e in parse_ausearch(text)] == [["echo", "ab c", "a1='x"], ["ls"], ["cat", "\u00e9"]]


def test_a_login_leaves_no_rubric_candidates():
    from palestrix.grading.authoring import command_candidates

    first_session = [e for e in parse_ausearch(FIXTURE.read_text(encoding="utf-8")) if e["serial"] < 115]
    typed = [c["argv"] for c in command_candidates(first_session) if c["first_serial"] >= 84]
    for automatic in (["id", "-u"], ["locale"], ["dircolors", "-b"], ["uname", "-snrvm"]):
        assert automatic not in typed
    assert not any("systemd" in argv[0] or "/etc/update-motd.d" in argv for argv in typed)
    assert ["cat", "/etc/hostname"] in typed


def _spooled(output: bytes, exitcode: int = 0, err: str = "") -> list[dict]:
    """Agent replies for one agent_exec_large call: the spool, its pieces, rm."""
    packed = gzip.compress(output)
    done = {"exited": 1, "exitcode": 0}
    pieces = [packed[i:i + AGENT_CHUNK] for i in range(0, len(packed), AGENT_CHUNK)]
    return [
        {"exited": 1, "exitcode": exitcode, "out-data": f"/tmp/palestrix.aB3 {len(packed)}\n", "err-data": err},
        *({**done, "out-data": base64.b64encode(p).decode()} for p in pieces),
        done,
    ]


def test_large_output_comes_back_whole_and_leaves_no_file():
    noise = random.Random(1).randbytes(3 * AGENT_CHUNK).hex().encode()  # hex halves: at least 3 pieces
    c = Cluster(exec_status=_spooled(noise, exitcode=3))
    code, out, _ = c.provider().agent_exec_large(8101, ["palestrix-manifest"])
    assert code == 3 and out.encode() == noise
    commands = [f["command"] for _, f in c.calls("POST")]
    assert commands[0][-1] == "palestrix-manifest"
    assert [cmd[-1] for cmd in commands[1:-1]] == [str(i) for i in range(len(commands) - 2)] and len(commands) >= 5
    assert commands[-1] == ["rm", "-f", "/tmp/palestrix.aB3"]


def test_a_missed_poll_is_not_a_failure():
    c = Cluster()
    replies = [httpx.Response(500, json={"errors": "guest-exec-status failed - got timeout"}),
               httpx.Response(200, json={"data": {"exited": 1, "exitcode": 0, "out-data": "ok"}})]
    inner = c.handler
    c.handler = lambda req: replies.pop(0) if req.url.path.endswith("exec-status") else inner(req)
    assert c.provider().agent_exec(8101, ["true"]) == (0, "ok", "")


def test_read_commands_runs_ausearch_and_handles_no_matches():
    class Inst:
        id = "author-lab-7"

    c = Cluster(exec_status=_spooled(FIXTURE.read_bytes()))
    assert ["cat", "/etc/hostname"] in [e["argv"] for e in c.provider().read_commands(None, Inst())]
    assert "ausearch -k palestrix --raw" in c.calls("POST")[0][1]["command"][-1]

    c = Cluster(exec_status=_spooled(b"", exitcode=1, err="<no matches>\n"))
    assert c.provider().read_commands(None, Inst()) == []


def test_check_reports_missing_authoring_privileges(monkeypatch):
    from palestrix.config import get_settings

    monkeypatch.setattr(get_settings(), "proxmox_node", "pve")
    c = Cluster(perms={"/vms": {"VM.Audit": 1, "VM.Clone": 1}})
    msg = c.provider().check()
    assert "VM.Snapshot" in msg and "VM.GuestAgent.Unrestricted" in msg

    c = Cluster(perms={"/vms": {"VM.Snapshot": 1, "VM.GuestAgent.Unrestricted": 1}})
    assert "lab authoring needs" not in c.provider().check()

    c = Cluster(perms=None)  # the API refuses the question: no false alarm
    assert "lab authoring needs" not in c.provider().check()


def _refusing(status: int, reason: str) -> ProxmoxProvider:
    def handler(request):
        return httpx.Response(status, extensions={"reason_phrase": reason.encode()})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://pve:8006/api2/json")
    return ProxmoxProvider(client=client, poll_seconds=0)


@pytest.mark.parametrize(
    "reason,lacks",
    [
        ("Permission check failed (/vms/8101, VM.Snapshot)", "lacks VM.Snapshot ("),
        ("Permission check failed (/vms/8101, VM.GuestAgent.Audit|VM.GuestAgent.Unrestricted)",
         "lacks VM.GuestAgent.Audit or VM.GuestAgent.Unrestricted ("),
        ("Permission check failed", "lacks a privilege this call needs ("),
    ],
)
def test_a_403_names_the_missing_privilege(reason, lacks):
    with pytest.raises(MissingPrivilege, match=re.escape(lacks)) as caught:
        _refusing(403, reason).snapshot(8101, "unsolved")
    assert isinstance(caught.value, ProxmoxError)  # existing handlers still catch it


def test_other_failures_are_not_privilege_errors():
    with pytest.raises(ProxmoxError) as caught:
        _refusing(500, "VM is locked (backup)").snapshot(8101, "unsolved")
    assert not isinstance(caught.value, MissingPrivilege)


def test_discard_clone_only_removes_the_vm_it_was_told_about():
    c = Cluster()
    c.provider().discard_clone(8101, "authored-hello-1-0")  # no VM by that name
    c.provider().discard_clone(8100, "author-lab-7")  # that name has another vmid
    assert c.calls("DELETE") == []
    c.provider().discard_clone(8101, "author-lab-7")
    assert [p for p, _ in c.calls("DELETE")] == ["/nodes/pve/qemu/8101"]
