"""Docker adapter: real containers from teacher archives.

Drives the ``docker`` CLI (works identically against Docker Engine and
Docker Desktop, no daemon-socket portability problems), either against the
local daemon or, with PALESTRIX_DOCKER_HOST, against a separate machine over
SSH — the arrangement to prefer, since lab containers are vulnerable on
purpose (docs/docker-lab-host.md). The archive a teacher uploaded at publish
time is fed to ``docker build`` as the build context on stdin, so nothing is
unpacked to disk.

Idempotency is by instance id: every container carries a
``palestrix.instance=<id>`` label, and provision/stop/destroy find their
container through that label rather than remembering ids. Tenant isolation
maps to one bridge network per tenant (``net-<tenant_id>``), matching the
naming in docs/ephemeral-lifecycle.md.

Activated for the "container" kind when PALESTRIX_DOCKER_ENABLED is true;
otherwise the demo provider keeps the kind. The ``runner`` argument exists
for tests, which inject a fake in place of subprocess.
"""

from __future__ import annotations

import io
import logging
import os
import posixpath
import subprocess
import tarfile
import zipfile
from typing import BinaryIO, Callable

from ..config import get_settings
from ..models import ACTIVE_STATES, Instance, InstanceState, Tenant
from ..providers import add_log, connect_script
from ..storage import get_storage

logger = logging.getLogger("palestrix.docker")

# runner(args, input_bytes) -> stdout text; raises DockerError on failure
Runner = Callable[..., str]


class DockerError(RuntimeError):
    pass


def _subprocess_runner(args: list[str], input_bytes: bytes | None = None) -> str:
    settings = get_settings()
    env = {**os.environ, "DOCKER_HOST": settings.docker_host} if settings.docker_host else None
    try:
        proc = subprocess.run(
            [settings.docker_binary, *args],
            input=input_bytes,
            capture_output=True,
            timeout=600,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DockerError(f"docker {args[0]} did not finish: {exc}") from exc
    if proc.returncode != 0:
        raise DockerError(
            f"docker {' '.join(args[:2])} failed: "
            f"{proc.stderr.decode(errors='replace').strip()}"
        )
    return proc.stdout.decode(errors="replace")


# -- build archives ------------------------------------------------------------


def _dockerfile_folder(names: list[str]) -> str:
    """The folder holding the archive's Dockerfile ("" for the top). People
    archive the project folder as often as its contents, so the one nearest
    the top counts."""
    folders = [
        posixpath.dirname(posixpath.normpath(name))
        for name in names
        if posixpath.basename(name) == "Dockerfile"
    ]
    if not folders:
        raise DockerError("the archive has no Dockerfile")
    return min(folders, key=lambda f: (f.count("/") + 1 if f else 0, f))


def _archive_folder(fh: BinaryIO) -> tuple[str, bool]:
    """(Dockerfile's folder, whether the archive is a zip)."""
    fh.seek(0)
    if zipfile.is_zipfile(fh):
        with zipfile.ZipFile(fh) as archive:
            return _dockerfile_folder(archive.namelist()), True
    fh.seek(0)
    try:
        with tarfile.open(fileobj=fh, mode="r:*") as tar:
            return _dockerfile_folder([m.name for m in tar if m.isfile()]), False
    except (tarfile.TarError, EOFError, OSError) as exc:
        raise DockerError("the archive is not a readable .tar, .tar.gz or .zip file") from exc


def build_context(data: bytes) -> bytes:
    """What ``docker build -`` needs: a tar with the Dockerfile at its top.
    An archive that already is one passes through untouched."""
    fh = io.BytesIO(data)
    folder, zipped = _archive_folder(fh)
    if not folder and not zipped:
        return data
    prefix = f"{folder}/" if folder else ""

    def inside(name: str) -> str | None:
        name = posixpath.normpath(name)
        return name[len(prefix):] if name.startswith(prefix) and name != "." else None

    fh.seek(0)
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        if zipped:
            with zipfile.ZipFile(fh) as archive:
                for entry in archive.infolist():
                    name = inside(entry.filename)
                    if name is None or entry.is_dir():
                        continue
                    member = tarfile.TarInfo(name)
                    member.size = entry.file_size
                    member.mode = (entry.external_attr >> 16) & 0o777 or 0o644
                    with archive.open(entry) as body:
                        tar.addfile(member, body)
        else:
            with tarfile.open(fileobj=fh, mode="r:*") as source:
                for member in source:
                    name = inside(member.name)
                    if name is None:
                        continue
                    if member.islnk():
                        member.linkname = inside(member.linkname) or member.linkname
                    member.name = name
                    member.pax_headers = {}
                    tar.addfile(member, source.extractfile(member) if member.isreg() else None)
    return out.getvalue()


# -- published ports -------------------------------------------------------------

_PROTO_BY_PORT = {
    22: "ssh", 2222: "ssh",
    80: "http", 3000: "http", 5000: "http", 8000: "http", 8080: "http", 8888: "http",
    443: "https", 8443: "https",
    5900: "vnc", 5901: "vnc",
}


def pick_endpoint(port_output: str, gui: bool) -> tuple[str, int]:
    """(protocol, published port) a student should use, from ``docker port``
    lines such as "22/tcp -> 0.0.0.0:49155". A desktop lab prefers its screen,
    any other lab its shell."""
    found: dict[int, int] = {}
    for line in port_output.splitlines():
        inside, arrow, outside = line.partition(" -> ")
        number, _, transport = inside.strip().partition("/")
        if arrow and transport == "tcp":
            found.setdefault(int(number), int(outside.rsplit(":", 1)[1]))
    if not found:
        raise DockerError("the image publishes no TCP port; add an EXPOSE line to its Dockerfile")
    order = ("vnc", "https", "http", "ssh", "tcp") if gui else ("ssh", "https", "http", "vnc", "tcp")
    inner = min(found, key=lambda p: (order.index(_PROTO_BY_PORT.get(p, "tcp")), p))
    return _PROTO_BY_PORT.get(inner, "tcp"), found[inner]


class DockerProvider:
    name = "docker"
    kinds = ("container",)

    def __init__(self, runner: Runner | None = None) -> None:
        self._run = runner or _subprocess_runner

    def check(self) -> str:
        """Connectivity self-test for the admin console: asks the daemon for
        its version over the same CLI path provisioning uses. Raises
        DockerError with the CLI's stderr when the daemon is unreachable."""
        version = self._run(["version", "--format", "{{.Server.Version}}"]).strip()
        return f"docker daemon reachable, server version {version or 'unknown'}"

    def lab_memory_gb(self) -> float:
        """Memory the Docker host has for labs, after its reserve."""
        settings = get_settings()
        reserve = settings.docker_reserved_ram_gb
        total = int(self._run(["info", "--format", "{{.MemTotal}}"]).strip())
        return total / 2**30 - (settings.host_reserved_ram_gb if reserve is None else reserve)

    def check_archive(self, fh: BinaryIO) -> None:
        """Refuse at publish what could never build, rather than at the first
        student's launch."""
        _archive_folder(fh)
        fh.seek(0)

    # -- helpers ---------------------------------------------------------------

    def _container_for(self, instance_id: str) -> str | None:
        out = self._run(
            ["ps", "-aq", "--filter", f"label=palestrix.instance={instance_id}"]
        ).strip()
        return out.splitlines()[0] if out else None

    def _ensure_network(self, db, instance) -> str:
        settings = get_settings()
        net = f"{settings.docker_network_prefix}{instance.tenant_id}"
        existing = self._run(["network", "ls", "--format", "{{.Name}}"]).splitlines()
        if net not in existing:
            args = [
                "network",
                "create",
                "--driver",
                "bridge",
                "--label",
                f"palestrix.tenant={instance.tenant_id}",
            ]
            # The tenant fixes the network: its CIDR pins the bridge subnet
            # (docs/ephemeral-lifecycle.md §Multitenancy invariants).
            if not settings.docker_allow_inter_container:
                args += ["--opt", "com.docker.network.bridge.enable_icc=false"]
            tenant = db.get(Tenant, instance.tenant_id)
            if settings.docker_tenant_subnets and tenant is not None and tenant.network_cidr:
                args += ["--subnet", tenant.network_cidr]
            self._run([*args, net])
            add_log(db, instance.id, f"network: created tenant-isolated bridge {net}")
        else:
            add_log(db, instance.id, f"network: attached to tenant bridge {net}")
        return net

    def _ensure_image(self, db, instance, template) -> str:
        name, _, version = template.slug.partition(":")
        # The template id keeps a republished slug from reusing the old image.
        image = "-".join(filter(None, [f"palestrix/labs/{name}:{version or 'latest'}", (template.id or "")[:8]]))
        if self._run(["images", "-q", image]).strip():
            add_log(db, instance.id, f"docker: image {image} found in local cache")
            return image
        if not template.archive_key:
            raise DockerError("container template has no build archive")
        bucket, _, key = template.archive_key.partition("/")
        context = build_context(get_storage().get(bucket, key))
        add_log(db, instance.id, f"docker: building {image} from {template.archive_key}")
        self._run(["build", "-t", image, "-"], input_bytes=context)
        add_log(db, instance.id, f"docker: image {image} built", level="ok")
        return image

    # -- provider contract -------------------------------------------------------

    def provision(self, db, instance, template) -> None:
        settings = get_settings()
        add_log(db, instance.id, f"queue: job accepted (tenant {instance.tenant_id})")

        # Idempotent by instance id: a retry replaces the previous attempt.
        leftover = self._container_for(instance.id)
        if leftover:
            add_log(db, instance.id, "docker: replacing leftover container from a prior attempt", level="warn")
            self._run(["rm", "-f", leftover])

        net = self._ensure_network(db, instance)
        image = self._ensure_image(db, instance, template)

        # The limits are what the lab declared, the same figures admission and
        # the tenant's quota count; the settings override them for every lab.
        memory = settings.docker_memory_limit or f"{template.ram_gb or 1}g"
        cid = self._run(
            [
                "run",
                "-d",
                "--label",
                f"palestrix.instance={instance.id}",
                "--label",
                f"palestrix.tenant={instance.tenant_id}",
                "--network",
                net,
                "--memory",
                memory,
                "--memory-swap",
                memory,  # equal to --memory: no swap on top
                "--cpus",
                settings.docker_cpu_limit or str(template.cpu or 1),
                "--cpu-shares",
                str(settings.docker_cpu_shares),
                "--pids-limit",
                str(settings.docker_pids_limit),
                "--cap-drop",
                "NET_RAW",  # no spoofing a neighbour on the tenant bridge
                "-P",  # publish exposed ports on ephemeral host ports
                image,
            ]
        ).strip()
        add_log(db, instance.id, f"container: started {cid[:12]}")

        if self._run(["inspect", "-f", "{{.State.Running}}", cid]).strip() != "true":
            tail = self._run(["logs", "--tail", "5", cid]).strip()
            self._run(["rm", "-f", cid])
            raise DockerError(f"the container stopped as soon as it started. {tail}".strip())
        try:
            proto, port = pick_endpoint(self._run(["port", cid]), gui=template.access_mode == "gui")
        except DockerError:
            self._run(["rm", "-f", cid])
            raise
        instance.node = f"docker/{cid[:12]}"
        instance.host = settings.docker_host_address
        instance.port = port
        instance.proto = proto
        instance.state = InstanceState.running
        add_log(
            db,
            instance.id,
            f"instance running, {instance.proto} exposed on {instance.host}:{instance.port}",
            level="ok",
        )

    def read_files(self, db, instance, paths: list[str]) -> dict[str, str | None]:
        """Automated-checking probe: hash files inside the live container.
        One ``docker exec sha256sum`` per path; a missing file (or an exec
        against a container that is gone) reads as absent — the checker
        treats absence as its own answer, never an error."""
        cid = self._container_for(instance.id)
        if cid is None:
            raise DockerError("container not found for grading probe")
        observed: dict[str, str | None] = {}
        for path in paths:
            quoted = "'" + path.replace("'", "'\\''") + "'"
            out = self._run(
                ["exec", cid, "sh", "-c", f"sha256sum {quoted} 2>/dev/null || true"]
            ).strip()
            observed[path] = out.split()[0] if out else None
        return observed

    # -- isolation probe (Track A) -----------------------------------------------

    def lab_address(self, db, instance) -> tuple[str, int]:
        """The container's own address on its tenant bridge, and the port
        behind the one published to the student."""
        cid = self._container_for(instance.id)
        if cid is None:
            raise DockerError("container not found")
        ip = self._run(["inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", cid]).strip()
        for line in self._run(["port", cid]).splitlines():
            inner, _, outer = line.partition(" -> ")
            if outer.endswith(f":{instance.port}"):
                return ip, int(inner.split("/")[0])
        raise DockerError(f"port {instance.port} is not published")

    def can_connect(self, db, instance, host: str, port: int) -> bool:
        """Whether a program inside the lab can open a TCP connection."""
        cid = self._container_for(instance.id)
        if cid is None:
            raise DockerError("container not found")
        return self._run(["exec", cid, "sh", "-c", connect_script(host, port)]).strip() == "open"

    def stop(self, db, instance) -> None:
        cid = self._container_for(instance.id)
        if cid:
            self._run(["stop", cid])
            add_log(db, instance.id, "container: stopped", level="warn")

    def destroy(self, db, instance) -> None:
        cid = self._container_for(instance.id)
        if cid:
            self._run(["rm", "-f", cid])
            add_log(db, instance.id, "container: stopped and removed", level="warn")
        else:
            add_log(db, instance.id, "container: already gone", level="warn")

    def reconcile(self, db) -> None:
        """Orphans in both directions: labeled containers without a live
        registry row are removed; running rows without a container are marked
        expired (the 'node dies' policy — quota released, student relaunches)."""
        out = self._run(["ps", "-aq", "--filter", "label=palestrix.instance"]).strip()
        live_ids: set[str] = set()
        for cid in out.splitlines():
            iid = self._run(
                ["inspect", "-f", '{{index .Config.Labels "palestrix.instance"}}', cid]
            ).strip()
            row = db.get(Instance, iid) if iid else None
            if row is None or row.state not in ACTIVE_STATES:
                logger.warning("reconcile: removing orphan container %s (%s)", cid[:12], iid)
                self._run(["rm", "-f", cid])
            else:
                live_ids.add(iid)
        from sqlalchemy import select

        for row in db.scalars(
            select(Instance).where(Instance.state == InstanceState.running)
        ).all():
            template_kind_is_ours = row.id not in live_ids
            if template_kind_is_ours and self._owns(db, row):
                add_log(db, row.id, "reconcile: container missing; marking expired", level="warn")
                row.state = InstanceState.expired

    def _owns(self, db, instance) -> bool:
        from ..models import LabTemplate

        template = db.get(LabTemplate, instance.template_id)
        return bool(template and template.kind in self.kinds)
