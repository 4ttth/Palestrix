"""The VirtualBox demo adapter against a recorded VBoxManage (PLAN.md W5.5)."""

import pytest

from palestrix.config import get_settings
from palestrix.db import SessionLocal
from palestrix.models import Instance, InstanceLog, InstanceState, Tenant
from palestrix.orchestration.virtualbox import VirtualBoxError, VirtualBoxProvider
from palestrix.providers import DemoProvider, register_provider

TEMPLATE = "debian12-lab"


class FakeVBox:
    def __init__(self, acpi_works=True):
        self.vms = {TEMPLATE: "poweroff", "My Windows VM": "running", "palestrix-notes": "poweroff"}
        self.calls: list[list[str]] = []
        self.acpi_works = acpi_works

    def __call__(self, args):
        self.calls.append(args)
        match args:
            case ["--version"]:
                return "7.1.4r165100\n"
            case ["list", "vms"]:
                return "".join(f'"{n}" {{00000000-0000-4000-8000-{i:012d}}}\n' for i, n in enumerate(self.vms))
            case ["clonevm", source, "--name", name, "--register", *_]:
                assert source in self.vms and name not in self.vms
                self.vms[name] = "poweroff"
            case ["showvminfo", name, "--machinereadable"]:
                return f'name="{name}"\nVMState="{self.vms[name]}"\nVMStateChangeTime="2026-12-22T00:00:00"\n'
            case ["startvm", name, "--type", "headless"]:
                self.vms[name] = "running"
            case ["controlvm", name, "acpipowerbutton"]:
                if self.acpi_works:
                    self.vms[name] = "poweroff"
            case ["controlvm", name, "poweroff"]:
                self.vms[name] = "poweroff"
            case ["unregistervm", name, "--delete"]:
                assert self.vms[name] == "poweroff"  # VirtualBox refuses otherwise
                del self.vms[name]
            case ["modifyvm", *_] | ["guestproperty", "set", *_]:
                pass
            case _:
                raise AssertionError(f"unexpected VBoxManage call {args}")
        return ""

    def made(self, verb):
        return [c for c in self.calls if c[0] == verb]


@pytest.fixture()
def settings(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "virtualbox_boot_timeout_seconds", 0)
    monkeypatch.setattr(s, "virtualbox_stop_timeout_seconds", 0)
    return s


@pytest.fixture()
def lab(client, teacher, student, settings):
    """A running lab served by the adapter, plus the pieces to poke at it."""
    vbox = FakeVBox()
    provider = VirtualBoxProvider(vbox, ready=lambda port: True, free_port=lambda: 40022, poll_seconds=0)
    register_provider(provider)
    import uuid

    made = client.post(
        "/api/v1/labs/templates",
        data={"slug": f"vbox-{uuid.uuid4().hex[:6]}:1.0", "title": "VBox", "kind": "vm", "access_mode": "no-gui",
              "vm_template": TEMPLATE, "cpu": "2", "ram_gb": "1", "ttl_minutes_default": "60", "ttl_minutes_max": "120"},
        headers=teacher,
    )
    assert made.status_code == 201, made.text
    out = client.post("/api/v1/instances", json={"template_id": made.json()["id"]}, headers=student).json()
    yield vbox, provider, out
    client.delete(f"/api/v1/instances/{out['id']}", headers=student)
    register_provider(DemoProvider())


def _logs(instance_id):
    with SessionLocal() as db:
        return [row.msg for row in db.query(InstanceLog).filter_by(instance_id=instance_id)]


def test_provision_clones_sizes_isolates_and_exposes_ssh(lab):
    vbox, _, out = lab
    assert (out["state"], out["host"], out["port"], out["proto"]) == ("running", "127.0.0.1", 40022, "ssh")
    vm = f"palestrix-{out['id']}"
    assert vbox.made("clonevm") == [["clonevm", TEMPLATE, "--name", vm, "--register"]]
    (modify,) = vbox.made("modifyvm")
    options = dict(zip(modify[2::2], modify[3::2]))
    assert (options["--cpus"], options["--memory"]) == ("2", "1024")
    assert options["--natpf1"] == "palestrix-ssh,tcp,127.0.0.1,40022,,22"
    assert (options["--nic2"], options["--intnet2"]) == ("intnet", "palestrix-test-tenant")
    assert any("no VLAN" in line for line in _logs(out["id"]))


def test_linked_clone_when_a_snapshot_is_configured(lab, settings, monkeypatch):
    vbox, provider, out = lab
    monkeypatch.setattr(settings, "virtualbox_snapshot", "base")
    vbox.calls.clear()
    with SessionLocal() as db:
        row = db.get(Instance, out["id"])
        from palestrix.models import LabTemplate

        provider.provision(db, row, db.get(LabTemplate, row.template_id))
        db.commit()
    # The same instance id again: the leftover went first, so there is still one VM.
    assert [c[:2] for c in vbox.calls if c[0] in ("unregistervm", "clonevm")] == [
        ["unregistervm", f"palestrix-{out['id']}"], ["clonevm", TEMPLATE],
    ]
    assert vbox.made("clonevm")[0][-4:] == ["--snapshot", "base", "--options", "link"]


def test_stop_asks_politely_then_powers_off(client, student, lab):
    vbox, _, out = lab
    vbox.acpi_works = False
    assert client.post(f"/api/v1/instances/{out['id']}/stop", headers=student).json()["state"] == "stopped"
    assert [c[2] for c in vbox.made("controlvm")] == ["acpipowerbutton", "poweroff"]


def test_destroy_deletes_only_its_own_vm(client, student, lab):
    vbox, _, out = lab
    client.delete(f"/api/v1/instances/{out['id']}", headers=student)
    assert set(vbox.vms) == {TEMPLATE, "My Windows VM", "palestrix-notes"}


def test_reconcile_removes_finished_labs_and_leaves_strangers(lab):
    vbox, provider, out = lab
    vbox.vms["palestrix-lab-999999999"] = "running"  # another database's lab
    with SessionLocal() as db:
        provider.reconcile(db)
        assert f"palestrix-{out['id']}" in vbox.vms  # still active
        db.get(Instance, out["id"]).state = InstanceState.expired
        db.commit()
        provider.reconcile(db)
    assert set(vbox.vms) == {TEMPLATE, "My Windows VM", "palestrix-notes", "palestrix-lab-999999999"}

    with SessionLocal() as db:
        db.get(Instance, out["id"]).state = InstanceState.running
        db.commit()
        provider.reconcile(db)  # the VM is gone, so the row cannot stay running
        db.commit()
        assert db.get(Instance, out["id"]).state is InstanceState.expired


def test_failures_say_what_is_wrong(lab):
    _, _, out = lab
    from types import SimpleNamespace

    late = VirtualBoxProvider(FakeVBox(), ready=lambda port: False, free_port=lambda: 1, poll_seconds=0)
    with SessionLocal() as db:
        row = db.get(Instance, out["id"])
        ask = lambda **kw: SimpleNamespace(**{"access_mode": "no-gui", "vm_template": TEMPLATE, "cpu": 1, "ram_gb": 1, **kw})  # noqa: E731
        with pytest.raises(VirtualBoxError, match="SSH did not answer"):
            late.provision(db, row, ask())
        with pytest.raises(VirtualBoxError, match="no VirtualBox VM named 'gone'"):
            late.provision(db, row, ask(vm_template="gone"))
        with pytest.raises(VirtualBoxError, match="SSH labs only"):
            late.provision(db, row, ask(access_mode="gui"))
        db.rollback()


def test_startup_refuses_both_vm_adapters(settings, monkeypatch):
    from palestrix.orchestration import activate_configured_adapters

    monkeypatch.setattr(settings, "virtualbox_enabled", True)
    monkeypatch.setattr(settings, "proxmox_host", "https://pve:8006")
    with pytest.raises(RuntimeError, match="unset one of them"):
        activate_configured_adapters()


def test_demo_tenants_show_no_vlan(client, settings, monkeypatch):
    from palestrix.tenancy import LocalCloud

    monkeypatch.setattr(settings, "virtualbox_enabled", True)
    with SessionLocal() as db:
        tenant = Tenant(id="vbox-demo", name="Demo")
        db.add(tenant)
        db.flush()
        LocalCloud().ensure_tenant(db, tenant)
        assert tenant.vlan_id is None and tenant.network_cidr
        db.rollback()
