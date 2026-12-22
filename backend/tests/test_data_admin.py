"""The admin data manager: every table is covered, and the safeguards hold."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from palestrix import data_admin as rules
from palestrix.db import Base, SessionLocal
from palestrix.models import AuditEntry, Challenge, Instance, InstanceState, LedgerEntry, User
from palestrix.security import sha256_hex, verify_password

URL = "/api/v1/admin/data"


def _tag():
    return uuid.uuid4().hex[:6]


def _new(client, headers, table, status=201, **values):
    resp = client.post(f"{URL}/{table}", json={"values": values}, headers=headers)
    assert resp.status_code == status, resp.text
    return resp.json()


def _id(handle):
    with SessionLocal() as db:
        return db.query(User).filter_by(handle=handle).one().id


def test_every_table_has_a_policy_and_no_secret_leaks(client, superadmin):
    assert set(rules.POLICIES) == {t.name for t in Base.metadata.sorted_tables}
    listed = {t["name"] for t in client.get(URL, headers=superadmin).json()}
    assert listed == set(rules.POLICIES)
    for name, p in rules.POLICIES.items():
        columns = set(rules.table_of(p).columns.keys())
        assert {*p.hidden, *p.locked, *p.create_only, *p.files, *p.choices, p.title} <= columns, name
        assert p.why or p.allow == rules.ALL or name == "audit_entries", f"{name} does not say why it is limited"
        for column in columns:
            if any(word in column for word in ("hash", "secret", "public_key")) and column != "sample_sha256":
                assert column in p.hidden, f"{name}.{column} would be shown"
        assert client.get(f"{URL}/{name}/schema", headers=superadmin).status_code == 200
        page = client.get(f"{URL}/{name}?limit=5&q=a", headers=superadmin)
        assert page.status_code == 200, (name, page.text)
        assert client.get(f"{URL}/{name}/options?q=a", headers=superadmin).status_code == 200


@pytest.mark.parametrize("role", ["student", "teacher"])
def test_only_administrators_may_use_it(client, request, role):
    headers = request.getfixturevalue(role)
    assert client.get(URL, headers=headers).status_code == 403
    assert client.get(f"{URL}/users", headers=headers).status_code == 403
    assert client.delete(f"{URL}/users/x", headers=headers).status_code == 403


def test_create_read_update_delete_and_the_audit_trail(client, admin):
    tag = _tag()
    course = _new(client, admin, "courses", code="CS 1", title=f"Course {tag}", section="A", teacher_id=_id("teach1"), tenant_id="test-tenant")
    page = client.get(f"{URL}/courses?q={tag}", headers=admin).json()
    assert page["total"] == 1 and page["names"]["teacher_id"][course["teacher_id"]] == "teach1"
    assert client.get(f"{URL}/courses?q=teach1&limit=200", headers=admin).json()["total"] >= 1  # by who it belongs to

    key = f"{URL}/courses/{course['id']}"
    changed = client.patch(key, json={"values": {"title": f"Renamed {tag}"}}, headers=admin)
    assert changed.status_code == 200 and changed.json()["title"] == f"Renamed {tag}"
    assert client.delete(key, headers=admin).json()["deleted"] == 1
    assert client.get(key, headers=admin).status_code == 404
    with SessionLocal() as db:
        trail = db.query(AuditEntry).filter_by(row_key=course["id"]).order_by(AuditEntry.created_at).all()
    assert [e.action for e in trail] == ["create", "update", "delete"]
    assert trail[1].changes == {"title": [f"Course {tag}", f"Renamed {tag}"]} and trail[1].actor_id == _id("admin1") and trail[1].actor == "admin1"
    assert client.delete(f"{URL}/audit_entries/{trail[0].id}", headers=admin).status_code == 409


def test_deleting_a_course_shows_and_needs_confirmation_of_what_goes_with_it(client, admin):
    course = _new(client, admin, "courses", code="CS 2", title=f"Full {_tag()}", section="A", teacher_id=_id("teach1"))
    _new(client, admin, "enrollments", course_id=course["id"], user_id=_id("stud1"))
    work = _new(client, admin, "assignments", course_id=course["id"], title="Essay")
    _new(client, admin, "assignment_questions", assignment_id=work["id"], kind="text", prompt_md="Why?", weight_percent=100)
    key = f"{URL}/courses/{course['id']}"
    impact = client.get(f"{key}/impact", headers=admin).json()
    assert {(d["label"], d["count"]) for d in impact["also_deletes"]} == {("Enrollments", 1), ("Assignments", 1), ("Assignment questions", 1)}
    refused = client.delete(key, headers=admin)
    assert refused.status_code == 409 and refused.json()["detail"] == {"error": "has_dependents", "count": 3}
    assert client.delete(f"{key}?cascade=true", headers=admin).json()["deleted"] == 4
    assert client.get(f"{URL}/assignments/{work['id']}", headers=admin).status_code == 404


def test_a_user_with_a_running_lab_cannot_be_deleted(client, admin, teacher):
    tag = _tag()
    user = _new(client, admin, "users", handle=f"gone{tag}", name="Gone", email=f"{tag}@example.edu", tenant_id="test-tenant", password="a-long-password-1")
    with SessionLocal() as db:
        assert verify_password("a-long-password-1", db.get(User, user["id"]).password_hash)
    lab = _new(client, admin, "lab_templates", slug=f"d-{tag}:1.0", title="L", owner_id=_id("teach1"))
    with SessionLocal() as db:
        db.add(Instance(id=f"lab-{int(tag, 16)}", template_id=lab["id"], owner_id=user["id"], tenant_id="test-tenant", state=InstanceState.running))
        db.commit()
    key = f"{URL}/users/{user['id']}"
    refused = client.delete(f"{key}?cascade=true", headers=admin)
    assert refused.status_code == 409 and "still running" in refused.json()["detail"]
    with SessionLocal() as db:
        db.get(Instance, f"lab-{int(tag, 16)}").state = InstanceState.expired
        db.commit()
    assert client.delete(f"{key}?cascade=true", headers=admin).status_code == 200


def test_administrator_accounts_are_protected(client, admin, superadmin):
    boss, me = _id("super1"), _id("admin1")
    assert client.patch(f"{URL}/users/{boss}", json={"values": {"password": "take-over-now-1"}}, headers=admin).status_code == 422
    assert client.patch(f"{URL}/users/{_id('stud1')}", json={"values": {"role": "superadmin"}}, headers=admin).status_code == 422
    assert client.patch(f"{URL}/users/{me}", json={"values": {"role": "superadmin"}}, headers=admin).status_code == 422
    assert client.delete(f"{URL}/users/{boss}?cascade=true", headers=admin).status_code == 403
    assert client.delete(f"{URL}/users/{me}?cascade=true", headers=admin).status_code == 409
    _new(client, admin, "users", 422, handle="x1x", name="X", email="x1@example.edu", role="admin")
    assert client.delete(f"{URL}/users/{boss}?cascade=true", headers=superadmin).status_code == 409  # own account


def test_the_ledger_is_corrected_by_adding(client, admin):
    entry = _new(client, admin, "ledger_entries", user_id=_id("stud1"), delta=-50, reason="correction")
    key = f"{URL}/ledger_entries/{entry['id']}"
    assert client.patch(key, json={"values": {"delta": 999}}, headers=admin).status_code == 409
    assert "append-only" in client.delete(key, headers=admin).json()["detail"]
    with SessionLocal() as db:
        assert db.get(LedgerEntry, entry["id"]).delta == -50


def test_flags_and_passwords_go_in_but_never_come_out(client, admin):
    now = datetime.now(timezone.utc)
    event = _new(client, admin, "ctf_events", title=f"E {_tag()}", starts_at=now.isoformat(), ends_at=(now + timedelta(hours=2)).isoformat(), created_by=_id("teach1"))
    values = dict(event_id=event["id"], title="C", category="crypto", points=100, created_by=_id("teach1"))
    _new(client, admin, "challenges", 422, **values)  # a challenge without a flag cannot be solved
    challenge = _new(client, admin, "challenges", flag="plx{ok}", **values)
    assert not any("flag" in k for k in challenge)
    with SessionLocal() as db:
        assert db.get(Challenge, challenge["id"]).flag_hash == sha256_hex("plx{ok}")
        assert "plx{ok}" not in str([e.changes for e in db.query(AuditEntry).filter_by(row_key=challenge["id"])])


def test_bad_values_are_refused_in_plain_words(client, admin):
    teacher, now = _id("teach1"), datetime.now(timezone.utc)
    cases = [
        ("courses", dict(code="X", title="", section="A", teacher_id=teacher), "Title is required"),
        ("courses", dict(code="X", title="T", section="A", teacher_id="nobody"), "that user does not exist"),
        ("ctf_events", dict(title="E", created_by=teacher, starts_at=now.isoformat(), ends_at=now.isoformat()), "end after it starts"),
        ("lab_templates", dict(slug="z:1", title="Z", owner_id=teacher, cpu=0), "vCPU must be at least 1"),
        ("lab_templates", dict(slug="z:1", title="Z", owner_id=teacher, cpu="many"), "vCPU is not a valid integer"),
        ("lab_templates", dict(slug="z:1", title="Z", owner_id=teacher, kind="mainframe"), "must be one of: container, vm"),
        ("lab_templates", dict(slug="z:1", title="Z", owner_id=teacher, archive_key="isos/x"), "cannot be set here"),
        ("users", dict(handle="ab", name="A", email="not-an-email"), "valid email"),
        ("users", dict(handle="ab", name="A", email="a@b.c", password="short"), "at least 12"),
        ("writeups", dict(author_id=teacher, title="T", body_md="b", tags="crypto"), "Tags is not a valid json"),
    ]
    for table, values, message in cases:
        resp = client.post(f"{URL}/{table}", json={"values": values}, headers=admin)
        assert resp.status_code == 422 and message in resp.json()["detail"], (table, values, resp.text)
    dup = dict(handle="stud1", name="A", email="other@example.edu")
    assert client.post(f"{URL}/users", json={"values": dup}, headers=admin).status_code == 409


def test_a_new_tenant_gets_its_network(client, admin):
    tenant = _new(client, admin, "tenants", id=f"dm-{_tag()}", name="From the data manager")
    assert tenant["vlan_id"] and tenant["network_cidr"]
    key = f"{URL}/tenants/{tenant['id']}"
    assert client.patch(key, json={"values": {"vlan_id": 5}}, headers=admin).status_code == 422
    assert client.patch(key, json={"values": {"instance_quota": 9}}, headers=admin).json()["instance_quota"] == 9
    client.patch(key, json={"values": {"archived": True}}, headers=admin)  # one active tenant is what other tests expect
