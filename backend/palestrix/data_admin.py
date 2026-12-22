"""The rules behind the admin data manager (api/data_admin.py).

One entry per table says what an administrator may do with it. Everything else
(field types, required fields, references, choices) is read from the models, so
a new column appears in the console by itself. A table without an entry is
refused by a test, so nobody adds one without deciding.

Three kinds of table are deliberately not fully editable, and each says why in
the console:

- records of what happened (logs, grade checks, detonation traces): readable
  and removable, never editable, or they would stop being evidence;
- the Palestras ledger: append-only, corrected by a new entry;
- credentials: removable, but only their owner can make one.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date, datetime

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import JSON, Boolean, Date, Enum, Integer, Text, func, or_, select
from sqlalchemy.orm import Session

from . import models
from .db import Base
from .models import ACTIVE_STATES, Role, UTCDateTime

C, U, D = "create", "update", "delete"
ALL = (C, U, D)


class Refused(ValueError):
    """The change is not allowed or not valid; the message is for the user."""


@dataclass(frozen=True)
class Policy:
    model: type
    group: str
    label: str
    title: str  # column that names a row in lists and pickers
    allow: tuple[str, ...] = ALL
    why: str = ""  # shown when something is not allowed
    hidden: tuple[str, ...] = ()  # secrets and hashes: never sent
    locked: tuple[str, ...] = ()  # shown, never editable
    create_only: tuple[str, ...] = ()  # fixed once the row exists
    files: tuple[str, ...] = ()  # columns holding object-storage keys
    choices: dict[str, tuple[str, ...]] = field(default_factory=dict)
    note: str = ""


HISTORY = "This is a record of something that happened. It can be removed, but not written or changed."
CREDENTIAL = "Only the owner can create this. You can remove it, which revokes it."

m = models
POLICIES: dict[str, Policy] = {
    p.model.__tablename__: p
    for p in (
        # People
        Policy(m.User, "People", "Users", "handle", hidden=("password_hash",), locked=("created_at",),
               note="Set a new password here for someone who is locked out."),
        Policy(m.Tenant, "People", "Tenants", "name", create_only=("id",), locked=("vlan_id", "cloud_ref", "created_at"),
               note="A tenant's network is assigned when it is created and never reused."),
        Policy(m.WebAuthnCredential, "People", "Passkeys", "credential_id", (D,), CREDENTIAL, hidden=("public_key",)),
        Policy(m.ApiKey, "People", "API keys", "name", (U, D), CREDENTIAL, hidden=("key_hash",),
               locked=("owner_id", "prefix", "scopes", "created_at")),
        Policy(m.OAuthClient, "People", "API clients", "name", (D,), CREDENTIAL, hidden=("secret_hash",)),
        Policy(m.ExternalIdentity, "People", "Canvas identities", "email", (U, D), "Created when someone first arrives from Canvas.",
               locked=("platform", "issuer", "subject", "created_at")),
        # Learning
        Policy(m.Path, "Learning", "Academy paths", "title",
               note="The four built-in paths are restored from the software when it restarts. Add your own under a new slug."),
        Policy(m.Module, "Learning", "Academy modules", "title",
               note="Modules of the built-in paths are restored from the software when it restarts."),
        Policy(m.ModuleCompletion, "Learning", "Module completions", "id", (C, D),
               "Remove a completion and add a new one instead of changing it."),
        Policy(m.Course, "Learning", "Courses", "title", locked=("created_at",)),
        Policy(m.Enrollment, "Learning", "Enrollments", "id", (C, D), "Remove an enrollment and add a new one instead."),
        Policy(m.Assignment, "Learning", "Assignments", "title", locked=("storage_key", "created_at"), files=("storage_key",),
               choices={"kind": ("file", "quiz", "lab", "writeup"), "status": ("open", "closed", "archived")}),
        Policy(m.AssignmentAttachment, "Learning", "Assignment files", "filename", (U, D),
               "Upload files on the assignment's own page.", locked=("assignment_id", "storage_key", "size", "content_type", "created_at"),
               files=("storage_key",)),
        Policy(m.AssignmentQuestion, "Learning", "Assignment questions", "prompt_md",
               choices={"kind": ("text", "file", "lab", "choice")},
               note="Weights must add up to 100. The assignment page checks that for you."),
        Policy(m.Submission, "Learning", "Submissions", "id", (U, D), "Students create submissions by answering.",
               locked=("assignment_id", "user_id", "storage_key", "submitted_at"), files=("storage_key",),
               choices={"status": ("draft", "submitted")}),
        Policy(m.SubmissionAnswer, "Learning", "Answers", "id", (U, D), "Students create answers by answering.",
               locked=("submission_id", "question_id", "storage_key", "filename", "instance_id", "grade_check_id", "updated_at"),
               files=("storage_key",)),
        # Labs
        Policy(m.LabTemplate, "Labs", "Lab templates", "title", locked=("archive_key", "audited", "created_at"), files=("archive_key",),
               choices={"kind": ("container", "vm"), "access_mode": ("no-gui", "gui")},
               note="Container labs also need their build archive: publish those from the Courses page. "
                    "Deleting an authored lab here leaves its template VM on Proxmox."),
        Policy(m.Instance, "Labs", "Instances", "id", (U, D), "Launch a lab from its page.",
               locked=("template_id", "owner_id", "tenant_id", "state", "node", "host", "port", "proto", "created_at", "destroyed_at", "purpose"),
               note="Change the expiry to give someone more time. Stop a running lab before deleting its record."),
        Policy(m.InstanceLog, "Labs", "Instance logs", "msg", (D,), HISTORY),
        Policy(m.AuthoringSession, "Labs", "Authoring sessions", "title", (U,), "Start and delete these on the Lab authoring page, which also handles the VM.",
               locked=("owner_id", "tenant_id", "base_template", "instance_id", "state", "unsolved_manifest", "solved_manifest",
                       "audit_mark", "commands", "candidates", "lab_template_id", "scheme_id", "idle_snapshot", "activity_serial",
                       "save_request", "last_active_at", "created_at"),
               hidden=("unsolved_manifest", "solved_manifest", "commands", "candidates", "save_request")),
        Policy(m.GradingScheme, "Labs", "Grading schemes", "id", (U, D), "Schemes are generated from a solved lab.",
               locked=("lab_template_id", "kind", "finished_archive_key", "marker_dir", "analysis", "created_by", "created_at",
                       "published_at", "source"), files=("finished_archive_key",), choices={"status": ("draft", "published")}),
        Policy(m.RubricItem, "Labs", "Rubric items", "title", locked=("storage_key",), files=("storage_key",)),
        Policy(m.GradeCheck, "Labs", "Grade checks", "id", (D,), HISTORY),
        # Competition and community
        Policy(m.CtfEvent, "Compete", "CTF events", "title"),
        Policy(m.Challenge, "Compete", "Challenges", "title", hidden=("flag_hash",),
               note="Flags are stored as a one-way hash, so an existing flag cannot be shown, only replaced."),
        Policy(m.FlagSubmission, "Compete", "Flag submissions", "id", (D,), HISTORY),
        Policy(m.LedgerEntry, "Compete", "Palestras ledger", "reason", (C,),
               "The ledger is append-only. Correct a balance by adding an entry, for example -50.", locked=("created_at",)),
        Policy(m.Streak, "Compete", "Streaks", "user_id", create_only=("user_id",), locked=("updated_at",)),
        Policy(m.Writeup, "Community", "Writeups", "title", locked=("created_at",)),
        Policy(m.Comment, "Community", "Comments", "body", locked=("created_at",)),
        Policy(m.Vote, "Community", "Votes", "id", choices={"value": ("1", "-1")}),
        # Sandbox
        Policy(m.SandboxSample, "Sandbox", "Samples", "filename", (D,), "Submit samples on the Sandbox page.", files=("storage_key",)),
        Policy(m.SandboxRun, "Sandbox", "Reports", "id", (U, D), "Submit samples on the Sandbox page.",
               locked=("id", "sample_sha256", "submitter_id", "tenant_id", "detonator", "state", "verdict", "score", "family", "summary",
                       "mitre", "iocs", "static", "report_key", "error", "created_at", "completed_at"), files=("report_key",)),
        Policy(m.SandboxEvent, "Sandbox", "Report events", "msg", (D,), HISTORY),
        # Integrations
        Policy(m.ExternalCourseLink, "Integrations", "Canvas course links", "context_title", (U, D), "Link a course from its Canvas panel.",
               locked=("platform", "external_course_id", "context_id", "nrps_url", "created_by", "last_synced_at", "created_at")),
        Policy(m.LtiResourceLink, "Integrations", "Canvas placements", "title", (U, D), "Created when a teacher places a lab in Canvas.",
               locked=("platform", "resource_link_id", "link_id", "lineitem_url", "created_at")),
        Policy(m.GradePassback, "Integrations", "Canvas grade deliveries", "id", (D,), HISTORY),
        Policy(m.WebhookSubscription, "Integrations", "Webhooks", "url", (U, D), CREDENTIAL, hidden=("secret",),
               locked=("owner_id", "url", "created_at")),
        Policy(m.WebhookDelivery, "Integrations", "Webhook deliveries", "event_type", (D,), HISTORY),
        Policy(m.PluginRecord, "Integrations", "Plugins", "plugin_id", (D,), "Turn plugins on and off on the Plugins page.", hidden=("config",)),
        Policy(m.AuditEntry, "System", "Audit log", "row_title", (), "Nobody can change the audit log, administrators included.",
               locked=("actor_id",), hidden=("actor_id",)),
    )
}
GROUPS = ("People", "Learning", "Labs", "Compete", "Community", "Sandbox", "Integrations", "System")

# Write-only fields that stand in for a stored hash.
SECRET_INPUTS = {
    "users": ("password", "New password", "At least 12 characters. Leave empty to keep the current one."),
    "challenges": ("flag", "New flag", "Leave empty to keep the current one."),
}


def policy(table: str) -> Policy:
    found = POLICIES.get(table)
    if found is None:
        raise LookupError(table)
    return found


def table_of(p: Policy):
    return p.model.__table__


def pk_name(p: Policy) -> str:
    return next(iter(table_of(p).primary_key.columns)).name


# -- describing a table --------------------------------------------------------


def _kind(column) -> str:
    kind = column.type
    if isinstance(kind, Enum):
        return "choice"
    if isinstance(kind, Boolean):
        return "boolean"
    if isinstance(kind, Integer):
        return "integer"
    if isinstance(kind, UTCDateTime):
        return "datetime"
    if isinstance(kind, Date):
        return "date"
    if isinstance(kind, JSON):
        return "json"
    return "longtext" if isinstance(kind, Text) else "text"


def label_of(name: str) -> str:
    special = {"id": "ID", "cpu": "vCPU", "ram_gb": "Memory (GB)", "vlan_id": "VLAN", "network_cidr": "Network",
               "ttl_minutes_default": "Default time (minutes)", "ttl_minutes_max": "Longest time (minutes)",
               "body_md": "Content", "prompt_md": "Question", "vm_template": "VM template name", "delta": "Amount"}
    if name in special:
        return special[name]
    base = name.removesuffix("_id").replace("_", " ")
    return base[:1].upper() + base[1:]


def fields(p: Policy) -> list[dict]:
    out = []
    pk = pk_name(p)
    for column in table_of(p).columns:
        if column.name in p.hidden:
            continue
        generated = column.primary_key and column.default is not None
        reference = next(iter(column.foreign_keys), None)
        choices = p.choices.get(column.name)
        if isinstance(column.type, Enum):
            choices = tuple(column.type.enums)
        out.append({
            "name": column.name,
            "label": label_of(column.name),
            "kind": "choice" if choices else _kind(column),
            "choices": list(choices) if choices else None,
            "references": reference.column.table.name if reference is not None else None,
            "required": not column.nullable and column.default is None and not generated,
            "nullable": bool(column.nullable),
            "default": _default(column),
            "max_length": getattr(column.type, "length", None),
            "can_create": C in p.allow and column.name not in p.locked and not generated,
            "can_update": U in p.allow and column.name not in p.locked and column.name not in p.create_only and column.name != pk,
            "secret": False,
        })
    if p.model.__tablename__ in SECRET_INPUTS:
        name, label, help_text = SECRET_INPUTS[p.model.__tablename__]
        out.append({"name": name, "label": label, "kind": "text", "choices": None, "references": None,
                    "required": p.model is models.Challenge, "nullable": True, "default": None, "max_length": 256,
                    "can_create": True, "can_update": True, "secret": True, "help": help_text})
    return out


def _default(column):
    if column.default is None or callable(column.default.arg):
        return None
    value = column.default.arg
    return value.value if isinstance(value, enum.Enum) else value


def referenced_by(p: Policy) -> list[dict]:
    """Tables that point at this one, for "related records". ``as`` tells two
    links from the same table apart (a submission's student and its grader)."""
    found = _children().get(p.model.__tablename__, [])
    tables = [table for table, _, _ in found]
    return [
        {"table": table, "label": POLICIES[table].label, "field": column,
         "as": label_of(column).lower() if tables.count(table) > 1 else None}
        for table, column, _ in found
        if column not in POLICIES[table].hidden
    ]


# -- reading -------------------------------------------------------------------


def _json(value):
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def row_out(p: Policy, row) -> dict:
    return {c.name: _json(getattr(row, c.name)) for c in table_of(p).columns if c.name not in p.hidden}


def title_of(p: Policy, row) -> str:
    text = str(_json(getattr(row, p.title)) or getattr(row, pk_name(p)))
    return text if len(text) <= 80 else text[:77] + "..."


def titles(db: Session, p: Policy, rows: list) -> dict[str, dict[str, str]]:
    """Names for every row the listed rows point at: {column: {id: name}}."""
    out: dict[str, dict[str, str]] = {}
    for column in table_of(p).columns:
        reference = next(iter(column.foreign_keys), None)
        if reference is None or column.name in p.hidden:
            continue
        target = POLICIES[reference.column.table.name]
        ids = {getattr(r, column.name) for r in rows} - {None}
        if ids:
            key = getattr(target.model, reference.column.name)
            found = db.scalars(select(target.model).where(key.in_(ids))).all()
            out[column.name] = {getattr(r, reference.column.name): title_of(target, r) for r in found}
    return out


def search(p: Policy, q: str):
    """Free text over every visible text column, plus the names of what the
    row points at, so "amihan" finds that user's rows in any table."""
    needle = "%" + q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
    clauses = []
    for column in table_of(p).columns:
        if column.name in p.hidden:
            continue
        attr = getattr(p.model, column.name)
        if _kind(column) in ("text", "longtext"):
            clauses.append(attr.ilike(needle, escape="\\"))
        reference = next(iter(column.foreign_keys), None)
        if reference is not None:
            target = POLICIES[reference.column.table.name]
            name = getattr(target.model, target.title)
            if _kind(table_of(target).columns[target.title]) in ("text", "longtext"):
                key = getattr(target.model, reference.column.name)
                clauses.append(attr.in_(select(key).where(name.ilike(needle, escape="\\"))))
    return or_(*clauses)


# -- writing -------------------------------------------------------------------


def _convert(p: Policy, spec: dict, value):
    column = table_of(p).columns[spec["name"]]
    label = spec["label"]
    if value == "" and spec["nullable"]:
        value = None
    if value is None:
        if not spec["nullable"]:
            raise Refused(f"{label} is required")
        return None
    kind = _kind(column)
    try:
        if isinstance(column.type, Enum):
            value = column.type.enum_class(value)
        elif kind == "integer":
            if isinstance(value, bool):
                raise ValueError
            value = int(value)
        elif kind == "boolean":
            if not isinstance(value, bool):
                raise ValueError
        elif kind == "datetime":
            value = TypeAdapter(datetime).validate_python(value)
        elif kind == "date":
            value = TypeAdapter(date).validate_python(value)
        elif kind == "json":
            expected = type(column.default.arg(None)) if column.default is not None and callable(column.default.arg) else None
            if expected in (list, dict) and not isinstance(value, expected):
                raise ValueError
        else:
            value = str(value)
    except (ValueError, TypeError, ValidationError):
        raise Refused(f"{label} is not a valid {'value' if kind == 'choice' else kind}") from None
    if spec["choices"] and str(_json(value)) not in spec["choices"]:
        raise Refused(f"{label} must be one of: {', '.join(spec['choices'])}")
    if spec["max_length"] and isinstance(value, str) and len(value) > spec["max_length"]:
        raise Refused(f"{label} is too long (at most {spec['max_length']} characters)")
    return value


def apply(db: Session, p: Policy, row, values: dict, *, creating: bool) -> dict[str, list]:
    """Validate ``values`` and set them on ``row``. Returns what changed as
    {field: [old, new]}. Nothing is written when anything is wrong."""
    specs = {f["name"]: f for f in fields(p)}
    allowed = "can_create" if creating else "can_update"
    converted, secret = {}, None
    for name, value in values.items():
        spec = specs.get(name)
        if spec is None or not spec[allowed]:
            raise Refused(f"{label_of(name)} cannot be {'set' if creating else 'changed'} here")
        if spec["secret"]:
            secret = str(value) if value else None
            continue
        converted[name] = _convert(p, spec, value)
    if creating:
        for name, spec in specs.items():
            if spec["required"] and spec["can_create"] and values.get(name) in (None, ""):
                raise Refused(f"{spec['label']} is required")
    for name, value in converted.items():
        reference = next(iter(table_of(p).columns[name].foreign_keys), None)
        if reference is not None and value is not None:
            target = POLICIES[reference.column.table.name].model
            if db.scalar(select(func.count()).select_from(target).where(getattr(target, reference.column.name) == value)) == 0:
                raise Refused(f"{specs[name]['label']}: that {POLICIES[reference.column.table.name].label.lower().removesuffix('s')} does not exist")
    changes = {}
    for name, value in converted.items():
        old = getattr(row, name)
        if creating or old != value:
            changes[name] = [None if creating else _json(old), _json(value)]
            setattr(row, name, value)
    if secret is not None:
        _set_secret(p, row, secret)
        changes[SECRET_INPUTS[p.model.__tablename__][0]] = ["(hidden)", "(changed)"]
    _check(p, row)
    return changes


def _set_secret(p: Policy, row, value: str) -> None:
    from .security import hash_password, sha256_hex

    if p.model is models.User:
        if len(value) < 12:
            raise Refused("New password must have at least 12 characters")
        row.password_hash = hash_password(value)
    else:
        row.flag_hash = sha256_hex(value.strip())


def _check(p: Policy, row) -> None:
    """Rules a column type cannot express."""
    positive = ("cpu", "ram_gb", "ttl_minutes_default", "ttl_minutes_max", "points", "instance_quota", "cpu_cap", "ram_cap_gb")
    for name in positive:
        value = getattr(row, name, None)
        if isinstance(value, int) and value < 1:
            raise Refused(f"{label_of(name)} must be at least 1")
    if p.model is models.CtfEvent and models.as_utc(row.ends_at) <= models.as_utc(row.starts_at):
        raise Refused("The event must end after it starts")
    if p.model is models.LabTemplate and (row.ttl_minutes_default or 90) > (row.ttl_minutes_max or 240):
        raise Refused("The default time is longer than the longest time allowed")
    if p.model is models.User and ("@" not in (row.email or "") or not (row.handle or "").strip()):
        raise Refused("A user needs a handle and a valid email")
    for name in ("weight_percent", "awarded_percent", "pass_percent", "target_percent", "grade"):
        value = getattr(row, name, None)
        if isinstance(value, int) and not 0 <= value <= 100:
            raise Refused(f"{label_of(name)} must be between 0 and 100")


def guard_account(actor_id: str, actor_role: Role, row, new_role: Role | None = None) -> None:
    """Same rule as the users console: administrators manage students and
    teachers, only a superadministrator touches administrators, and nobody
    changes their own role or removes their own account here."""
    protected = (Role.admin, Role.superadmin)
    if row.id == actor_id and new_role is not None and new_role is not row.role:
        raise Refused("You cannot change your own role")
    if actor_role is not Role.superadmin and row.id != actor_id and (row.role in protected or new_role in protected):
        raise Refused("Only a superadministrator can manage administrator accounts")


# -- deleting ------------------------------------------------------------------


def _children() -> dict[str, list[tuple[str, str, bool]]]:
    """table -> [(child table, child column, nullable)]"""
    out: dict[str, list[tuple[str, str, bool]]] = {}
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            for reference in column.foreign_keys:
                out.setdefault(reference.column.table.name, []).append((table.name, column.name, bool(column.nullable)))
    return out


def impact(db: Session, p: Policy, row) -> tuple[list[tuple[Policy, object]], list[tuple[object, str]]]:
    """Everything that goes with ``row``: the rows that cannot exist without
    it (deepest first, ``row`` last), and the optional links to clear."""
    children = _children()
    doomed: dict[tuple[str, str], tuple[Policy, object]] = {}
    unlink: list[tuple[object, str]] = []
    order: list[tuple[str, str]] = []

    def visit(q: Policy, item) -> None:
        name = q.model.__tablename__
        key = (name, getattr(item, pk_name(q)))
        if key in doomed:
            return
        doomed[key] = (q, item)
        for child, column, nullable in children.get(name, []):
            child_policy = POLICIES[child]
            found = db.scalars(select(child_policy.model).where(getattr(child_policy.model, column) == key[1])).all()
            for dependent in found:
                if nullable:
                    unlink.append((dependent, column))
                else:
                    visit(child_policy, dependent)
        order.append(key)

    visit(p, row)
    return [doomed[k] for k in order], unlink


def blockers(rows: list[tuple[Policy, object]]) -> list[str]:
    """Reasons this delete must not happen at all."""
    out = []
    live = [r.id for q, r in rows if q.model is models.Instance and r.state in ACTIVE_STATES]
    if live:
        shown = ", ".join(sorted(live)[:5]) + ("..." if len(live) > 5 else "")
        out.append(f"Labs are still running ({shown}). Destroy them first, or their machines would be left behind.")
    if any(q.model is models.PluginRecord and r.enabled for q, r in rows):
        out.append("The plugin is on. Turn it off first.")
    return out
