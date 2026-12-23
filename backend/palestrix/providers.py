"""Instance provider registry: the first plugin extension point.

Core registers the built-in demo provider; the Phase 4 Proxmox and Docker
adapters (palestrix/orchestration/) take over their kinds when configured.
Plugins register additional providers with new kinds through
PluginContext.providers. A plugin-owned provider is only active while its
plugin is enabled.

Adapters must be idempotent by instance id (docs/ephemeral-lifecycle.md):
a re-run provision for the same instance reuses or replaces the resource,
never duplicates it. Log lines go through add_log; the API relays them to
clients over SSE, so the log rows are the live progress stream.
"""

from __future__ import annotations

import secrets
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Protocol, runtime_checkable

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from .models import Instance, LabTemplate


class MissingPrivilege(RuntimeError):
    """The backend refused a call because the platform's own credential lacks a
    permission. An administrator has to fix it, so the API answers 503 with the
    message instead of treating it as a fault in the caller's VM."""


@runtime_checkable
class InstanceProvider(Protocol):
    """The Phase 4 contract. provision() and destroy() are required; stop()
    is optional (Phase 2b plugins predate it) — core calls it through
    provider_stop(), which no-ops when absent. provision() fills the access
    fields (host/port/proto) and moves the instance to `running`."""

    name: str
    kinds: tuple[str, ...]

    def provision(
        self, db: "Session", instance: "Instance", template: "LabTemplate"
    ) -> None: ...

    def destroy(self, db: "Session", instance: "Instance") -> None: ...


def provider_stop(
    provider: InstanceProvider, db: "Session", instance: "Instance"
) -> None:
    """Graceful stop where the provider supports it; providers from the
    Phase 2b contract (provision/destroy only) just skip it."""
    stop = getattr(provider, "stop", None)
    if callable(stop):
        stop(db, instance)


@dataclass
class _Entry:
    provider: InstanceProvider
    owner_plugin: str | None  # None = core, always active


_by_kind: dict[str, _Entry] = {}
_enabled_check: Callable[[str], bool] = lambda plugin_id: False


def set_enablement_checker(fn: Callable[[str], bool]) -> None:
    """Called once by the plugin registry so provider activation follows
    plugin enablement without an import cycle."""
    global _enabled_check
    _enabled_check = fn


def register_provider(
    provider: InstanceProvider, owner_plugin: str | None = None
) -> None:
    for kind in provider.kinds:
        existing = _by_kind.get(kind)
        if existing and existing.owner_plugin != owner_plugin:
            raise ValueError(
                f"instance kind '{kind}' is already claimed by "
                f"{existing.owner_plugin or 'core'}"
            )
        _by_kind[kind] = _Entry(provider=provider, owner_plugin=owner_plugin)


def _entry_active(entry: _Entry) -> bool:
    return entry.owner_plugin is None or _enabled_check(entry.owner_plugin)


def provider_for_kind(kind: str) -> InstanceProvider | None:
    entry = _by_kind.get(kind)
    if entry is None or not _entry_active(entry):
        return None
    return entry.provider


def known_kinds() -> set[str]:
    """Kinds that can be published and launched right now."""
    return {kind for kind, entry in _by_kind.items() if _entry_active(entry)}


def active_providers() -> list[InstanceProvider]:
    """Each active provider once, even when it claims several kinds. The
    reaper's reconciliation pass walks these."""
    seen: list[InstanceProvider] = []
    for entry in _by_kind.values():
        if _entry_active(entry) and entry.provider not in seen:
            seen.append(entry.provider)
    return seen


_live: ContextVar[bool] = ContextVar("palestrix_live_logs", default=False)


@contextmanager
def live_logs():
    """Inside this block every add_log commits, so people following the log
    stream see each step as it happens instead of all of them at the end. Only
    for jobs that own their session: it commits the caller's other changes too."""
    token = _live.set(True)
    try:
        yield
    finally:
        _live.reset(token)


def drop_demo_provider() -> list[str]:
    """Take the placeholder off every kind no real adapter took over. Returns
    those kinds. Launching one then says there is no provider, instead of
    handing a student the address of a machine that does not exist."""
    kinds = [kind for kind, entry in _by_kind.items() if isinstance(entry.provider, DemoProvider)]
    for kind in kinds:
        del _by_kind[kind]
    return kinds


def add_log(db: "Session", instance_id: str, msg: str, level: str = "info") -> None:
    from .models import InstanceLog

    db.add(InstanceLog(instance_id=instance_id, msg=msg, level=level))
    if _live.get():
        db.commit()


def running_labs(db: "Session", kinds: tuple[str, ...]) -> list[str]:
    """Ids of the labs a provider should find running. A reconcile pass must
    ask this BEFORE it lists the real machines: asked afterwards, a lab that
    started in between looks like one that vanished, and is taken away from the
    student who just got it."""
    from sqlalchemy import select

    from .models import Instance, InstanceState, LabTemplate

    return list(db.scalars(
        select(Instance.id).join(LabTemplate, LabTemplate.id == Instance.template_id).where(
            Instance.state == InstanceState.running, LabTemplate.kind.in_(kinds), Instance.purpose == "lab"
        )
    ))


def expire_missing(db: "Session", expected: list[str], present, what: str) -> None:
    """Release the quota of labs whose machine is gone (the "node dies" policy)."""
    from .models import Instance, InstanceState, utcnow

    for iid in expected:
        if iid in present:
            continue
        row = db.get(Instance, iid, populate_existing=True)
        if row is None or row.state is not InstanceState.running:
            continue  # ended properly while we were looking
        add_log(db, iid, f"reconcile: {what} missing; marking expired", level="warn")
        row.state = InstanceState.expired
        row.destroyed_at = utcnow()


def connect_script(host: str, port: int) -> str:
    """Shell that prints "open" when a TCP connection succeeds. Labs differ in
    what they ship, so it takes bash or netcat, whichever is there."""
    return (
        f"if command -v bash >/dev/null; then timeout 4 bash -c '</dev/tcp/{host}/{int(port)}'; "
        f"else nc -z -w 4 {host} {int(port)} </dev/null; fi >/dev/null 2>&1 && echo open || echo closed"
    )


class DemoProvider:
    """Built-in placeholder provider: instant transitions with real registry
    side effects (states, logs, endpoints). The development and test default;
    the real Proxmox and Docker adapters (palestrix/orchestration/) take over
    their kinds when configured (PALESTRIX_PROXMOX_HOST /
    PALESTRIX_DOCKER_ENABLED)."""

    name = "demo"
    kinds = ("container", "vm")

    def provision(self, db, instance, template) -> None:
        from .models import InstanceState

        add_log(db, instance.id, f"queue: job accepted (tenant {instance.tenant_id})")
        if template.kind == "container":
            add_log(db, instance.id, f"docker: building image from {template.archive_key}")
        else:
            add_log(db, instance.id, f"proxmox: cloning template {template.vm_template}")
        add_log(db, instance.id, "network: attached to tenant-isolated bridge")
        instance.node = "demo-01"
        instance.host = f"10.99.{secrets.randbelow(200) + 1}.{secrets.randbelow(200) + 20}"
        instance.port = secrets.randbelow(20000) + 20000
        instance.proto = "vnc" if template.access_mode == "gui" else "ssh"
        instance.state = InstanceState.running
        add_log(
            db,
            instance.id,
            f"instance running, {instance.proto} exposed on {instance.host}:{instance.port}",
            level="ok",
        )

    def stop(self, db, instance) -> None:
        add_log(db, instance.id, "instance stopped", level="warn")

    def destroy(self, db, instance) -> None:
        add_log(db, instance.id, "instance stopped and destroyed", level="warn")

    def read_files(self, db, instance, paths: list[str]) -> dict[str, str | None]:
        """Automated-checking probe. The demo instance has no real
        filesystem, so every path honestly reads as absent — a graded demo
        lab scores 0, it never pretends (the Docker and Proxmox adapters
        read the real system)."""
        add_log(
            db,
            instance.id,
            "autograde: demo provider has no real filesystem; all checks read absent",
            level="warn",
        )
        return {path: None for path in paths}


register_provider(DemoProvider())
