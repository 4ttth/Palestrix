"""VirtualBox adapter: the low-spec demonstration path (PLAN.md W5, G-11).

For showing the platform on a laptop, and for nothing else: its timings are
never study data, and the Track A harness quarantines any run served by it.

Drives the ``VBoxManage`` CLI through an injectable runner, like the Docker
adapter, so tests need no VirtualBox. Each lab is a clone named
``palestrix-<instance id>``, which is what makes a repeated provision replace
its own leftover instead of adding a second VM.

Network, per VM:

- NIC 1 is NAT with one port forward from the host's loopback to the guest's
  SSH. An internal network gives the host no way in, so this is the way in.
- NIC 2 is the VirtualBox internal network ``palestrix-<tenant id>``, shared
  only by that tenant's VMs. There is no VLAN anywhere: ``tenant.vlan_id`` is
  not used, and the log says so, because a demonstration must not suggest that
  VLAN isolation was shown.
"""

from __future__ import annotations

import logging
import re
import socket
import subprocess
import time
from typing import Callable

from sqlalchemy import select

from ..config import get_settings
from ..models import ACTIVE_STATES, Instance, InstanceState, LabTemplate
from ..providers import add_log

logger = logging.getLogger("palestrix.virtualbox")

# runner(args) -> stdout text; raises VirtualBoxError on failure
Runner = Callable[[list[str]], str]

PREFIX = "palestrix-"
_VM_LINE = re.compile(r'^"(.*)" \{[0-9a-f-]+\}$')


class VirtualBoxError(RuntimeError):
    pass


def _subprocess_runner(args: list[str]) -> str:
    binary = get_settings().virtualbox_binary
    try:
        proc = subprocess.run([binary, *args], capture_output=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VirtualBoxError(f"{binary} {args[0]}: {exc}") from exc
    if proc.returncode != 0:
        raise VirtualBoxError(f"VBoxManage {args[0]} failed: {proc.stderr.decode(errors='replace').strip()[:400]}")
    return proc.stdout.decode(errors="replace")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _ssh_answers(port: int) -> bool:
    """True once the guest's SSH server greets us. VirtualBox's NAT accepts the
    connection even while the guest is still booting, so connecting is not
    enough: wait for the banner."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3) as sock:
            sock.settimeout(3)
            return sock.recv(4) == b"SSH-"
    except OSError:
        return False


class VirtualBoxProvider:
    name = "virtualbox"
    kinds = ("vm",)

    def __init__(
        self,
        runner: Runner | None = None,
        *,
        ready: Callable[[int], bool] = _ssh_answers,
        free_port: Callable[[], int] = _free_port,
        poll_seconds: float = 2.0,
    ) -> None:
        self._run = runner or _subprocess_runner
        self._ready, self._free_port, self._poll = ready, free_port, poll_seconds

    def check(self) -> str:
        """Connectivity self-test for the admin console."""
        version = self._run(["--version"]).strip()
        return f"VirtualBox {version}, {len(self._names())} VMs registered; demonstration only, never Track A data"

    # -- helpers ---------------------------------------------------------------

    def _names(self) -> list[str]:
        lines = self._run(["list", "vms"]).splitlines()
        return [m[1] for m in map(_VM_LINE.match, map(str.strip, lines)) if m]

    def _state(self, vm: str) -> str:
        for line in self._run(["showvminfo", vm, "--machinereadable"]).splitlines():
            if line.startswith("VMState="):
                return line.split("=", 1)[1].strip().strip('"')
        return "unknown"

    def _off(self, vm: str) -> bool:
        return self._state(vm) in ("poweroff", "aborted", "saved")

    def _wait(self, condition: Callable[[], bool], seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while not condition():
            if time.monotonic() >= deadline:
                return False
            time.sleep(self._poll)
        return True

    def _remove(self, vm: str) -> None:
        if not self._off(vm):
            self._run(["controlvm", vm, "poweroff"])
            # The session unlocks a moment after the VM is off, and
            # unregistervm refuses until then.
            self._wait(lambda: self._off(vm), 30)
        deadline = time.monotonic() + 15
        while True:
            try:
                self._run(["unregistervm", vm, "--delete"])
                return
            except VirtualBoxError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(self._poll)

    # -- provider contract -----------------------------------------------------

    def provision(self, db, instance, template) -> None:
        settings = get_settings()
        add_log(db, instance.id, f"queue: job accepted (tenant {instance.tenant_id})")
        if template.access_mode == "gui":
            raise VirtualBoxError("the VirtualBox demo adapter serves SSH labs only, not desktop labs")
        names = self._names()
        source = template.vm_template or ""
        if source not in names or source.startswith(PREFIX):
            raise VirtualBoxError(f"no VirtualBox VM named '{source}' to clone")
        vm = PREFIX + instance.id
        if vm in names:
            add_log(db, instance.id, "virtualbox: replacing leftover VM from a prior attempt", level="warn")
            self._remove(vm)

        clone = ["clonevm", source, "--name", vm, "--register"]
        if settings.virtualbox_snapshot:
            # A linked clone shares the template's disk: seconds, not minutes.
            clone += ["--snapshot", settings.virtualbox_snapshot, "--options", "link"]
        add_log(db, instance.id, f"virtualbox: cloning {source}")
        self._run(clone)

        port, network = self._free_port(), PREFIX + instance.tenant_id
        self._run([
            "modifyvm", vm,
            "--cpus", str(template.cpu or 1),
            "--memory", str((template.ram_gb or 1) * 1024),
            "--nic1", "nat",
            "--natpf1", f"palestrix-ssh,tcp,127.0.0.1,{port},,22",
            "--nic2", "intnet",
            "--intnet2", network,
        ])
        add_log(db, instance.id, f"network: internal network {network} (VirtualBox demo: no VLAN)")
        self._run(["startvm", vm, "--type", "headless"])
        # Guest properties belong to the running VM's store as well as its file.
        self._run(["guestproperty", "set", vm, "/PalestrIX/InstanceId", instance.id])
        add_log(db, instance.id, "vm: started, waiting for SSH")
        if not self._wait(lambda: self._ready(port), settings.virtualbox_boot_timeout_seconds):
            raise VirtualBoxError(f"the guest's SSH did not answer within {settings.virtualbox_boot_timeout_seconds:g}s")

        instance.node = "virtualbox"
        instance.host = "127.0.0.1"
        instance.port = port
        instance.proto = "ssh"
        instance.state = InstanceState.running
        add_log(db, instance.id, f"instance running, ssh exposed on 127.0.0.1:{port}", level="ok")

    def stop(self, db, instance) -> None:
        vm = PREFIX + instance.id
        if vm not in self._names() or self._off(vm):
            return
        self._run(["controlvm", vm, "acpipowerbutton"])
        if self._wait(lambda: self._off(vm), get_settings().virtualbox_stop_timeout_seconds):
            add_log(db, instance.id, "vm: stopped", level="warn")
            return
        self._run(["controlvm", vm, "poweroff"])
        add_log(db, instance.id, "vm: did not shut down in time, powered off", level="warn")

    def destroy(self, db, instance) -> None:
        vm = PREFIX + instance.id
        if vm not in self._names():
            add_log(db, instance.id, "vm: already gone", level="warn")
            return
        self._remove(vm)
        add_log(db, instance.id, "vm: powered off and deleted", level="warn")

    def reconcile(self, db) -> None:
        """Remove lab clones whose instance is over, and expire running rows
        whose VM is gone. Only names shaped like an instance id are ours: a VM
        someone happened to call ``palestrix-something`` is left alone."""
        present = set(self._names())
        for vm in sorted(present):
            if not re.fullmatch(re.escape(PREFIX) + r"lab-\d+", vm):
                continue
            row = db.get(Instance, vm.removeprefix(PREFIX))
            # No row at all means another database made it, not that it is ours.
            if row is not None and row.state not in ACTIVE_STATES:
                logger.warning("reconcile: removing orphan VM %s", vm)
                self._remove(vm)
        running = select(Instance).join(LabTemplate, LabTemplate.id == Instance.template_id).where(
            Instance.state == InstanceState.running, LabTemplate.kind.in_(self.kinds)
        )
        for row in db.scalars(running).all():
            if PREFIX + row.id not in present:
                add_log(db, row.id, "reconcile: VM missing; marking expired", level="warn")
                row.state = InstanceState.expired
