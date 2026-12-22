"""M6: lab authoring sessions -- lifecycle, idle stop, resume, and the guards
that keep a teacher's authoring VM away from the student lab controls."""

from datetime import datetime, timedelta, timezone

import pytest

from palestrix.authoring import idle_authoring
from palestrix.db import SessionLocal
from palestrix.models import AuthoringSession, Instance, InstanceState
from palestrix.orchestration.reaper import reap_expired
from palestrix.providers import DemoProvider, add_log, register_provider


class FakeVmProvider:
    """Snapshot-capable VM provider recording every call (stands in for Proxmox)."""

    name = "fakevm"
    kinds = ("vm",)

    def __init__(self):
        self.calls: list[tuple] = []
        self.audit_serials: list[int] = []

    def provision(self, db, instance, template):
        instance.node, instance.host, instance.port, instance.proto = "pve", "10.9.0.50", 22, "ssh"
        instance.state = InstanceState.running
        add_log(db, instance.id, "fake vm running", level="ok")
        self.calls.append(("provision", instance.id, template.vm_template))

    def stop(self, db, instance):
        self.calls.append(("stop", instance.id))

    def destroy(self, db, instance):
        self.calls.append(("destroy", instance.id))

    def read_files(self, db, instance, paths):
        return {p: None for p in paths}

    def vmid_for(self, instance):
        return 8101

    def snapshot(self, vmid, name, description=""):
        self.calls.append(("snapshot", vmid, name))

    def start(self, vmid):
        self.calls.append(("start", vmid))

    def delete_snapshot(self, vmid, name):
        self.calls.append(("delete_snapshot", vmid, name))

    def read_commands(self, db, instance):
        return [{"time": str(s), "serial": s, "argv": ["true"]} for s in self.audit_serials]


@pytest.fixture()
def fakevm():
    provider = FakeVmProvider()
    register_provider(provider)
    yield provider
    register_provider(DemoProvider())


def _start(client, teacher, title="Hello lab"):
    resp = client.post("/api/v1/authoring/sessions", json={"title": title}, headers=teacher)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _age(session_id: str, hours: float):
    db = SessionLocal()
    s = db.get(AuthoringSession, session_id)
    s.last_active_at = datetime.now(timezone.utc) - timedelta(hours=hours)
    db.commit()
    db.close()


def _cleanup(client, teacher, session_id):
    client.delete(f"/api/v1/authoring/sessions/{session_id}", headers=teacher)


def test_create_active_and_hidden_from_catalog(client, teacher, fakevm):
    s = _start(client, teacher)
    assert s["state"] == "active"
    assert s["instance"]["state"] == "running" and s["instance"]["expires_at"] is None
    assert ("provision", s["instance"]["id"], "debian12-author") in fakevm.calls
    slugs = [t["slug"] for t in client.get("/api/v1/labs/templates", headers=teacher).json()]
    assert not any(slug.startswith("authoring-base:") for slug in slugs)
    _cleanup(client, teacher, s["id"])


def test_heartbeat_idle_stop_and_resume(client, teacher, fakevm):
    s = _start(client, teacher)
    sid = s["id"]
    _age(sid, 11)
    before = client.get(f"/api/v1/authoring/sessions/{sid}", headers=teacher).json()["last_active_at"]
    hb = client.post(f"/api/v1/authoring/sessions/{sid}/heartbeat", headers=teacher).json()
    assert hb["last_active_at"] > before

    # 12 h without a heartbeat: snapshot first, then stop.
    _age(sid, 13)
    db = SessionLocal()
    stopped = idle_authoring(db)
    db.close()
    assert stopped == [sid]
    kinds = [c[0] for c in fakevm.calls]
    assert kinds.index("snapshot") < kinds.index("stop")
    view = client.get(f"/api/v1/authoring/sessions/{sid}", headers=teacher).json()
    assert view["state"] == "idle_stopped" and view["idle_snapshot"].startswith("idle-")
    assert view["instance"]["state"] == "stopped"

    resumed = client.post(f"/api/v1/authoring/sessions/{sid}/resume", headers=teacher)
    assert resumed.status_code == 200, resumed.text
    body = resumed.json()
    assert body["state"] == "active" and body["idle_snapshot"] is None
    assert ("start", 8101) in fakevm.calls
    assert ("delete_snapshot", 8101, view["idle_snapshot"]) in fakevm.calls
    assert client.post(f"/api/v1/authoring/sessions/{sid}/resume", headers=teacher).status_code == 409
    _cleanup(client, teacher, sid)


def test_growing_audit_log_counts_as_activity(client, teacher, fakevm):
    s = _start(client, teacher)
    sid = s["id"]
    fakevm.audit_serials = [10]
    _age(sid, 13)
    db = SessionLocal()
    assert idle_authoring(db) == [sid]  # first look is only a baseline: idle
    db.close()
    client.post(f"/api/v1/authoring/sessions/{sid}/resume", headers=teacher)

    fakevm.audit_serials = [10, 11]  # the teacher typed a command since
    _age(sid, 13)
    db = SessionLocal()
    assert idle_authoring(db) == []
    db.close()
    assert client.get(f"/api/v1/authoring/sessions/{sid}", headers=teacher).json()["state"] == "active"
    _cleanup(client, teacher, sid)


def test_reaper_and_lab_controls_leave_authoring_vms_alone(client, teacher, fakevm):
    s = _start(client, teacher)
    iid = s["instance"]["id"]
    # Even with a TTL set by hand, the reaper never touches an authoring VM.
    db = SessionLocal()
    db.get(Instance, iid).expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    assert iid not in reap_expired(db)
    db.close()
    for method, path in (("post", "stop"), ("post", "extend"), ("delete", "")):
        url = f"/api/v1/instances/{iid}" + (f"/{path}" if path else "")
        kwargs = {"json": {"minutes": 30}} if path == "extend" else {}
        resp = getattr(client, method)(url, headers=teacher, **kwargs)
        assert resp.status_code == 409, (path, resp.text)
        assert "authoring" in resp.text
    _cleanup(client, teacher, s["id"])


def test_access_rules(client, teacher, student, superadmin, fakevm):
    s = _start(client, teacher)
    sid = s["id"]
    assert client.post("/api/v1/authoring/sessions", json={"title": "x"}, headers=student).status_code == 403
    assert client.get(f"/api/v1/authoring/sessions/{sid}", headers=student).status_code == 403
    assert client.get(f"/api/v1/authoring/sessions/{sid}", headers=superadmin).status_code == 200
    assert sid in [x["id"] for x in client.get("/api/v1/authoring/sessions", headers=superadmin).json()]
    assert client.delete(f"/api/v1/authoring/sessions/{sid}", headers=teacher).status_code == 204
    assert ("destroy", s["instance"]["id"]) in fakevm.calls
    assert client.get(f"/api/v1/authoring/sessions/{sid}", headers=teacher).status_code == 404


def test_another_teacher_is_refused(client, teacher, admin, fakevm):
    """An admin creates a second teacher; they cannot see the first one's session."""
    s = _start(client, teacher)
    created = client.post(
        "/api/v1/users",
        json={"name": "Other Teacher", "handle": "teach.two", "email": "teach2@example.edu", "role": "teacher",
              "password": "another-password-123!", "tenant_id": "test-tenant"},
        headers=admin,
    )
    assert created.status_code == 201, created.text
    login = client.post("/api/v1/auth/login", json={"email": "teach2@example.edu", "password": "another-password-123!"})
    other = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get(f"/api/v1/authoring/sessions/{s['id']}", headers=other).status_code == 403
    assert s["id"] not in [x["id"] for x in client.get("/api/v1/authoring/sessions", headers=other).json()]
    _cleanup(client, teacher, s["id"])


def test_without_a_snapshot_capable_provider_authoring_is_refused(client, teacher):
    # The demo provider cannot snapshot.
    resp = client.post("/api/v1/authoring/sessions", json={"title": "x"}, headers=teacher)
    assert resp.status_code == 409 and "snapshot" in resp.text


def test_noise_list_is_one_list_with_two_consumers():
    """The guest script and the server filter read the same patterns."""
    from pathlib import Path

    from palestrix.grading.noise import NOISE_PATTERNS, is_noise

    shipped = Path(__file__).resolve().parents[2] / "labs" / "authoring" / "noise-paths.txt"
    lines = [ln.strip() for ln in shipped.read_text(encoding="utf-8").splitlines()]
    assert tuple(ln for ln in lines if ln and not ln.startswith("#")) == NOISE_PATTERNS

    assert is_noise("/var/log/syslog") and is_noise("/proc") and is_noise("/home/student/.cache/pip/x")
    assert is_noise("/etc/ssh/ssh_host_ed25519_key")
    assert not is_noise("/home/student/hello.txt")
    assert not is_noise("/etc/ssh/sshd_config")
    assert not is_noise("/var/login-notes")  # a prefix of a word is not a match
