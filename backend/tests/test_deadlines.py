"""M4: the student dashboard's deadlines (docs/roadmap-authoring-and-courses.md §3.5)."""

import uuid
from datetime import datetime, timedelta, timezone


def _iso(days: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def _course(client, teacher, student=None):
    course = client.post(
        "/api/v1/courses",
        json={"code": f"DL {uuid.uuid4().hex[:3]}", "title": "Deadlines", "section": "A"},
        headers=teacher,
    ).json()
    if student:
        client.post(f"/api/v1/courses/{course['id']}/enroll", headers=student)
    return course


def _assign(client, teacher, course, title, due_days=None, **extra):
    body = {"title": title, "kind": "quiz", **extra}
    if due_days is not None:
        body["due_at"] = _iso(due_days)
    return client.post(f"/api/v1/courses/{course['id']}/assignments", json=body, headers=teacher).json()


def _mine(client, student, **params):
    resp = client.get("/api/v1/courses/deadlines", params=params, headers=student)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_deadlines_order_window_and_states(client, teacher, student, student2):
    course = _course(client, teacher, student)
    other = _course(client, teacher, student2)  # not the student's course
    tag = uuid.uuid4().hex[:5]
    soon = _assign(client, teacher, course, f"{tag} soon", 2)
    later = _assign(client, teacher, course, f"{tag} later", 9)
    undated = _assign(client, teacher, course, f"{tag} undated")
    overdue = _assign(client, teacher, course, f"{tag} overdue", -3)
    far = _assign(client, teacher, course, f"{tag} far", 60)
    archived = _assign(client, teacher, course, f"{tag} archived", 1)
    client.patch(f"/api/v1/courses/{course['id']}/assignments/{archived['id']}", json={"status": "archived"}, headers=teacher)
    _assign(client, teacher, other, f"{tag} elsewhere", 1)

    base = f"/api/v1/courses/{course['id']}/assignments"
    # draft on "soon", turned in on "later", turned in + graded on "overdue"
    client.put(f"{base}/{soon['id']}/submission/answers/virtual", json={"text": "wip"}, headers=student)
    client.post(f"{base}/{later['id']}/submission/turn-in", headers=student)
    client.put(f"{base}/{overdue['id']}/submission/answers/virtual", json={"text": "done"}, headers=student)
    turned = client.post(f"{base}/{overdue['id']}/submission/turn-in", headers=student).json()
    qid = turned["answers"][0]["question_id"]
    client.post(f"{base}/{overdue['id']}/submissions/{turned['id']}/answers/{qid}/grade", json={"awarded_percent": 88}, headers=teacher)

    rows = [r for r in _mine(client, student) if r["title"].startswith(tag)]
    # Window: the graded overdue item and the 60-day item drop out; the
    # archived and other-course items never appear; undated sorts last.
    assert [r["title"] for r in rows] == [f"{tag} soon", f"{tag} later", f"{tag} undated"]
    states = {r["title"]: r["state"] for r in rows}
    assert states == {f"{tag} soon": "draft", f"{tag} later": "submitted", f"{tag} undated": "not_started"}
    assert rows[0]["course_code"] == course["code"]

    everything = {r["title"]: r for r in _mine(client, student, all="true") if r["title"].startswith(tag)}
    assert set(everything) == {f"{tag} {n}" for n in ("soon", "later", "undated", "overdue", "far")}
    assert everything[f"{tag} overdue"]["state"] == "graded" and everything[f"{tag} overdue"]["grade"] == 88
    assert list(everything)[-1] == f"{tag} undated"  # nulls last
    assert list(everything)[0] == f"{tag} overdue"


def test_overdue_unsubmitted_stays_on_the_list(client, teacher, student):
    course = _course(client, teacher, student)
    tag = uuid.uuid4().hex[:5]
    _assign(client, teacher, course, f"{tag} missed", -5)
    rows = [r for r in _mine(client, student) if r["title"].startswith(tag)]
    assert [(r["title"], r["state"]) for r in rows] == [(f"{tag} missed", "not_started")]


def test_deadlines_are_student_only(client, teacher, admin):
    assert client.get("/api/v1/courses/deadlines", headers=teacher).status_code == 403
    assert client.get("/api/v1/courses/deadlines", headers=admin).status_code == 403
