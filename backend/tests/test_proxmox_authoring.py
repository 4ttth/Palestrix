"""M5: the Proxmox calls lab authoring needs (docs/roadmap-authoring-and-courses.md),
each against an httpx.MockTransport so no test needs a real cluster."""

import re
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from palestrix.orchestration.proxmox import AGENT_OUTPUT_CAP, ProxmoxError, ProxmoxProvider, parse_ausearch
from palestrix.providers import MissingPrivilege

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "ausearch-sample.txt"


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


def test_parse_ausearch_fixture():
    events = parse_ausearch(FIXTURE.read_text(encoding="utf-8"))
    assert [e["argv"] for e in events] == [
        ["cat", "hello.txt"],
        ["ping", "-c1", "192.168.1.1"],
        ["cat", "/var/log/auth.log"],  # a pipeline is two events...
        ["grep", "-c", "Failed password"],  # ...and a quoted argument keeps its space
        ["echo", "hello world > it's here"],
    ]
    assert [e["serial"] for e in events] == [412, 418, 425, 426, 431]
    assert {e["auid"] for e in events} == {"teacher"}
    assert events[0]["time"] == "12/21/2026 22:14:02.118"


def test_read_commands_runs_ausearch_and_handles_no_matches():
    class Inst:
        id = "author-lab-7"

    c = Cluster(exec_status=[{"exited": 1, "exitcode": 0, "out-data": FIXTURE.read_text(encoding="utf-8")}])
    events = c.provider().read_commands(None, Inst())
    assert len(events) == 5
    assert c.calls("POST")[0][1] == {"command": ["ausearch", "-k", "palestrix", "-i"]}

    c = Cluster(exec_status=[{"exited": 1, "exitcode": 1, "out-data": "", "err-data": "<no matches>\n"}])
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
