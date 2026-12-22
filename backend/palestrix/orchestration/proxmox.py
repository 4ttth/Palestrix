"""Proxmox VE adapter: real VMs cloned from admin-built templates.

Talks to the Proxmox HTTP API (``/api2/json``) with an API token — no SSH,
no shelling out to ``qm``. The flow follows docs/ephemeral-lifecycle.md §3:
clone from the named template, attach the tenant bridge, start, wait for
the QEMU guest agent to report an address, then expose either the agent's
IP (headless, ssh) or a noVNC proxy port (gui).

Idempotency is by instance id: the clone is named after the instance
(``lab-XXXX``), and stop/destroy find the VM by that name, so a retried
provision first removes its own leftover.

Activated for the "vm" kind when PALESTRIX_PROXMOX_HOST is set; otherwise
the demo provider keeps the kind. Tests inject an ``httpx.Client`` built on
a MockTransport.
"""

from __future__ import annotations

import base64
import logging
import random
import re
import time
import zlib
from urllib.parse import quote, urlparse

import httpx

from ..config import get_settings
from ..models import InstanceState
from ..providers import MissingPrivilege, add_log, connect_script
from ..tls import client_verify

logger = logging.getLogger("palestrix.proxmox")


# A guest command's stdout+stderr beyond this is refused, not parsed (roadmap M5).
AGENT_OUTPUT_CAP = 8 * 1024 * 1024

# Proxmox allows the agent 5 seconds per reply, and a reply that misses it is
# lost for good. About 2 MB takes that long, so anything that can grow is
# compressed inside the guest and fetched in pieces (agent_exec_large).
AGENT_CHUNK = 256 * 1024
AGENT_LARGE_CAP = 64 * 1024 * 1024  # uncompressed
_SPOOL = (
    'f=$(mktemp /tmp/palestrix.XXXXXX) || exit 125; set -o pipefail; '
    '"$@" | gzip -c > "$f"; code=$?; echo "$f $(stat -c %s "$f")"; exit $code'
)
_PIECE = 'dd if="$1" bs="$2" skip="$3" count=1 status=none | base64 -w0'

_AUDIT_MSG = re.compile(r"^type=EXECVE msg=audit\((\d+\.\d+):(\d+)\):")
# a1="plain" | a1=68656C6C6F (hex) | a1[0]=... (one piece of a very long argument)
_AUDIT_ARG = re.compile(r' a(\d+)(?:\[(\d+)\])?=(?:"([^"]*)"|([0-9A-F]+)(?= |$)|(\S*))')


# Only the EXECVE lines leave the guest: about a tenth of the log, so a long
# session stays under AGENT_OUTPUT_CAP. pipefail keeps ausearch's exit code.
_AUSEARCH = [
    "bash", "-o", "pipefail", "-c",
    "ausearch -k palestrix --raw | { grep '^type=EXECVE' || true; }",
]


def parse_ausearch(text: str) -> list[dict]:
    """The commands in ``ausearch --raw`` output: ``{serial, time, argv}`` each,
    in log order. A pipeline ``cat x | grep y`` is two commands.

    Raw, not ``-i``: interpreted output prints arguments bare, so ``grep
    "Failed password" log`` and ``grep Failed password log`` look the same. Raw
    output quotes a plain argument and hex-encodes any other, and splits a very
    long command over several records with the same serial."""
    found: dict[tuple[str, int], dict] = {}  # serials restart at every boot
    for line in text.splitlines():
        head = _AUDIT_MSG.match(line)
        if head is None:
            continue
        event = found.setdefault((head[1], int(head[2])), {})
        for number, piece, plain, encoded, bare in _AUDIT_ARG.findall(line[head.end():]):
            whole = bool(encoded) and len(encoded) % 2 == 0
            event.setdefault(int(number), {})[int(piece or 0)] = (
                bytes.fromhex(encoded) if whole else (encoded or plain or bare).encode()
            )
    return [
        {
            "serial": serial,
            "time": stamp,
            "argv": [
                b"".join(pieces[k] for k in sorted(pieces)).decode("utf-8", errors="replace")
                for _, pieces in sorted(event.items())
            ],
        }
        for (stamp, serial), event in found.items()
    ]


_INSTANCE_NAME = re.compile(r"(?:lab|author)-\d+")


class ProxmoxError(RuntimeError):
    pass


class ProxmoxPermissionError(ProxmoxError, MissingPrivilege):
    """A 403: the API token lacks a privilege. Proxmox names it in the reason
    phrase, e.g. "403 Permission check failed (/vms/8101, VM.Snapshot)"."""


_PRIVILEGE = re.compile(r"\b(?:VM|Datastore|Sys|SDN|Pool|Mapping)\.[A-Za-z]+(?:\.[A-Za-z]+)*")


def _clean_credential(name: str, value: str) -> str:
    """Strip whitespace and surrounding quotes from a credential setting,
    logging when anything was removed — those artifacts otherwise surface
    only as an unexplained 401 from the cluster."""
    cleaned = value.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in "\"'":
        cleaned = cleaned[1:-1].strip()
    if cleaned != value:
        logger.warning(
            "proxmox: %s carried surrounding whitespace/quotes; using the cleaned value",
            name,
        )
    return cleaned


def _fingerprint(secret: str) -> str:
    """A non-reversible fingerprint of a secret: character count plus the
    first 8 hex of its SHA-256. Safe to show the owning admin so they can
    confirm the service loaded the *same* secret that works elsewhere (curl,
    the Proxmox UI) without the platform ever echoing the secret itself. A
    mismatch means the running process is reading a different value than
    expected — a stale .env, a wrong working directory, or a systemd
    Environment= override winning over the file."""
    if not secret:
        return "empty"
    import hashlib

    digest = hashlib.sha256(secret.encode()).hexdigest()[:8]
    return f"{len(secret)}ch·{digest}"


class ProxmoxProvider:
    name = "proxmox"
    kinds = ("vm",)

    def __init__(
        self, client: httpx.Client | None = None, poll_seconds: float = 2.0
    ) -> None:
        settings = get_settings()
        self._node = settings.proxmox_node
        self._bridge = settings.proxmox_bridge
        self._iso_storage = settings.proxmox_iso_storage
        self._console_host = urlparse(settings.proxmox_host).hostname or ""
        self._timeout = settings.proxmox_timeout_seconds
        self._poll = poll_seconds
        # The classic .env paste artifacts — surrounding quotes, stray
        # whitespace — turn into an opaque "401 invalid token value!" from
        # the cluster. Strip them and say so, instead of failing silently.
        self._token_id = _clean_credential(
            "PALESTRIX_PROXMOX_TOKEN_ID", settings.proxmox_token_id
        )
        secret = _clean_credential(
            "PALESTRIX_PROXMOX_TOKEN_SECRET", settings.proxmox_token_secret
        )
        # Fingerprint (not the secret) so the connection check can prove which
        # value the process actually loaded — the decisive test when curl
        # works but the service 401s on the same-looking credential.
        self._secret_fingerprint = _fingerprint(secret)
        self._client = client or httpx.Client(
            base_url=f"{settings.proxmox_host.rstrip('/')}/api2/json",
            headers={"Authorization": f"PVEAPIToken={self._token_id}={secret}"},
            verify=client_verify(
                settings.proxmox_verify_tls, settings.proxmox_ca_bundle
            ),
            timeout=settings.proxmox_timeout_seconds,
        )

    # -- API plumbing -------------------------------------------------------------

    @staticmethod
    def _failure(resp: httpx.Response) -> str:
        """Proxmox reports auth failures in the HTTP reason phrase ("401
        invalid token value!") with an empty body — include both so errors
        never truncate to a bare status code."""
        detail = resp.text[:200].strip() or resp.reason_phrase
        return f"{resp.status_code} {detail}"

    def _refused(self, method: str, path: str, resp: httpx.Response) -> ProxmoxError:
        message = f"{method} {path} -> {self._failure(resp)}"
        if resp.status_code != 403:
            return ProxmoxError(message)
        named = list(dict.fromkeys(_PRIVILEGE.findall(f"{resp.reason_phrase} {resp.text[:500]}")))
        lacks = " or ".join(named) if named else "a privilege this call needs"
        return ProxmoxPermissionError(f"the Proxmox API token lacks {lacks} ({message})")

    def _get(self, path: str):
        resp = self._client.get(path)
        if resp.status_code >= 400:
            raise self._refused("GET", path, resp)
        return resp.json().get("data")

    def _post(self, path: str, **data):
        resp = self._client.post(path, data=data or None)
        for _ in range(3):
            # A busy node now and then cannot fork the task's process. Nothing
            # was started, so asking again is safe.
            if resp.status_code != 500 or "start worker failed" not in resp.text:
                break
            time.sleep(self._poll)
            resp = self._client.post(path, data=data or None)
        if resp.status_code >= 400:
            raise self._refused("POST", path, resp)
        return resp.json().get("data")

    def _delete(self, path: str):
        resp = self._client.delete(path)
        if resp.status_code >= 400:
            raise self._refused("DELETE", path, resp)
        return resp.json().get("data")

    def _wait_task(self, upid: str) -> None:
        """Proxmox mutations return a task UPID; poll it to completion."""
        deadline = time.monotonic() + self._timeout
        path = f"/nodes/{self._node}/tasks/{quote(upid, safe='')}/status"
        while True:
            status = self._get(path) or {}
            if status.get("status") == "stopped":
                if status.get("exitstatus") != "OK":
                    raise ProxmoxError(f"task {upid} failed: {status.get('exitstatus')}")
                return
            if time.monotonic() >= deadline:
                raise ProxmoxError(f"task {upid} timed out")
            time.sleep(self._poll)

    def _vm_by_name(self, name: str) -> dict | None:
        for vm in self._get(f"/nodes/{self._node}/qemu") or []:
            if vm.get("name") == name:
                return vm
        return None

    def _agent_ipv4(self, vmid: int, tenant_cidr: str = "") -> str:
        """Poll the guest agent for the instance's real IPv4. The agent needs
        a little while after boot; 500s until then are expected.

        Address selection matters: a VM whose tenant VLAN has no DHCP boots
        with a ``169.254.x`` APIPA (link-local) address, which is useless for
        SSH — publishing it is the classic "connects to APIPA instead of the
        private IP" bug. So link-local, loopback, and Docker/CNI ranges are
        skipped, and when the tenant's CIDR is known its address is preferred
        over any other NIC. If only an APIPA address ever appears, we keep
        waiting (then time out) rather than hand back an unreachable one —
        the real fix is DHCP on the tenant segment (docs/lab-networking.md)."""
        import ipaddress

        subnet = None
        if tenant_cidr:
            try:
                subnet = ipaddress.ip_network(tenant_cidr, strict=False)
            except ValueError:
                subnet = None

        deadline = time.monotonic() + self._timeout
        path = f"/nodes/{self._node}/qemu/{vmid}/agent/network-get-interfaces"
        while True:
            routable = []  # non-loopback, non-link-local IPv4s seen this poll
            try:
                data = self._get(path) or {}
                for iface in data.get("result", []):
                    if iface.get("name") in ("lo", "Loopback"):
                        continue
                    for addr in iface.get("ip-addresses", []):
                        if addr.get("ip-address-type") != "ipv4":
                            continue
                        ip = addr.get("ip-address", "")
                        try:
                            parsed = ipaddress.ip_address(ip)
                        except ValueError:
                            continue
                        if parsed.is_loopback or parsed.is_link_local:
                            continue  # 127.* and 169.254.* are never SSH targets
                        routable.append((ip, parsed))
            except ProxmoxError:
                pass  # agent not up yet
            if routable:
                # A multi-NIC VM: the tenant-subnet address wins; otherwise the
                # first routable NIC is the lab interface.
                if subnet is not None:
                    for ip, parsed in routable:
                        if parsed in subnet:
                            return ip
                return routable[0][0]
            # Only loopback/link-local so far — the VM has no real lease yet
            # (or the tenant VLAN has no DHCP). Wait; do not publish APIPA.
            if time.monotonic() >= deadline:
                raise ProxmoxError(
                    f"guest agent on vmid {vmid} reported no usable IPv4 "
                    "(only loopback/link-local — is DHCP running on the tenant "
                    "VLAN? see docs/lab-networking.md)"
                )
            time.sleep(self._poll)

    # -- provider contract ----------------------------------------------------------

    def provision(self, db, instance, template) -> None:
        add_log(db, instance.id, f"queue: job accepted (tenant {instance.tenant_id})")

        source = self._vm_by_name(template.vm_template or "")
        if source is None or not source.get("template"):
            raise ProxmoxError(f"no VM template named '{template.vm_template}' on {self._node}")

        # Idempotent by instance id: a retry replaces its own leftover clone.
        leftover = self._vm_by_name(instance.id)
        if leftover:
            add_log(db, instance.id, "proxmox: replacing leftover VM from a prior attempt", level="warn")
            self._remove_vmid(int(leftover["vmid"]))

        add_log(db, instance.id, f"proxmox: cloning template {template.vm_template} (vmid {source['vmid']})")
        vmid = self._clone(int(source["vmid"]), instance.id)
        add_log(db, instance.id, f"proxmox: cloned as vmid {vmid}")

        # The tenant fixes the network: its VLAN tag rides the trunk bridge,
        # so instances of different tenants can never share a segment
        # (docs/ephemeral-lifecycle.md §Multitenancy invariants).
        from ..models import Tenant

        tenant = db.get(Tenant, instance.tenant_id)
        net0 = f"virtio,bridge={self._bridge}"
        if tenant is not None and tenant.vlan_id:
            net0 += f",tag={tenant.vlan_id}"
            add_log(
                db,
                instance.id,
                f"network: attached to bridge {self._bridge}, vlan {tenant.vlan_id}",
            )
        else:
            add_log(db, instance.id, f"network: attached to bridge {self._bridge}")

        # Size the clone to what the template declares. A clone otherwise
        # inherits the golden image's cores and memory, so a lab published as
        # 1 vCPU / 1 GB could boot as whatever the admin happened to build --
        # and tenant quota (api/instances.py) would still charge the declared
        # figure. Setting them here makes the declaration binding instead of
        # advisory, which is the whole point of declaring it.
        config = {"net0": net0}
        settings = get_settings()
        if settings.proxmox_lab_cpuunits:
            config["cpuunits"] = settings.proxmox_lab_cpuunits
        if template.cpu:
            config["cores"] = template.cpu
            if settings.proxmox_lab_cpulimit_per_vcpu:
                config["cpulimit"] = round(template.cpu * settings.proxmox_lab_cpulimit_per_vcpu, 2)
        if template.ram_gb:
            config["memory"] = template.ram_gb * 1024  # Proxmox wants MiB
        self._post(f"/nodes/{self._node}/qemu/{vmid}/config", **config)
        if "cores" in config or "memory" in config:
            add_log(
                db,
                instance.id,
                f"vm: sized to {template.cpu or 'template'} vCPU, "
                f"{template.ram_gb or 'template'} GB RAM",
            )

        self.start(vmid)
        add_log(db, instance.id, "vm: started, waiting for guest agent heartbeat")

        instance.node = self._node
        if template.access_mode == "gui":
            vnc = self._post(f"/nodes/{self._node}/qemu/{vmid}/vncproxy", websocket=1) or {}
            instance.host = self._console_host
            instance.port = int(vnc.get("port", 0))
            instance.proto = "vnc"
            add_log(db, instance.id, f"console: noVNC proxy on {instance.host}:{instance.port}")
        else:
            instance.host = self._agent_ipv4(
                vmid, tenant.network_cidr if tenant is not None else ""
            )
            instance.port = 22
            instance.proto = "ssh"
        instance.state = InstanceState.running
        add_log(
            db,
            instance.id,
            f"instance running, {instance.proto} exposed on {instance.host}:{instance.port}",
            level="ok",
        )

    def read_files(self, db, instance, paths: list[str]) -> dict[str, str | None]:
        """Automated-checking probe: read files through the QEMU guest agent
        (``agent/file-read``, the same agent that reports the VM's address)
        and hash the content locally. A path the agent cannot read — missing
        file, unreadable — reads as absent; a VM that is gone is an error."""
        import hashlib

        vm = self._vm_by_name(instance.id)
        if vm is None:
            raise ProxmoxError("vm not found for grading probe")
        observed: dict[str, str | None] = {}
        for path in paths:
            try:
                data = self._get(
                    f"/nodes/{self._node}/qemu/{vm['vmid']}/agent/file-read"
                    f"?file={quote(path, safe='')}"
                )
            except ProxmoxError:
                observed[path] = None
                continue
            content = (data or {}).get("content")
            observed[path] = (
                hashlib.sha256(content.encode()).hexdigest()
                if content is not None
                else None
            )
        return observed

    def stop(self, db, instance) -> None:
        vm = self._vm_by_name(instance.id)
        if vm is None:
            return
        upid = self._post(f"/nodes/{self._node}/qemu/{vm['vmid']}/status/stop")
        self._wait_task(upid)
        add_log(db, instance.id, "vm: stopped", level="warn")

    def destroy(self, db, instance) -> None:
        vm = self._vm_by_name(instance.id)
        if vm is None:
            add_log(db, instance.id, "vm: already gone", level="warn")
            return
        self._remove_vmid(int(vm["vmid"]))
        add_log(db, instance.id, "vm: stopped and destroyed", level="warn")

    def _clone(self, source: int, name: str) -> int:
        """Clone into the next free VMID and wait for it. Two workers can be
        given the same number. Proxmox refuses the second either at once ("already
        exists") or, when both ask in the same moment, inside the task ("can't
        lock file"). Either way another number is the answer, not a failed lab."""
        for attempt in range(10):
            vmid = int(self._get("/cluster/nextid"))
            try:
                self._wait_task(self._post(f"/nodes/{self._node}/qemu/{source}/clone", newid=vmid, name=name))
                return vmid
            except ProxmoxError as exc:
                taken = any(sign in str(exc).lower() for sign in ("exist", "can't lock file"))
                if not taken or attempt == 9:
                    raise
                time.sleep(self._poll * random.uniform(0.5, 1.5))  # so two workers fall out of step
        raise ProxmoxError("no free VMID")  # unreachable; keeps the type checker honest

    def lab_memory_gb(self) -> float:
        """Memory this node has for labs: all of it, less the reserve and less
        what running VMs that are not labs were given."""
        total = int((self._get(f"/nodes/{self._node}/status") or {})["memory"]["total"])
        others = sum(
            int(vm.get("maxmem") or 0)
            for vm in self._get(f"/nodes/{self._node}/qemu") or []
            if vm.get("status") == "running" and not _INSTANCE_NAME.fullmatch(vm.get("name") or "")
        )
        return (total - others) / 2**30 - get_settings().host_reserved_ram_gb

    def reconcile(self, db) -> None:
        """Compare the node with the registry, both ways: a lab VM whose
        instance is over is removed, and a running instance whose VM is gone is
        expired so it stops holding quota. A VM this database never heard of is
        left alone: it may belong to another deployment on the same node."""
        from sqlalchemy import select

        from ..models import ACTIVE_STATES, Instance, LabTemplate

        vms = self._get(f"/nodes/{self._node}/qemu")
        if vms is None:
            return
        names = {vm.get("name"): int(vm["vmid"]) for vm in vms if _INSTANCE_NAME.fullmatch(vm.get("name") or "")}
        for name, vmid in sorted(names.items()):
            row = db.get(Instance, name)
            if row is None or row.state in ACTIVE_STATES or (row.purpose or "lab") != "lab":
                continue
            logger.warning("reconcile: removing orphan VM %s (vmid %s)", name, vmid)
            self._remove_vmid(vmid)
            add_log(db, name, f"reconcile: leftover VM {vmid} removed", level="warn")
        running = select(Instance).join(LabTemplate, LabTemplate.id == Instance.template_id).where(
            Instance.state == InstanceState.running, LabTemplate.kind.in_(self.kinds), Instance.purpose == "lab"
        )
        for row in db.scalars(running).all():
            if row.id not in names:
                add_log(db, row.id, "reconcile: VM missing; marking expired", level="warn")
                row.state = InstanceState.expired

    # -- authoring calls (roadmap M5) ----------------------------------------------

    def lab_address(self, db, instance) -> tuple[str, int]:
        """Where a neighbour would find this lab (the Track A isolation probe)."""
        return instance.host, instance.port

    def can_connect(self, db, instance, host: str, port: int) -> bool:
        """Whether a program inside the lab can open a TCP connection."""
        _, out, _ = self.agent_exec(self.vmid_for(instance), ["/bin/sh", "-c", connect_script(host, port)])
        return out.strip() == "open"

    def vmid_for(self, instance) -> int:
        """The Proxmox VMID behind an instance (clones are named by instance id)."""
        vm = self._vm_by_name(instance.id)
        if vm is None:
            raise ProxmoxError(f"no VM named {instance.id} on {self._node}")
        return int(vm["vmid"])

    def start(self, vmid: int) -> None:
        upid = self._post(f"/nodes/{self._node}/qemu/{vmid}/status/start")
        self._wait_task(upid)

    def snapshot(self, vmid: int, name: str, description: str = "") -> None:
        """Disk-only snapshot (no RAM state): fast, and all authoring needs."""
        data = {"snapname": name, "vmstate": 0}
        if description:
            data["description"] = description
        self._wait_task(self._post(f"/nodes/{self._node}/qemu/{vmid}/snapshot", **data))

    def rollback(self, vmid: int, name: str) -> None:
        self._wait_task(
            self._post(f"/nodes/{self._node}/qemu/{vmid}/snapshot/{quote(name, safe='')}/rollback")
        )

    def delete_snapshot(self, vmid: int, name: str) -> None:
        self._wait_task(
            self._delete(f"/nodes/{self._node}/qemu/{vmid}/snapshot/{quote(name, safe='')}")
        )

    def clone_from_snapshot(self, src_vmid: int, snapname: str, newid: int, name: str) -> None:
        """A full (independent) clone of the VM as it was at ``snapname``."""
        self._wait_task(
            self._post(
                f"/nodes/{self._node}/qemu/{src_vmid}/clone",
                newid=newid, name=name, full=1, snapname=snapname,
            )
        )

    def discard_clone(self, vmid: int, name: str) -> None:
        """Remove a half-built clone. The name must still match, so a reused
        VMID can never cost someone else their VM."""
        vm = self._vm_by_name(name)
        if vm is not None and int(vm["vmid"]) == vmid:
            self._remove_vmid(vmid)

    def convert_to_template(self, vmid: int) -> None:
        result = self._post(f"/nodes/{self._node}/qemu/{vmid}/template")
        if isinstance(result, str) and result.startswith("UPID:"):
            self._wait_task(result)  # PVE 7+ runs the conversion as a task

    def agent_exec(self, vmid: int, argv: list[str], timeout: float = 60.0) -> tuple[int, str, str]:
        """Run a command in the guest through the QEMU agent and wait for it.

        Returns (exit code, stdout, stderr). Needs ``VM.GuestAgent.Unrestricted``
        on PVE 9 (``VM.Monitor`` on PVE 8). Truncated or oversized output is an
        error rather than a silently partial result: callers parse it."""
        started = self._post(f"/nodes/{self._node}/qemu/{vmid}/agent/exec", command=list(argv)) or {}
        pid = started.get("pid")
        if pid is None:
            raise ProxmoxError(f"agent exec of {argv[0]!r} returned no pid")
        deadline = time.monotonic() + timeout
        path = f"/nodes/{self._node}/qemu/{vmid}/agent/exec-status?pid={pid}"
        while True:
            try:
                status = self._get(path) or {}
            except ProxmoxError as exc:
                if "got timeout" not in str(exc):
                    raise
                status = {}  # a busy guest missed one poll; ask again
            if status.get("exited"):
                break
            if time.monotonic() >= deadline:
                raise ProxmoxError(f"agent exec of {argv[0]!r} timed out after {timeout:.0f}s")
            time.sleep(self._poll)
        if status.get("out-truncated") or status.get("err-truncated"):
            raise ProxmoxError(f"agent exec of {argv[0]!r}: output truncated by the guest agent")
        out, err = status.get("out-data") or "", status.get("err-data") or ""
        if len(out) + len(err) > AGENT_OUTPUT_CAP:
            raise ProxmoxError(f"agent exec of {argv[0]!r}: output over {AGENT_OUTPUT_CAP // (1024 * 1024)} MB")
        return int(status.get("exitcode", 0)), out, err

    def agent_exec_large(self, vmid: int, argv: list[str], timeout: float = 60.0) -> tuple[int, str, str]:
        """``agent_exec`` for output that may run to megabytes. Same result."""
        code, spool, err = self.agent_exec(vmid, ["bash", "-c", _SPOOL, "palestrix", *argv], timeout)
        path, _, size = spool.strip().partition(" ")
        if not path.startswith("/tmp/palestrix."):
            raise ProxmoxError(f"agent exec of {argv[0]!r}: could not store its output in the guest ({err[:200]})")
        try:
            packed = b""
            for piece in range(-(-int(size) // AGENT_CHUNK)):
                got, text, why = self.agent_exec(
                    vmid, ["bash", "-c", _PIECE, "palestrix", path, str(AGENT_CHUNK), str(piece)]
                )
                if got != 0:
                    raise ProxmoxError(f"agent exec of {argv[0]!r}: reading its output failed: {why[:200]}")
                packed += base64.b64decode(text)
        finally:
            self.agent_exec(vmid, ["rm", "-f", path])
        if len(packed) != int(size):
            raise ProxmoxError(f"agent exec of {argv[0]!r}: got {len(packed)} of {size} bytes of output")
        unpack = zlib.decompressobj(wbits=31)  # gzip
        out = unpack.decompress(packed, AGENT_LARGE_CAP)
        if unpack.unconsumed_tail:
            raise ProxmoxError(f"agent exec of {argv[0]!r}: output over {AGENT_LARGE_CAP // (1024 * 1024)} MB")
        return code, out.decode("utf-8", errors="replace"), err

    def shutdown(self, vmid: int) -> None:
        """Graceful guest shutdown (ACPI), waited for."""
        self._wait_task(self._post(f"/nodes/{self._node}/qemu/{vmid}/status/shutdown"))

    def free_vmid(self, lo: int, hi: int) -> int:
        """The lowest unused VMID in ``[lo, hi]`` across the cluster."""
        used = {int(r["vmid"]) for r in (self._get("/cluster/resources?type=vm") or []) if "vmid" in r}
        for vmid in range(lo, hi + 1):
            if vmid not in used:
                return vmid
        raise ProxmoxError(f"no free VMID left in {lo}-{hi}")

    def file_read(self, vmid: int, path: str) -> dict:
        """A guest file's content through the agent (``agent/file-read``, which
        returns at most 16 MiB and says when it truncated)."""
        data = self._get(f"/nodes/{self._node}/qemu/{vmid}/agent/file-read?file={quote(path, safe='')}") or {}
        return {"content": data.get("content"), "truncated": bool(data.get("truncated"))}

    def read_commands(self, db, instance) -> list[dict]:
        """Every command a logged-in human ran in the guest, from auditd
        (roadmap D2): the authoring template and audited student templates
        carry an execve rule keyed ``palestrix``. ``ausearch`` exits 1 with
        "<no matches>" when nothing has run yet, which is an empty list."""
        vm = self._vm_by_name(instance.id)
        if vm is None:
            raise ProxmoxError("vm not found for command probe")
        code, out, err = self.agent_exec_large(int(vm["vmid"]), _AUSEARCH, timeout=120)
        if code != 0 and "no matches" in (out + err).lower():
            return []
        if code != 0:
            raise ProxmoxError(f"ausearch failed ({code}): {(err or out)[:200]}")
        return parse_ausearch(out)

    def check(self) -> str:
        """Connectivity self-test for the admin console: round-trips the API
        with the configured token and node — the exact auth the provisioner
        uses — and reports what it can see. Raises ProxmoxError carrying the
        authenticating identity plus Proxmox's own status line (401 invalid
        token, 403 permission check failed, ...) so the console shows both
        what was tried and why it was refused."""
        who = self._token_id or "<no token configured>"
        # secret {len}ch·{hash8}: compare against your working credential —
        #   printf '%s' 'YOUR-SECRET' | sha256sum | cut -c1-8
        # A mismatch means this process loaded a different secret than the
        # one that works (stale .env / wrong CWD / systemd Environment=).
        ident = f"{who} (secret {self._secret_fingerprint})"
        try:
            version = self._get("/version") or {}
            vms = self._get(f"/nodes/{self._node}/qemu") or []
        except ProxmoxError as exc:
            raise ProxmoxError(f"as {ident}: {exc}") from exc
        templates = sum(1 for vm in vms if vm.get("template"))
        summary = (
            f"Proxmox VE {version.get('version', '?')} reachable as {ident}; "
            f"node {self._node}: {len(vms)} VMs visible, {templates} templates"
        )
        missing = self._missing_authoring_privileges()
        if missing:
            summary += (
                "; lab authoring needs " + ", ".join(missing)
                + " on /vms (see docs/install-usecase-a-baremetal.md)"
            )
        return summary

    def _missing_authoring_privileges(self) -> list[str]:
        """Authoring snapshots VMs and runs commands through the guest agent.
        Reports the privileges the token lacks; an API that cannot answer the
        question (older PVE, restricted token) reports nothing rather than a
        false alarm."""
        try:
            perms = self._get("/access/permissions?path=/vms") or {}
        except ProxmoxError:
            return []
        held: set[str] = set()
        for privs in perms.values():
            if isinstance(privs, dict):
                held.update(k for k, v in privs.items() if v)
        needed = ["VM.Snapshot"]
        if "VM.GuestAgent.Unrestricted" not in held and "VM.Monitor" not in held:
            needed.append("VM.GuestAgent.Unrestricted")
        return [p for p in needed if p not in held]

    def upload_iso(self, filename: str, data) -> str:
        """Forward an admin-uploaded ISO to the cluster's ISO storage
        (``POST /nodes/{node}/storage/{storage}/upload``), so templates can
        be built from it without touching the Proxmox UI — the Phase 7
        hardened-runbook path (docs/usecase-a-baremetal.md §Layer 1 step 5).

        ``data`` may be bytes or a seekable binary file object; file objects
        are streamed so multi-GB ISOs never sit in memory whole."""
        resp = self._client.post(
            f"/nodes/{self._node}/storage/{self._iso_storage}/upload",
            data={"content": "iso"},
            files={"filename": (filename, data, "application/x-iso9660-image")},
            # A multi-GB ISO outlives the default API timeout; only the
            # read/write legs need the headroom.
            timeout=httpx.Timeout(self._timeout, read=3600.0, write=3600.0),
        )
        if resp.status_code >= 400:
            raise ProxmoxError(
                f"iso upload -> {self._failure(resp)}"
            )
        upid = resp.json().get("data")
        if upid:
            self._wait_task(upid)
        return f"{self._iso_storage}:iso/{filename}"

    def list_isos(self) -> list[dict]:
        """The ISOs the cluster already has, from
        ``GET /nodes/{node}/storage/{storage}/content?content=iso``.

        The admin console used to list only Palestrix's own object-storage
        bucket, so a cluster full of ISOs downloaded through the Proxmox UI
        read as "No ISOs stored" — the upload path forwarded *to* the
        cluster but nothing ever read *back* from it. Provisioning picks a
        boot image from what Proxmox can actually attach, so the cluster is
        the list that matters.

        Returns the adapter-neutral shape the admin endpoint merges into
        ``StoredObjectOut``: volid as the key, size in bytes, no mtime
        (Proxmox reports ``ctime`` only for some storage types, so the
        caller treats it as optional)."""
        rows = self._get(
            f"/nodes/{self._node}/storage/{self._iso_storage}/content"
            "?content=iso"
        ) or []
        out = []
        for row in rows:
            volid = row.get("volid")
            if not volid:
                continue
            out.append(
                {
                    "key": volid,
                    "size": int(row.get("size") or 0),
                    "ctime": row.get("ctime"),
                }
            )
        out.sort(key=lambda r: r["key"].lower())
        return out

    def list_vm_templates(self) -> list[dict]:
        """The VM templates on the node, for the lab-template picker.

        A teacher publishing a lab has to name a ``vm_template``, and until
        now that was a free-text box whose correct values lived only in a
        runbook — a typo surfaced as a provisioning failure minutes later,
        on the student's screen. This lets the UI offer the real list."""
        vms = self._get(f"/nodes/{self._node}/qemu") or []
        out = [
            {
                "name": vm.get("name") or str(vm.get("vmid")),
                "vmid": int(vm.get("vmid")),
                "cpu": int(vm.get("cpus") or 0),
                "ram_mb": int((vm.get("maxmem") or 0) // (1024 * 1024)),
            }
            for vm in vms
            if vm.get("template")
        ]
        out.sort(key=lambda r: r["name"].lower())
        return out

    def _remove_vmid(self, vmid: int) -> None:
        try:
            upid = self._post(f"/nodes/{self._node}/qemu/{vmid}/status/stop")
            self._wait_task(upid)
        except ProxmoxError as exc:
            logger.warning("proxmox: stop before destroy failed for %s: %s", vmid, exc)
        upid = self._delete(f"/nodes/{self._node}/qemu/{vmid}")
        self._wait_task(upid)
