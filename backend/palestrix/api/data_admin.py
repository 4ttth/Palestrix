"""Admin data manager: browse, search, create, edit and delete any record.

The rules live in ../data_admin.py. Everything here needs
``data:manage``, which administrators and superadministrators hold. Every
change is written to the audit log in the same transaction as the change.
"""

from __future__ import annotations

import logging
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import data_admin as rules
from ..db import get_db
from ..models import AuditEntry, Role, Tenant, User
from ..rbac import Principal
from ..storage import get_storage
from ..tenancy import active_cloud
from .deps import require_capability

router = APIRouter(prefix="/admin/data", tags=["admin data"])
logger = logging.getLogger("palestrix.data_admin")

read = require_capability("data:manage")


class RowIn(BaseModel):
    values: dict


def _policy(table: str) -> rules.Policy:
    try:
        return rules.policy(table)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such table") from None


def _row(db: Session, p: rules.Policy, key: str):
    row = db.get(p.model, key)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "that record no longer exists")
    return row


def _permit(p: rules.Policy, action: str) -> None:
    if action not in p.allow:
        raise HTTPException(status.HTTP_409_CONFLICT, p.why or f"this table does not allow {action}")


def _audit(db: Session, principal: Principal, action: str, p: rules.Policy, key: str, title: str, changes: dict) -> None:
    actor = db.get(User, principal.user_id)
    db.add(AuditEntry(actor_id=principal.user_id, actor=actor.handle if actor else "", action=action, table_name=p.model.__tablename__,
                      row_key=str(key)[:128], row_title=title[:256], changes=changes))


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        text = str(exc.orig).lower()
        if "unique" in text or "duplicate" in text:
            raise HTTPException(status.HTTP_409_CONFLICT, "a record with these values already exists") from None
        logger.warning("data manager: %s", exc.orig)
        raise HTTPException(status.HTTP_409_CONFLICT, "the database refused this change") from None


@router.get("")
def tables(principal: Principal = Depends(read), db: Session = Depends(get_db)):
    """Every table with its size and what may be done with it."""
    return [
        {
            "name": name,
            "label": p.label,
            "group": p.group,
            "rows": db.scalar(select(func.count()).select_from(p.model)),
            "allow": list(p.allow),
        }
        for group in rules.GROUPS
        for name, p in rules.POLICIES.items()
        if p.group == group
    ]


@router.get("/{table}/schema")
def schema(table: str, principal: Principal = Depends(read)):
    p = _policy(table)
    return {
        "name": table, "label": p.label, "group": p.group, "key": rules.pk_name(p), "title": p.title,
        "allow": list(p.allow), "why": p.why, "note": p.note, "fields": rules.fields(p),
        "referenced_by": rules.referenced_by(p),
    }


@router.get("/{table}")
def rows(
    table: str,
    q: str = "",
    sort: str = "",
    descending: bool = False,
    where: str = "",
    value: str = "",
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=200),
    principal: Principal = Depends(read),
    db: Session = Depends(get_db),
):
    """One page of rows. ``where``/``value`` keeps rows with that exact value,
    which is how the console follows a link from one record to its related ones."""
    p = _policy(table)
    visible = {f["name"] for f in rules.fields(p) if not f["secret"]}
    query = select(p.model)
    if q.strip():
        query = query.where(rules.search(p, q.strip()))
    if where:
        if where not in {f["name"] for f in rules.fields(p) if f["references"]}:
            raise HTTPException(422, "rows can only be narrowed by a reference")
        query = query.where(getattr(p.model, where) == value)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    if sort and sort not in visible:
        raise HTTPException(422, "no such field")
    names = rules.table_of(p).columns.keys()
    newest = next((c for c in ("created_at", "t", "submitted_at", "completed_at", "first_seen_at") if c in names), None)
    order = getattr(p.model, sort or newest or p.title)
    if descending or (not sort and newest):
        order = order.desc()
    found = db.scalars(query.order_by(order, getattr(p.model, rules.pk_name(p))).offset(offset).limit(limit)).all()
    return {"total": total, "rows": [rules.row_out(p, r) for r in found], "names": rules.titles(db, p, found)}


@router.get("/{table}/options")
def options(table: str, q: str = "", key: str = "", principal: Principal = Depends(read), db: Session = Depends(get_db)):
    """Choices for a reference picker: up to 20 matches, by name."""
    p = _policy(table)
    pk = getattr(p.model, rules.pk_name(p))
    query = select(p.model)
    if key:
        query = query.where(pk == key)
    elif q.strip():
        query = query.where(rules.search(p, q.strip()))
    found = db.scalars(query.order_by(getattr(p.model, p.title)).limit(20)).all()
    return [{"key": getattr(r, rules.pk_name(p)), "title": rules.title_of(p, r)} for r in found]


@router.post("/{table}", status_code=201)
def create(table: str, body: RowIn, principal: Principal = Depends(read), db: Session = Depends(get_db)):
    p = _policy(table)
    _permit(p, rules.C)
    row = p.model()
    try:
        # Defaults first, so the checks see the row as it will be stored.
        for column in rules.table_of(p).columns:
            if column.default is not None and not callable(column.default.arg):
                setattr(row, column.name, column.default.arg)
        changes = rules.apply(db, p, row, body.values, creating=True)
        if p.model is User:
            if principal.role is not Role.superadmin and row.role in (Role.admin, Role.superadmin):
                raise rules.Refused("Only a superadministrator can create administrator accounts")
        db.add(row)
        db.flush()
        if p.model is Tenant:
            active_cloud().ensure_tenant(db, row)  # network, as the tenant console does
    except rules.Refused as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "a record with these values already exists") from None
    except RuntimeError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"the tenant's network could not be set up: {exc}") from None
    key = getattr(row, rules.pk_name(p))
    _audit(db, principal, "create", p, key, rules.title_of(p, row), {k: v[1] for k, v in changes.items()})
    _commit(db)
    return rules.row_out(p, row)


@router.get("/{table}/{key}/impact")
def impact(table: str, key: str, principal: Principal = Depends(read), db: Session = Depends(get_db)):
    """What deleting this record would take with it. Changes nothing."""
    p = _policy(table)
    row = _row(db, p, key)
    doomed, unlink = rules.impact(db, p, row)
    counts = Counter(q.label for q, _ in doomed[:-1])
    return {
        "title": rules.title_of(p, row),
        "also_deletes": [{"label": label, "count": n} for label, n in counts.most_common()],
        "clears_links": len({(type(r).__name__, id(r)) for r, _ in unlink if r not in [d for _, d in doomed]}),
        "blocked": rules.blockers(doomed),
    }


@router.get("/{table}/{key}")
def one(table: str, key: str, principal: Principal = Depends(read), db: Session = Depends(get_db)):
    p = _policy(table)
    row = _row(db, p, key)
    return {"row": rules.row_out(p, row), "names": rules.titles(db, p, [row]), "title": rules.title_of(p, row)}


@router.patch("/{table}/{key}")
def update(table: str, key: str, body: RowIn, principal: Principal = Depends(read), db: Session = Depends(get_db)):
    p = _policy(table)
    _permit(p, rules.U)
    row = _row(db, p, key)
    try:
        if p.model is User:
            wanted = body.values.get("role")
            rules.guard_account(principal.user_id, principal.role, row, Role(wanted) if wanted in Role._value2member_map_ else None)
        changes = rules.apply(db, p, row, body.values, creating=False)
        if p.model is Tenant and changes:
            active_cloud().sync_quota(db, row)
    except rules.Refused as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    except RuntimeError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"the cloud layer refused the change: {exc}") from None
    if changes:
        _audit(db, principal, "update", p, key, rules.title_of(p, row), changes)
        _commit(db)
    return rules.row_out(p, row)


@router.delete("/{table}/{key}")
def delete(table: str, key: str, cascade: bool = False, principal: Principal = Depends(read), db: Session = Depends(get_db)):
    """Delete a record. When other records depend on it, ``cascade=true`` is
    required, so nobody removes a course's grades by accident."""
    p = _policy(table)
    _permit(p, rules.D)
    row = _row(db, p, key)
    if p.model is User:
        if row.id == principal.user_id:
            raise HTTPException(status.HTTP_409_CONFLICT, "You cannot delete your own account")
        try:
            rules.guard_account(principal.user_id, principal.role, row)
        except rules.Refused as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from None
    doomed, unlink = rules.impact(db, p, row)
    if reasons := rules.blockers(doomed):
        raise HTTPException(status.HTTP_409_CONFLICT, " ".join(reasons))
    if len(doomed) > 1 and not cascade:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"error": "has_dependents", "count": len(doomed) - 1})
    title = rules.title_of(p, row)
    counts = Counter(q.label for q, _ in doomed[:-1])
    files = [getattr(r, c) for q, r in doomed for c in q.files if getattr(r, c)]
    for item, column in unlink:
        setattr(item, column, None)
    db.flush()
    for _, item in doomed:
        db.delete(item)
        db.flush()
    _audit(db, principal, "delete", p, key, title, {"also_deleted": dict(counts)} if counts else {})
    _commit(db)
    _remove_files(files)
    return {"deleted": len(doomed), "title": title}


def _remove_files(keys: list[str]) -> None:
    """After the commit: a leftover object is harmless, a missing one is not."""
    for full in keys:
        bucket, _, name = full.partition("/")
        try:
            get_storage().delete(bucket, name)
        except Exception as exc:  # noqa: BLE001
            logger.warning("data manager: could not remove %s: %s", full, exc)
