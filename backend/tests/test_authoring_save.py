"""M8: Save turns an authoring session into a sealed student template and a
draft rubric; re-saving makes a new version; the lab question weight must
equal the authored rubric's total."""

import pytest

from palestrix.authoring import SEAL
from palestrix.db import SessionLocal
from palestrix.models import GradingScheme, LabTemplate, RubricItem
from palestrix.providers import DemoProvider, MissingPrivilege, register_provider

from test_authoring_capture import CapturingVm


class SavingVm(CapturingVm):
    def __init__(self):
        super().__init__()
        self.manifests *= 2  # enough captures for a revise-and-resave

    def agent_exec(self, vmid, argv, timeout=60):
        if argv == [SEAL]:
            self.calls.append(("seal", vmid))
            return 0, "sealed\n", ""
        return super().agent_exec(vmid, argv, timeout)

    def clone_from_snapshot(self, src, snapname, newid, name):
        self.calls.append(("clone", src, snapname, newid, name))

    def discard_clone(self, vmid, name):
        self.calls.append(("discard", vmid, name))

    def shutdown(self, vmid):
        self.calls.append(("shutdown", vmid))

    def convert_to_template(self, vmid):
        self.calls.append(("template", vmid))

    def free_vmid(self, lo, hi):
        return lo


@pytest.fixture()
def savevm():
    provider = SavingVm()
    register_provider(provider)
    yield provider
    register_provider(DemoProvider())


def _solved_session(client, teacher, vm):
    s = client.post("/api/v1/authoring/sessions", json={"title": "Hello lab"}, headers=teacher).json()
    base = f"/api/v1/authoring/sessions/{s['id']}"
    assert client.post(f"{base}/capture/unsolved", headers=teacher).status_code == 200
    vm.events += [{"serial": 20, "argv": ["ping", "-c1", "192.168.1.1"]}, {"serial": 21, "argv": ["cat", "hello.txt"]}]
    assert client.post(f"{base}/capture/solved", headers=teacher).status_code == 200
    cands = client.get(f"{base}/candidates", headers=teacher).json()
    return base, {(c.get("path") or " ".join(c["argv"])): c["id"] for c in cands}


def _save(client, teacher, base, ids, **extra):
    body = {
        "title": "Hello, file",
        "name": "hello-lab",
        "selected": [
            {"candidate_id": ids["/home/student/hello.txt"], "weight_percent": 30},
            {"candidate_id": ids["ping -c1 192.168.1.1"], "weight_percent": 20, "argv": ["ping", "192.168.1.1"], "match": "subset"},
        ],
        "cpu": 1,
        "ram_gb": 1,
        **extra,
    }
    return client.post(f"{base}/save", json=body, headers=teacher)


def test_save_builds_sealed_template_and_draft_rubric(client, teacher, savevm):
    base, ids = _solved_session(client, teacher, savevm)
    resp = _save(client, teacher, base, ids)
    assert resp.status_code == 202, resp.text
    out = resp.json()
    assert out["state"] == "saved", out

    # clone from "unsolved" -> boot -> seal -> shut down -> template, in that order
    seq = [c for c in savevm.calls if c[0] in ("clone", "start", "seal", "shutdown", "template")]
    assert seq == [
        ("clone", 8101, "unsolved", 8100, "authored-hello-lab-1-0"),
        ("start", 8100),
        ("seal", 8100),
        ("shutdown", 8100),
        ("template", 8100),
    ]
    assert ("stop", out["instance"]["id"]) in savevm.calls  # authoring VM kept, stopped

    db = SessionLocal()
    try:
        template = db.get(LabTemplate, out["lab_template_id"])
        assert (template.slug, template.vm_template, template.kind, template.audited) == (
            "hello-lab:1.0", "authored-hello-lab-1-0", "vm", True,
        )
        scheme = db.get(GradingScheme, out["scheme_id"])
        assert (scheme.status, scheme.source, scheme.target_percent) == ("draft", "authored", 50)
        items = db.query(RubricItem).filter_by(scheme_id=scheme.id).order_by(RubricItem.position).all()
        assert [(i.title, i.weight_percent) for i in items] == [
            ("File: /home/student/hello.txt", 30),
            ("Ran `ping 192.168.1.1`", 20),  # the teacher's edited argv
        ]
        assert items[1].checks == {"command": {"argv": ["ping", "192.168.1.1"], "match": "subset"}}
    finally:
        db.close()

    # Reopen, revise, save again: a new version, never the one students may run.
    assert client.post(f"{base}/resume", headers=teacher).json()["state"] == "active"
    again = _save(client, teacher, base, ids)
    assert again.status_code == 202 and again.json()["state"] == "saved"
    db = SessionLocal()
    try:
        assert db.get(LabTemplate, again.json()["lab_template_id"]).slug == "hello-lab:1.1"
    finally:
        db.close()
    client.delete(base, headers=teacher)


def test_save_validates_weights_and_candidates(client, teacher, savevm):
    base, ids = _solved_session(client, teacher, savevm)
    too_much = _save(client, teacher, base, ids, selected=[
        {"candidate_id": ids["/home/student/hello.txt"], "weight_percent": 70},
        {"candidate_id": ids["cat hello.txt"], "weight_percent": 40},
    ])
    assert too_much.status_code == 422 and too_much.json()["detail"]["total"] == 110
    unknown = _save(client, teacher, base, ids, selected=[{"candidate_id": "nope", "weight_percent": 10}])
    assert unknown.status_code == 422
    swapped = _save(client, teacher, base, ids, selected=[
        {"candidate_id": ids["cat hello.txt"], "weight_percent": 10, "argv": ["rm", "-rf", "/"]},
    ])
    assert swapped.status_code == 422  # an edit may change tokens, not the program
    client.delete(base, headers=teacher)


def test_lab_question_weight_must_equal_authored_total(client, teacher, student, savevm):
    base, ids = _solved_session(client, teacher, savevm)
    template_id = _save(client, teacher, base, ids).json()["lab_template_id"]
    course = client.post("/api/v1/courses", json={"code": "AUT 1", "title": "Authored", "section": "A"}, headers=teacher).json()
    assignment = client.post(f"/api/v1/courses/{course['id']}/assignments", json={"title": "Hello", "kind": "lab", "lab_template_id": template_id}, headers=teacher).json()
    url = f"/api/v1/courses/{course['id']}/assignments/{assignment['id']}/questions"
    wrong = client.put(url, json={"questions": [
        {"kind": "lab", "lab_template_id": template_id, "weight_percent": 40},
        {"kind": "text", "weight_percent": 60},
    ]}, headers=teacher)
    assert wrong.status_code == 422 and "50%" in wrong.text
    right = client.put(url, json={"questions": [
        {"kind": "lab", "lab_template_id": template_id, "weight_percent": 50},
        {"kind": "text", "weight_percent": 50},
    ]}, headers=teacher)
    assert right.status_code == 200, right.text
    client.delete(base, headers=teacher)


def test_failed_save_discards_its_clone_and_can_be_retried(client, teacher, savevm, monkeypatch):
    base, ids = _solved_session(client, teacher, savevm)
    seal_attempts = []

    def no_exec(vmid, argv, timeout=60):
        seal_attempts.append(vmid)
        raise MissingPrivilege("the Proxmox API token lacks VM.GuestAgent.Unrestricted")

    with monkeypatch.context() as m:
        m.setattr(savevm, "agent_exec", no_exec)
        assert _save(client, teacher, base, ids, name="retry-lab").json()["state"] == "failed"
    assert seal_attempts == [8100]  # a missing privilege is not worth waiting out
    assert ("discard", 8100, "authored-retry-lab-1-0") in savevm.calls
    assert not any(c[0] == "template" for c in savevm.calls)

    assert _save(client, teacher, base, ids, name="retry-lab").json()["state"] == "saved"
    client.delete(base, headers=teacher)
