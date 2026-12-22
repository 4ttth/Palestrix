"""Lab authoring sessions over HTTP (roadmap M6, docs/roadmap-authoring-and-courses.md §3.6).

A teacher starts a session (an interactive VM cloned from the authoring golden
image, no time limit), keeps it alive with heartbeats from the authoring page,
resumes it after the idle pass stopped it, and deletes it when done. Capture,
diff and save arrive in M7 and M8.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..authoring import AuthoringUnavailable, base_template, refresh_state, resume, touch, vm_provider
from ..config import get_settings
from ..db import SessionLocal, get_db
from ..events import dispatch_pending
from ..models import AuthoringSession, Instance, InstanceState, Role, Tenant
from ..providers import MissingPrivilege, add_log
from ..orchestration.queue import enqueue
from ..rbac import Principal
from .deps import require_capability
from .instances import _instance_out, check_host_memory, check_tenant_quota, new_instance_id

router = APIRouter(prefix="/authoring", tags=["authoring"])


def _provider_failure(exc: Exception, what: str) -> HTTPException:
    """503 when the platform's own credential lacks a privilege (the message
    names it; an administrator has to grant it), 502 for anything else."""
    if isinstance(exc, MissingPrivilege):
        return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"{exc}; ask an administrator to grant it")
    return HTTPException(status.HTTP_502_BAD_GATEWAY, f"{what}: {exc}")


def _out(db: Session, s: AuthoringSession) -> schemas.AuthoringSessionOut:
    instance = db.get(Instance, s.instance_id) if s.instance_id else None
    return schemas.AuthoringSessionOut(
        id=s.id,
        owner_id=s.owner_id,
        title=s.title,
        base_template=s.base_template,
        state=s.state,
        instance=_instance_out(db, instance) if instance else None,
        idle_snapshot=s.idle_snapshot,
        has_unsolved=s.unsolved_manifest is not None,
        has_solved=s.solved_manifest is not None,
        lab_template_id=s.lab_template_id,
        scheme_id=s.scheme_id,
        last_active_at=s.last_active_at,
        created_at=s.created_at,
    )


def _session(db: Session, principal: Principal, session_id: str) -> AuthoringSession:
    s = db.get(AuthoringSession, session_id)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such authoring session")
    if s.owner_id != principal.user_id and principal.role is not Role.superadmin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not your authoring session")
    refresh_state(db, s)
    return s


@router.post("/sessions", response_model=schemas.AuthoringSessionOut, status_code=201)
def start_session(
    body: schemas.AuthoringSessionIn,
    background: BackgroundTasks,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Start an authoring VM. It has no TTL: the idle pass stops it after
    ``authoring_idle_hours`` without a heartbeat (snapshot first), never deletes it."""
    if vm_provider() is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "lab authoring needs a VM provider that can snapshot (Proxmox); none is active",
        )
    if principal.tenant_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "account has no tenant; ask an administrator")
    tenant = db.get(Tenant, principal.tenant_id)
    if tenant is None or tenant.archived:
        raise HTTPException(status.HTTP_409_CONFLICT, "tenant is archived; ask an administrator")
    template = base_template(db, principal.user_id, body.access_mode)
    check_tenant_quota(db, tenant, template)
    check_host_memory(db, vm_provider(), template)

    instance = Instance(
        id=new_instance_id(db, "author"),
        template_id=template.id,
        owner_id=principal.user_id,
        tenant_id=tenant.id,
        state=InstanceState.requested,
        expires_at=None,
        purpose="authoring",
    )
    db.add(instance)
    db.flush()  # the session row references the instance
    session = AuthoringSession(
        owner_id=principal.user_id,
        tenant_id=tenant.id,
        title=body.title.strip(),
        base_template=get_settings().authoring_base_template,
        instance_id=instance.id,
        state="provisioning",
    )
    db.add(session)
    db.commit()
    enqueue("instance.provision", instance_id=instance.id)
    db.refresh(instance)
    refresh_state(db, session)
    db.commit()
    background.add_task(dispatch_pending, SessionLocal())
    return _out(db, session)


@router.get("/sessions", response_model=list[schemas.AuthoringSessionOut])
def list_sessions(
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    query = select(AuthoringSession).order_by(AuthoringSession.created_at.desc())
    if principal.role is not Role.superadmin:
        query = query.where(AuthoringSession.owner_id == principal.user_id)
    rows = db.scalars(query).all()
    for s in rows:
        refresh_state(db, s)
    db.commit()
    return [_out(db, s) for s in rows]


@router.get("/sessions/{session_id}", response_model=schemas.AuthoringSessionOut)
def get_session(
    session_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    s = _session(db, principal, session_id)
    db.commit()
    return _out(db, s)


@router.post("/sessions/{session_id}/heartbeat", response_model=schemas.AuthoringSessionOut)
def heartbeat(
    session_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """The authoring page posts this every few minutes while it is open."""
    s = _session(db, principal, session_id)
    if s.state == "active":
        touch(s)
    db.commit()
    return _out(db, s)


@router.post("/sessions/{session_id}/resume", response_model=schemas.AuthoringSessionOut)
def resume_session(
    session_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    s = _session(db, principal, session_id)
    if s.state not in ("idle_stopped", "saved"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"session is {s.state}, not stopped")
    try:
        resume(db, s)
    except AuthoringUnavailable as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except Exception as exc:  # noqa: BLE001 -- the provider's own message helps
        raise _provider_failure(exc, "could not start the VM") from None
    db.commit()
    return _out(db, s)


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(
    session_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Destroy the authoring VM (its snapshots go with it) and the session.
    Refused while a save is building a template from it."""
    s = _session(db, principal, session_id)
    if s.state == "saving":
        raise HTTPException(status.HTTP_409_CONFLICT, "a save is building a template from this session; wait for it")
    instance = db.get(Instance, s.instance_id) if s.instance_id else None
    if instance is not None and instance.state not in (InstanceState.expired, InstanceState.failed):
        provider = vm_provider()
        if provider is not None:
            try:
                provider.destroy(db, instance)
            except Exception as exc:  # noqa: BLE001
                raise _provider_failure(exc, "could not destroy the VM") from None
        instance.state = InstanceState.expired
        instance.destroyed_at = datetime.now(timezone.utc)
        add_log(db, instance.id, "authoring: session deleted, VM destroyed", level="warn")
    s.instance_id = None
    db.flush()
    db.delete(s)
    db.commit()
    return None


# -- captures and candidates (roadmap M7) --------------------------------------


def _active(db: Session, principal: Principal, session_id: str) -> AuthoringSession:
    s = _session(db, principal, session_id)
    if s.state != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, f"session is {s.state}; resume it first")
    return s


def _run(db: Session, s: AuthoringSession, fn) -> schemas.AuthoringSessionOut:
    from ..authoring import AuthoringUnavailable

    try:
        fn(db, s)
    except AuthoringUnavailable as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except Exception as exc:  # noqa: BLE001 -- the provider's message is the useful part
        raise _provider_failure(exc, "the VM did not cooperate") from None
    db.commit()
    return _out(db, s)


@router.post("/sessions/{session_id}/capture/unsolved", response_model=schemas.AuthoringSessionOut)
def capture_unsolved_route(
    session_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Snapshot what students start from. Retaking it clears the solved capture."""
    from ..authoring import capture_unsolved

    return _run(db, _active(db, principal, session_id), capture_unsolved)


@router.post("/sessions/{session_id}/capture/solved", response_model=schemas.AuthoringSessionOut)
def capture_solved_route(
    session_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Snapshot the solved lab and compute the rubric candidates."""
    from ..authoring import capture_solved

    return _run(db, _active(db, principal, session_id), capture_solved)


@router.post("/sessions/{session_id}/reset-to-unsolved", response_model=schemas.AuthoringSessionOut)
def reset_route(
    session_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    from ..authoring import reset_to_unsolved

    return _run(db, _active(db, principal, session_id), reset_to_unsolved)


@router.get("/sessions/{session_id}/candidates", response_model=list[dict])
def list_candidates(
    session_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Everything the solve introduced: file rows (added/changed/deleted, noise
    removed) then commands in order of first use. Ids are stable."""
    return _session(db, principal, session_id).candidates or []


@router.get("/sessions/{session_id}/candidates/{candidate_id}/content", response_model=dict)
def candidate_content_route(
    session_id: str,
    candidate_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    from ..authoring import AuthoringUnavailable, candidate_content

    s = _session(db, principal, session_id)
    try:
        return candidate_content(db, s, candidate_id)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such candidate") from None
    except AuthoringUnavailable as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except Exception as exc:  # noqa: BLE001
        raise _provider_failure(exc, "could not read the file") from None



# -- save (roadmap M8) -----------------------------------------------------------


@router.post("/sessions/{session_id}/save", response_model=schemas.AuthoringSessionOut, status_code=202)
def save_session(
    session_id: str,
    body: schemas.AuthoringSaveIn,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Build a student template and a draft rubric from the selected
    candidates (a queued job; follow ``state``: saving -> saved | failed).
    The selected weights total the scheme's ``target_percent``, at most 100;
    the rest is left for quiz questions on the assignment (decision D3).
    Re-saving after a revision makes a new template version."""
    from ..authoring import next_version

    s = _session(db, principal, session_id)
    if s.state not in ("active", "idle_stopped", "saved", "failed"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"session is {s.state}")
    if s.solved_manifest is None or not s.candidates:
        raise HTTPException(status.HTTP_409_CONFLICT, "capture the unsolved and solved states first")
    by_id = {c["id"]: c for c in s.candidates}
    weights: dict[str, int] = {}
    overrides: dict[str, dict] = {}
    for sel in body.selected:
        row = by_id.get(sel.candidate_id)
        if row is None:
            raise HTTPException(422, f"unknown candidate {sel.candidate_id}")
        weights[sel.candidate_id] = sel.weight_percent
        if row["kind"] == "command" and (sel.argv or sel.match):
            override = {}
            if sel.argv:
                if sel.argv[0].rsplit("/", 1)[-1] != row["argv"][0].rsplit("/", 1)[-1]:
                    raise HTTPException(422, "a command item keeps its program")
                override["argv"] = sel.argv
            if sel.match:
                override["match"] = sel.match
            overrides[sel.candidate_id] = override
    total = sum(weights.values())
    if not 0 < total <= 100:
        raise HTTPException(
            422,
            detail={"error": "weights_out_of_range", "total": total, "max": 100},
        )
    if body.ttl_minutes_default > body.ttl_minutes_max:
        raise HTTPException(422, "default TTL exceeds the maximum")
    s.save_request = {
        "title": body.title.strip(),
        "name": body.name,
        "version": next_version(db, body.name),
        "weights": weights,
        "overrides": overrides,
        "cpu": body.cpu,
        "ram_gb": body.ram_gb,
        "ttl_minutes_default": body.ttl_minutes_default,
        "ttl_minutes_max": body.ttl_minutes_max,
    }
    s.state = "saving"
    db.commit()
    enqueue("authoring.save", session_id=s.id)
    db.expire_all()
    s = db.get(AuthoringSession, session_id)
    return _out(db, s)
