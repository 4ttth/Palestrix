"""M7: captures, the manifest diff, rubric candidates, and the command check."""

import hashlib
import uuid

import pytest

from palestrix import grading
from palestrix.db import SessionLocal
from palestrix.grading.authoring import (
    candidate_id,
    candidates_to_rubric,
    command_candidates,
    command_matches,
    diff_manifests,
    filter_noise,
    parse_manifest,
    with_ids,
)
from palestrix.models import GradingScheme, Instance, InstanceState, LabTemplate, RubricItem
from palestrix.providers import DemoProvider, MissingPrivilege, register_provider

from test_authoring import FakeVmProvider


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _line(path: str, content: str) -> str:
    return f"{_sha(content)}  {len(content)}  {path}"


# -- pure functions -----------------------------------------------------------


def test_parse_and_diff_manifests_drop_noise():
    m0 = parse_manifest("\n".join([
        _line("/etc/motd", "old"),
        _line("/etc/insecure.conf", "x"),
        _line("/var/log/syslog", "a"),
        "garbage line",
    ]))
    m1 = parse_manifest("\n".join([
        _line("/etc/motd", "new"),
        _line("/home/student/hello world.txt", "hi"),
        _line("/var/log/syslog", "b"),
    ]))
    assert m1["/home/student/hello world.txt"] == [_sha("hi"), 2]  # spaces in paths survive
    rows = filter_noise(diff_manifests(m0, m1))
    assert [(r["change"], r["path"]) for r in rows] == [
        ("deleted", "/etc/insecure.conf"),
        ("changed", "/etc/motd"),
        ("added", "/home/student/hello world.txt"),
    ]
    assert rows[1]["sha256"] == _sha("new") and rows[0]["sha256"] is None


def test_command_candidates_dedupe_and_drop_shells_and_tools():
    events = [
        {"serial": 1, "argv": ["-bash"]},
        {"serial": 2, "argv": ["cat", "hello.txt"]},
        {"serial": 3, "argv": ["/usr/local/sbin/palestrix-manifest"]},
        {"serial": 4, "argv": ["ping", "192.168.1.1"]},
        {"serial": 5, "argv": ["cat", "hello.txt"]},
        {"serial": 6, "argv": ["ausearch", "-k", "palestrix", "-i"]},
    ]
    assert [c["argv"] for c in command_candidates(events)] == [["cat", "hello.txt"], ["ping", "192.168.1.1"]]


@pytest.mark.parametrize(
    "expected,observed,ok",
    [
        ({"argv": ["ping", "192.168.1.1"]}, ["ping", "-c1", "192.168.1.1"], True),  # extra flag allowed
        ({"argv": ["ping", "192.168.1.1"]}, ["ping", "10.0.0.1"], False),  # wrong host
        ({"argv": ["ping", "192.168.1.1"]}, ["/usr/bin/ping", "192.168.1.1"], True),  # basename
        ({"argv": ["grep", "-c", "Failed"]}, ["grep", "Failed", "-c"], False),  # order matters
        ({"argv": ["ping", "192.168.1.1"], "match": "exact"}, ["ping", "-c1", "192.168.1.1"], False),
        ({"argv": ["ping", "192.168.1.1"], "match": "exact"}, ["/bin/ping", "192.168.1.1"], True),
        ({"argv": ["cat", "x"]}, ["tac", "x"], False),
        ({"argv": []}, ["cat"], False),
    ],
)
def test_command_matches(expected, observed, ok):
    assert command_matches(expected, observed) is ok


def test_candidates_to_rubric_and_stable_ids():
    rows = with_ids([
        {"kind": "file", "change": "added", "path": "/home/student/hello.txt", "sha256": "ab" * 32, "size": 3},
        {"kind": "file", "change": "deleted", "path": "/etc/insecure.conf", "sha256": None, "size": 1},
        {"kind": "command", "argv": ["ping", "192.168.1.1"]},
    ])
    assert rows[0]["id"] == candidate_id(rows[0]) == with_ids([dict(rows[0])])[0]["id"]
    weights = {rows[0]["id"]: 30, rows[1]["id"]: 10, rows[2]["id"]: 20}
    specs, target = candidates_to_rubric(rows, weights)
    assert target == 60
    by_title = {s["title"]: s for s in specs}
    assert by_title["Removed /etc/insecure.conf"]["checks"] == {"files": [{"path": "/etc/insecure.conf", "sha256": None, "present": False}]}
    assert by_title["Ran `ping 192.168.1.1`"]["checks"] == {"command": {"argv": ["ping", "192.168.1.1"], "match": "subset"}}
    assert len({s["key"] for s in specs}) == 3


# -- grading with command items ------------------------------------------------


class CheckingProvider(FakeVmProvider):
    def __init__(self, files, commands):
        super().__init__()
        self.files, self.commands = files, commands

    def read_files(self, db, instance, paths):
        return {p: (_sha(self.files[p]) if p in self.files else None) for p in paths}

    def read_commands(self, db, instance):
        return [{"serial": i, "argv": a} for i, a in enumerate(self.commands)]


class FilesOnlyProvider(CheckingProvider):
    read_commands = None  # e.g. the Docker adapter: no audit log


def _authored_scheme(db):
    from palestrix.models import User

    owner = db.query(User).filter_by(handle="stud1").one().id
    template = LabTemplate(slug=f"authored-{uuid.uuid4().hex[:6]}:1.0", title="Authored", kind="vm", vm_template="authored-1", owner_id=owner, audited=True)
    db.add(template)
    db.flush()
    scheme = GradingScheme(lab_template_id=template.id, kind="diff", status="published", created_by=owner, source="authored", target_percent=60)
    db.add(scheme)
    db.flush()
    rows = with_ids([
        {"kind": "file", "change": "added", "path": "/home/student/hello.txt", "sha256": _sha("hello"), "size": 5},
        {"kind": "command", "argv": ["ping", "192.168.1.1"]},
        {"kind": "command", "argv": ["cat", "hello.txt"]},
    ])
    specs, target = candidates_to_rubric(rows, {rows[0]["id"]: 30, rows[1]["id"]: 20, rows[2]["id"]: 10})
    assert target == 60
    for i, spec in enumerate(specs):
        db.add(RubricItem(scheme_id=scheme.id, position=i, **spec))
    instance = Instance(id=f"lab-{uuid.uuid4().hex[:4]}", template_id=template.id, owner_id=owner, tenant_id="test-tenant", state=InstanceState.running)
    db.add(instance)
    db.flush()
    return template, scheme, instance


def test_mixed_file_and_command_scheme_partial_credit(client):
    db = SessionLocal()
    provider = CheckingProvider({"/home/student/hello.txt": "hello"}, [["ping", "-c1", "192.168.1.1"], ["ls"]])
    register_provider(provider)
    try:
        template, scheme, instance = _authored_scheme(db)
        check = grading.run_checks(db, instance, template, scheme, "student")
        passed = {row["title"]: row["passed"] for row in check.items}
        assert passed == {"File: /home/student/hello.txt": True, "Ran `ping 192.168.1.1`": True, "Ran `cat hello.txt`": False}
        assert check.total_percent == 50  # of a 60-point lab
    finally:
        register_provider(DemoProvider())
        db.rollback()
        db.close()


def test_provider_without_audit_reads_fails_command_items_closed(client):
    db = SessionLocal()
    register_provider(FilesOnlyProvider({"/home/student/hello.txt": "hello"}, []))
    try:
        template, scheme, instance = _authored_scheme(db)
        check = grading.run_checks(db, instance, template, scheme, "student")
        rows = {row["title"]: row for row in check.items}
        assert rows["File: /home/student/hello.txt"]["passed"] is True
        assert rows["Ran `ping 192.168.1.1`"] == {**rows["Ran `ping 192.168.1.1`"], "passed": False, "error": "unavailable"}
        assert check.total_percent == 30
    finally:
        register_provider(DemoProvider())
        db.rollback()
        db.close()


# -- captures through the API --------------------------------------------------


class CapturingVm(FakeVmProvider):
    """Plays the guest: manifests per capture, audit events, file reads."""

    def __init__(self):
        super().__init__()
        self.manifests = [
            "\n".join([_line("/etc/motd", "welcome"), _line("/var/log/syslog", "boot")]),
            "\n".join([_line("/etc/motd", "welcome"), _line("/home/student/hello.txt", "hello"), _line("/var/log/syslog", "later")]),
        ]
        self.events = [{"serial": 7, "argv": ["-bash"]}]

    def agent_exec(self, vmid, argv, timeout=60):
        self.calls.append(("exec", tuple(argv)))
        return 0, self.manifests.pop(0), ""

    def read_commands(self, db, instance):
        return list(self.events)

    def rollback(self, vmid, name):
        self.calls.append(("rollback", vmid, name))

    def file_read(self, vmid, path):
        return {"content": "hello", "truncated": False}


@pytest.fixture()
def capvm():
    provider = CapturingVm()
    register_provider(provider)
    yield provider
    register_provider(DemoProvider())


def test_capture_unsolved_then_solved_yields_candidates(client, teacher, capvm):
    s = client.post("/api/v1/authoring/sessions", json={"title": "Hello file"}, headers=teacher).json()
    base = f"/api/v1/authoring/sessions/{s['id']}"
    assert client.post(f"{base}/capture/solved", headers=teacher).status_code == 409  # unsolved first

    un = client.post(f"{base}/capture/unsolved", headers=teacher)
    assert un.status_code == 200, un.text
    assert un.json()["has_unsolved"] and not un.json()["has_solved"]
    assert ("snapshot", 8101, "unsolved") in capvm.calls

    capvm.events += [{"serial": 8, "argv": ["cat", "hello.txt"]}, {"serial": 9, "argv": ["ping", "192.168.1.1"]}, {"serial": 10, "argv": ["cat", "hello.txt"]}]
    solved = client.post(f"{base}/capture/solved", headers=teacher)
    assert solved.status_code == 200, solved.text
    cands = client.get(f"{base}/candidates", headers=teacher).json()
    assert [(c["kind"], c.get("path") or " ".join(c["argv"])) for c in cands] == [
        ("file", "/home/student/hello.txt"),  # syslog churn filtered as noise
        ("command", "cat hello.txt"),
        ("command", "ping 192.168.1.1"),
    ]
    content = client.get(f"{base}/candidates/{cands[0]['id']}/content", headers=teacher).json()
    assert content["text"] == "hello" and content["change"] == "added"

    reset = client.post(f"{base}/reset-to-unsolved", headers=teacher)
    assert reset.status_code == 200 and not reset.json()["has_solved"]
    assert ("rollback", 8101, "unsolved") in capvm.calls and ("start", 8101) in capvm.calls
    assert client.get(f"{base}/candidates", headers=teacher).json() == []
    client.delete(base, headers=teacher)


def test_command_rubric_needs_an_audited_template(client, teacher):
    """D7: publishing command items against a non-audited template is refused."""
    from palestrix.models import User

    db = SessionLocal()
    try:
        owner = db.query(User).filter_by(handle="teach1").one().id
        template = LabTemplate(slug=f"plain-{uuid.uuid4().hex[:6]}:1.0", title="Plain", kind="vm", vm_template="debian12-min", owner_id=owner, audited=False)
        db.add(template)
        db.flush()
        scheme = GradingScheme(lab_template_id=template.id, kind="diff", status="draft", created_by=owner, source="authored", target_percent=100)
        db.add(scheme)
        db.flush()
        db.add(RubricItem(scheme_id=scheme.id, key="cmd-1", title="Ran `id`", weight_percent=100, position=0, checks={"command": {"argv": ["id"], "match": "subset"}}))
        db.commit()
        sid, tid = scheme.id, template.id
    finally:
        db.close()
    refused = client.post(f"/api/v1/grading/schemes/{sid}/publish", headers=teacher)
    assert refused.status_code == 422 and "audited" in refused.text
    db = SessionLocal()
    db.get(LabTemplate, tid).audited = True
    db.commit()
    db.close()
    assert client.post(f"/api/v1/grading/schemes/{sid}/publish", headers=teacher).status_code == 200


def test_missing_privilege_is_a_503_that_names_it(client, teacher, capvm, monkeypatch):
    s = client.post("/api/v1/authoring/sessions", json={"title": "No privilege"}, headers=teacher).json()
    base = f"/api/v1/authoring/sessions/{s['id']}"

    def refuse(*args, **kwargs):
        raise MissingPrivilege("the Proxmox API token lacks VM.Snapshot")

    monkeypatch.setattr(capvm, "snapshot", refuse)
    resp = client.post(f"{base}/capture/unsolved", headers=teacher)
    assert resp.status_code == 503 and "VM.Snapshot" in resp.json()["detail"]

    def broken(*args, **kwargs):
        raise RuntimeError("VM is locked")

    monkeypatch.setattr(capvm, "snapshot", broken)
    assert client.post(f"{base}/capture/unsolved", headers=teacher).status_code == 502
    client.delete(base, headers=teacher)


def test_commands_after_a_reboot_still_count(client, teacher, capvm):
    """Audit serials restart when the VM does, as it does on resume."""
    s = client.post("/api/v1/authoring/sessions", json={"title": "Rebooted"}, headers=teacher).json()
    base = f"/api/v1/authoring/sessions/{s['id']}"
    capvm.events = [{"serial": 141, "time": "1000.5", "argv": ["vim", "/etc/motd"]}]
    assert client.post(f"{base}/capture/unsolved", headers=teacher).status_code == 200
    capvm.events += [{"serial": 64, "time": "2000.0", "argv": ["cat", "hello.txt"]}]
    assert client.post(f"{base}/capture/solved", headers=teacher).status_code == 200
    rows = client.get(f"{base}/candidates", headers=teacher).json()
    assert [r["argv"] for r in rows if r["kind"] == "command"] == [["cat", "hello.txt"]]
    client.delete(base, headers=teacher)
