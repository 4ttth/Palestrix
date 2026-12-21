"""Lab authoring sessions: a teacher builds a VM lab by doing it (roadmap §3.6, M6).

A session owns one ordinary Instance with ``purpose="authoring"``: no TTL, never
reaped, cloned from the ``debian12-author`` golden image (docs/lab-vm-templates.md).
The idle pass (D6) snapshots and stops a session that has had neither a
heartbeat from the authoring page nor new audit events for
``authoring_idle_hours``; resuming starts it again and prunes that snapshot.
Nothing here ever destroys a teacher's VM on a timer.

Capture, diff and save (M7, M8) build on these sessions.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import AuthoringSession, Instance, InstanceState, LabTemplate
from .providers import add_log, provider_for_kind

logger = logging.getLogger("palestrix.authoring")

BASE_PREFIX = "authoring-base:"
# Provider calls a session needs beyond provision/stop/destroy (roadmap M5).
VM_CALLS = ("vmid_for", "snapshot", "start", "delete_snapshot")


class AuthoringUnavailable(RuntimeError):
    """No active VM provider can snapshot and restart VMs."""


def vm_provider():
    """The active provider for VMs, if it supports what authoring needs."""
    provider = provider_for_kind("vm")
    if provider is None or not all(callable(getattr(provider, c, None)) for c in VM_CALLS):
        return None
    return provider


def base_template(db: Session, owner_id: str, access_mode: str = "no-gui") -> LabTemplate:
    """The hidden LabTemplate an authoring instance clones from. Kept out of the
    lab catalog by its slug prefix (api/labs.py)."""
    settings = get_settings()
    slug = f"{BASE_PREFIX}{settings.authoring_base_template}" + (":gui" if access_mode == "gui" else "")
    template = db.scalar(select(LabTemplate).where(LabTemplate.slug == slug))
    if template is None:
        template = LabTemplate(
            slug=slug,
            title=f"Authoring base ({settings.authoring_base_template})",
            kind="vm",
            access_mode=access_mode,
            vm_template=settings.authoring_base_template,
            cpu=settings.authoring_cpu,
            ram_gb=settings.authoring_ram_gb,
            ttl_minutes_default=0,
            ttl_minutes_max=0,
            owner_id=owner_id,
            audited=True,
        )
        db.add(template)
        db.flush()
    return template


def as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def refresh_state(db: Session, session: AuthoringSession) -> None:
    """Follow the instance out of provisioning (the queue may finish later)."""
    if session.state != "provisioning" or not session.instance_id:
        return
    instance = db.get(Instance, session.instance_id)
    if instance is None:
        return
    if instance.state is InstanceState.running:
        session.state = "active"
        session.last_active_at = datetime.now(timezone.utc)
    elif instance.state in (InstanceState.failed, InstanceState.denied, InstanceState.expired):
        session.state = "failed"


def touch(session: AuthoringSession, now: datetime | None = None) -> None:
    session.last_active_at = now or datetime.now(timezone.utc)


def resume(db: Session, session: AuthoringSession) -> None:
    """Start an idle-stopped session's VM again; the idle snapshot was only a
    safety net for the stop, so prune it once the VM is back."""
    provider = vm_provider()
    if provider is None:
        raise AuthoringUnavailable("no VM provider that supports authoring is active")
    instance = db.get(Instance, session.instance_id)
    vmid = provider.vmid_for(instance)
    provider.start(vmid)
    instance.state = InstanceState.running
    add_log(db, instance.id, "authoring: resumed", level="ok")
    if session.idle_snapshot:
        try:
            provider.delete_snapshot(vmid, session.idle_snapshot)
        except Exception as exc:  # noqa: BLE001 -- a stale snapshot is harmless
            logger.warning("authoring %s: could not prune %s: %s", session.id, session.idle_snapshot, exc)
        session.idle_snapshot = None
    session.state = "active"
    touch(session)


def _audit_activity(provider, db: Session, session: AuthoringSession, instance: Instance) -> bool:
    """True when the guest's audit log has grown since the last look. The first
    look only records a baseline. Any probe failure counts as no activity."""
    read = getattr(provider, "read_commands", None)
    if not callable(read):
        return False
    try:
        events = read(db, instance)
    except Exception as exc:  # noqa: BLE001
        logger.info("authoring %s: audit probe failed: %s", session.id, exc)
        return False
    top = max((e.get("serial", 0) for e in events), default=0)
    previous = session.activity_serial
    session.activity_serial = top
    return previous is not None and top > previous


def idle_authoring(db: Session, *, now: datetime | None = None) -> list[str]:
    """Snapshot then stop every active session idle past the limit (D6).
    Returns the session ids stopped."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=get_settings().authoring_idle_hours)
    sessions = db.scalars(select(AuthoringSession).where(AuthoringSession.state == "active")).all()
    stopped: list[str] = []
    provider = vm_provider() if sessions else None
    for session in sessions:
        if as_utc(session.last_active_at) > cutoff or provider is None:
            continue
        instance = db.get(Instance, session.instance_id) if session.instance_id else None
        if instance is None or instance.state is not InstanceState.running:
            continue
        if _audit_activity(provider, db, session, instance):
            touch(session, now)  # commands are still being typed: not idle
            continue
        name = f"idle-{now:%Y%m%d%H%M}"
        try:
            vmid = provider.vmid_for(instance)
            provider.snapshot(vmid, name, "PalestrIX: snapshot before the idle stop")
            provider.stop(db, instance)
        except Exception as exc:  # noqa: BLE001 -- try again next pass
            logger.warning("authoring %s: idle stop failed: %s", session.id, exc)
            add_log(db, instance.id, f"authoring: idle stop failed, will retry: {exc}", level="warn")
            continue
        instance.state = InstanceState.stopped
        session.state = "idle_stopped"
        session.idle_snapshot = name
        add_log(db, instance.id, f"authoring: idle {get_settings().authoring_idle_hours:g} h, snapshot {name} taken and VM stopped", level="warn")
        stopped.append(session.id)
    db.commit()
    return stopped


# -- captures (roadmap M7) -----------------------------------------------------

MANIFEST = "/usr/local/sbin/palestrix-manifest"
PREVIEW_LIMIT = 64 * 1024
CAPTURE_CALLS = ("agent_exec", "read_commands")


def _capture_provider():
    provider = vm_provider()
    if provider is None or not all(callable(getattr(provider, c, None)) for c in CAPTURE_CALLS):
        raise AuthoringUnavailable("captures need a VM provider with guest-agent exec and audit reads (Proxmox)")
    return provider


def _snapshot_fresh(provider, vmid: int, name: str, description: str) -> None:
    """Retaking a capture replaces its snapshot."""
    try:
        provider.delete_snapshot(vmid, name)
    except Exception:  # noqa: BLE001 -- usually "does not exist"
        pass
    provider.snapshot(vmid, name, description)


def _manifest(provider, vmid: int) -> dict:
    from .grading.authoring import parse_manifest

    code, out, err = provider.agent_exec(vmid, [MANIFEST], timeout=900)
    if code != 0:
        raise RuntimeError(f"palestrix-manifest failed ({code}): {(err or out)[:200]}")
    return parse_manifest(out)


def capture_unsolved(db: Session, session: AuthoringSession) -> None:
    """"This is what the student first sees": snapshot ``unsolved``, record the
    file manifest and the audit high-water mark. Clears any solved capture."""
    provider = _capture_provider()
    instance = db.get(Instance, session.instance_id)
    vmid = provider.vmid_for(instance)
    _snapshot_fresh(provider, vmid, "unsolved", "PalestrIX authoring: what students start from")
    session.unsolved_manifest = _manifest(provider, vmid)
    events = provider.read_commands(db, instance)
    session.audit_mark = str(max((e.get("serial", 0) for e in events), default=0))
    session.solved_manifest = None
    session.commands = []
    session.candidates = []
    add_log(db, instance.id, f"authoring: captured unsolved ({len(session.unsolved_manifest)} files)", level="ok")
    touch(session)


def capture_solved(db: Session, session: AuthoringSession) -> None:
    """After the teacher solves the lab: snapshot ``solved``, diff the
    manifests, and collect every command run since the unsolved capture. The
    result is the candidate list the teacher builds the rubric from."""
    from .grading.authoring import command_candidates, diff_manifests, filter_noise, with_ids

    if session.unsolved_manifest is None:
        raise ValueError("capture the unsolved state first")
    provider = _capture_provider()
    instance = db.get(Instance, session.instance_id)
    vmid = provider.vmid_for(instance)
    _snapshot_fresh(provider, vmid, "solved", "PalestrIX authoring: the answer key")
    session.solved_manifest = _manifest(provider, vmid)
    mark = int(session.audit_mark or 0)
    events = [e for e in provider.read_commands(db, instance) if int(e.get("serial", 0)) > mark]
    session.commands = events
    rows = filter_noise(diff_manifests(session.unsolved_manifest, session.solved_manifest))
    session.candidates = with_ids(rows + command_candidates(events))
    add_log(db, instance.id, f"authoring: captured solved ({len(session.candidates)} candidates)", level="ok")
    touch(session)


def reset_to_unsolved(db: Session, session: AuthoringSession) -> None:
    """Roll the VM back to the unsolved snapshot to redo the solve."""
    if session.unsolved_manifest is None:
        raise ValueError("there is no unsolved capture to return to")
    provider = vm_provider()
    if provider is None or not callable(getattr(provider, "rollback", None)):
        raise AuthoringUnavailable("rollback needs a VM provider that supports snapshots (Proxmox)")
    instance = db.get(Instance, session.instance_id)
    vmid = provider.vmid_for(instance)
    provider.rollback(vmid, "unsolved")
    provider.start(vmid)  # a disk-only snapshot rolls back to a stopped VM
    instance.state = InstanceState.running
    session.solved_manifest = None
    session.commands = []
    session.candidates = []
    add_log(db, instance.id, "authoring: rolled back to the unsolved capture", level="warn")
    touch(session)


def candidate_content(db: Session, session: AuthoringSession, candidate_id: str) -> dict:
    """What a file candidate holds now: text up to 64 KB, else "binary, N bytes,
    sha256 ...". Reads the live VM, so it reflects the solved state until a reset."""
    row = next((c for c in session.candidates or [] if c.get("id") == candidate_id), None)
    if row is None:
        raise LookupError("no such candidate")
    base = {"id": candidate_id, "kind": row["kind"]}
    if row["kind"] == "command":
        return {**base, "argv": row["argv"]}
    base.update(path=row["path"], change=row["change"], size=row.get("size"), sha256=row.get("sha256"))
    if row["change"] == "deleted":
        return {**base, "text": None, "binary": False, "note": "deleted by the solve"}
    provider = vm_provider()
    read = getattr(provider, "file_read", None) if provider else None
    if not callable(read):
        raise AuthoringUnavailable("file previews need guest-agent file reads (Proxmox)")
    instance = db.get(Instance, session.instance_id)
    data = read(provider.vmid_for(instance), row["path"])
    content = data.get("content")
    if content is None or "\x00" in content or (row.get("size") or 0) > PREVIEW_LIMIT or data.get("truncated"):
        return {**base, "text": None, "binary": content is not None and "\x00" in content}
    return {**base, "text": content, "binary": False}
