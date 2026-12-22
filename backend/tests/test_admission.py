"""Load management as the paper describes it: host memory at admission, the
place in line, launching for a class, and the Proxmox side of each."""

import uuid

import httpx
import pytest

from palestrix.config import get_settings
from palestrix.db import SessionLocal
from palestrix.models import Instance, InstanceLog, InstanceState, Tenant
from palestrix.orchestration import queue
from palestrix.orchestration.proxmox import ProxmoxError, ProxmoxProvider
from palestrix.providers import DemoProvider, register_provider


def _template(client, teacher, **extra):
    data = {"slug": f"adm-{uuid.uuid4().hex[:6]}:1.0", "title": "Admission", "kind": "vm", "access_mode": "no-gui",
            "vm_template": "debian12-min", "cpu": "1", "ram_gb": "2", "ttl_minutes_default": "60", "ttl_minutes_max": "120", **extra}
    made = client.post("/api/v1/labs/templates", data=data, headers=teacher)
    assert made.status_code == 201, made.text
    return made.json()


def _clear():
    with SessionLocal() as db:
        for row in db.query(Instance).filter(Instance.state.in_((InstanceState.running, InstanceState.stopped, InstanceState.requested))):
            row.state = InstanceState.expired
        db.commit()


@pytest.fixture()
def small_host(monkeypatch):
    """A host with 3 GB for labs."""
    _clear()
    monkeypatch.setattr(DemoProvider, "lab_memory_gb", lambda self: 3.0, raising=False)
    yield
    _clear()


def test_launch_is_refused_when_the_host_has_no_memory_left(client, teacher, student, student2, small_host):
    template = _template(client, teacher)
    assert client.post("/api/v1/instances", json={"template_id": template["id"]}, headers=student).status_code == 201
    refused = client.post("/api/v1/instances", json={"template_id": template["id"]}, headers=student2)
    assert refused.status_code == 409
    assert refused.json()["detail"] == {"error": "quota_exceeded", "quota": "host_memory", "limit": 3, "used": 2, "requested": 2}


def test_an_unreadable_host_does_not_block_launches(client, teacher, student, small_host, monkeypatch):
    def down(self):
        raise ProxmoxError("connection refused")

    monkeypatch.setattr(DemoProvider, "lab_memory_gb", down, raising=False)
    template = _template(client, teacher)
    assert client.post("/api/v1/instances", json={"template_id": template["id"]}, headers=student).status_code == 201


def test_teacher_launches_for_the_whole_class(client, teacher, student, student2):
    _clear()
    template = _template(client, teacher)
    course = client.post("/api/v1/courses", json={"code": "EX 1", "title": "Exam", "section": "A"}, headers=teacher).json()
    for headers in (student, student2):
        client.post(f"/api/v1/courses/{course['id']}/enroll", headers=headers)
    mine = client.post("/api/v1/instances", json={"template_id": template["id"]}, headers=student).json()
    url = f"/api/v1/courses/{course['id']}/launch"
    rows = {r["handle"]: r for r in client.post(url, json={"template_id": template["id"]}, headers=teacher).json()}
    assert rows["stud1"]["outcome"] == "already_running" and rows["stud2"]["outcome"] == "launched"
    with SessionLocal() as db:
        launched = db.get(Instance, rows["stud2"]["instance_id"])
        assert launched.owner_id == rows["stud2"]["user_id"] != mine["owner_id"]
        launched.state = InstanceState.expired
        db.get(Tenant, "test-tenant").instance_quota = 1
        db.commit()
    try:
        rows = {r["handle"]: r for r in client.post(url, json={"template_id": template["id"]}, headers=teacher).json()}
        assert rows["stud2"]["outcome"] == "refused" and "instances quota" in rows["stud2"]["reason"]
    finally:
        with SessionLocal() as db:
            db.get(Tenant, "test-tenant").instance_quota = 2
            db.commit()
        _clear()
    assert client.post(url, json={"template_id": template["id"]}, headers=student).status_code == 403


def test_waiting_students_are_told_their_place(client, teacher, student, monkeypatch):
    template = _template(client, teacher)
    a = client.post("/api/v1/instances", json={"template_id": template["id"]}, headers=student).json()["id"]
    monkeypatch.setattr(queue, "waiting_provisions", lambda connection=None: [a])
    queue.announce_line()
    with SessionLocal() as db:
        assert "queue: number 1 in line" in [r.msg for r in db.query(InstanceLog).filter_by(instance_id=a)]

    def broken(connection=None):
        raise ConnectionError("redis is down")

    monkeypatch.setattr(queue, "waiting_provisions", broken)
    queue.announce_line()  # information only: never raises
    _clear()


class Node:
    """A PVE node with a VM list, enough for cloning and reconciling."""

    def __init__(self, vms, taken=0, locked=0, no_worker=0):
        self.vms, self.taken, self.locked, self.no_worker, self.calls = vms, taken, locked, no_worker, []

    def __call__(self, request):
        path = request.url.path.removeprefix("/api2/json")
        self.calls.append((request.method, path, request.content.decode()))
        ok = lambda data: httpx.Response(200, json={"data": data})  # noqa: E731
        if request.method == "POST" and self.no_worker:
            self.no_worker -= 1
            return httpx.Response(500, json={"message": "got no worker upid - start worker failed\n", "data": None})
        if path == "/cluster/nextid":
            return ok(str(200 + sum(p.endswith("/clone") for _, p, _ in self.calls)))
        if path.endswith("/clone") and self.taken:
            self.taken -= 1
            return httpx.Response(500, json={"message": "unable to create VM 200: config file already exists"})
        if path == "/nodes/pve/status":
            return ok({"memory": {"total": 128 * 2**30}})
        if path == "/nodes/pve/qemu":
            return ok(self.vms)
        if path.endswith("/status") and "/tasks/" in path and self.locked:
            self.locked -= 1
            return ok({"status": "stopped", "exitstatus": "can't lock file '/var/lock/qemu-server/lock-200.conf' - got timeout"})
        if path.endswith("/status") and "/tasks/" in path:
            return ok({"status": "stopped", "exitstatus": "OK"})
        return ok("UPID:x")

    def provider(self):
        return ProxmoxProvider(client=httpx.Client(transport=httpx.MockTransport(self), base_url="https://pve:8006/api2/json"), poll_seconds=0)


def test_lab_memory_leaves_out_the_reserve_and_other_vms():
    vms = [
        {"vmid": 1, "name": "platform", "status": "running", "maxmem": 16 * 2**30},
        {"vmid": 2, "name": "stopped-one", "status": "stopped", "maxmem": 64 * 2**30},
        {"vmid": 3, "name": "lab-1234", "status": "running", "maxmem": 2 * 2**30},  # counted by the registry
    ]
    assert Node(vms).provider().lab_memory_gb() == 128 - 16 - get_settings().host_reserved_ram_gb


def test_two_workers_given_the_same_vmid_do_not_fail_the_launch():
    # Refused at once, or inside the task when both asked in the same moment.
    assert Node([], taken=1).provider()._clone(8001, "lab-1234") == 201
    assert Node([], locked=1).provider()._clone(8001, "lab-1234") == 201
    for never in (Node([], taken=99), Node([], locked=99)):
        with pytest.raises(ProxmoxError):
            never.provider()._clone(8001, "lab-1234")


def test_a_task_proxmox_could_not_start_is_asked_for_again():
    node = Node([], no_worker=2)
    node.provider().start(200)
    assert sum(m == "POST" for m, _, _ in node.calls) == 3
    with pytest.raises(ProxmoxError, match="start worker failed"):
        Node([], no_worker=99).provider().start(200)


def test_reconcile_removes_orphans_and_frees_the_quota_of_missing_vms(client, teacher, student):
    _clear()
    template = _template(client, teacher)
    ids = [client.post("/api/v1/instances", json={"template_id": template["id"]}, headers=student).json()["id"] for _ in range(2)]
    over, missing = ids
    with SessionLocal() as db:
        db.get(Instance, over).state = InstanceState.expired
        db.commit()
        node = Node([
            {"vmid": 301, "name": over, "status": "running"},
            {"vmid": 302, "name": "lab-999999999", "status": "running"},  # not in this database
            {"vmid": 303, "name": "accounting", "status": "running"},
        ])
        node.provider().reconcile(db)
        db.commit()
        assert [p for m, p, _ in node.calls if m == "DELETE"] == ["/nodes/pve/qemu/301"]
        assert db.get(Instance, missing).state is InstanceState.expired


def test_lab_vms_get_a_processor_limit_and_yield_to_the_platform(client, teacher, student, monkeypatch):
    _clear()
    node = Node([{"vmid": 8001, "name": "debian12-min", "status": "stopped", "template": 1}])
    provider = node.provider()
    monkeypatch.setattr(provider, "_agent_ipv4", lambda *a: "10.9.0.5")
    register_provider(provider)
    try:
        template = _template(client, teacher, cpu="2")
        assert client.post("/api/v1/instances", json={"template_id": template["id"]}, headers=student).json()["state"] == "running"
    finally:
        register_provider(DemoProvider())
        _clear()
    config = next(body for m, p, body in node.calls if m == "POST" and p.endswith("/config"))
    assert "cpulimit=2.0" in config and "cpuunits=50" in config


def test_time_in_line_is_not_taken_from_the_lab(client, teacher, student, monkeypatch):
    from datetime import timedelta

    from palestrix.models import utcnow

    _clear()

    def slow(self, db, instance, template):
        instance.created_at -= timedelta(minutes=20)  # waited in line and booted
        instance.expires_at -= timedelta(minutes=20)
        instance.state = InstanceState.running

    monkeypatch.setattr(DemoProvider, "provision", slow)
    template = _template(client, teacher)
    made = client.post("/api/v1/instances", json={"template_id": template["id"]}, headers=student).json()
    with SessionLocal() as db:
        left = db.get(Instance, made["id"]).expires_at - utcnow()
    assert timedelta(minutes=59) < left <= timedelta(minutes=60)
    _clear()


def test_production_never_serves_placeholder_machines(client, teacher, student, monkeypatch):
    from palestrix import orchestration, providers

    template = _template(client, teacher)
    monkeypatch.setattr(providers, "_by_kind", dict(providers._by_kind))
    monkeypatch.setattr(get_settings(), "environment", "production")
    orchestration.activate_configured_adapters()
    refused = client.post("/api/v1/instances", json={"template_id": template["id"]}, headers=student)
    assert refused.status_code == 409 and "no active provider" in refused.json()["detail"]
