"""M2: the assignment as a page -- attachments, questions, answers, turn-in,
per-answer grading, and the legacy shims (docs/roadmap-authoring-and-courses.md)."""

import io
import uuid

from palestrix.config import get_settings
from palestrix.db import SessionLocal
from palestrix import courses_grading
from palestrix.models import Assignment
from palestrix.storage import get_storage

from test_integrations import canvas  # noqa: F401  (fixture)
from test_grading import (
    FINISHED,
    UNFINISHED,
    GradedFakeProvider,
    _create_diff_scheme,
    _publish_template,
    _restore_demo_provider,
    _weights_by_key,
)


def _course(client, teacher, student=None, code="PAG 101"):
    course = client.post(
        "/api/v1/courses",
        json={"code": code, "title": "Assignment Pages", "section": uuid.uuid4().hex[:4]},
        headers=teacher,
    ).json()
    if student:
        assert client.post(f"/api/v1/courses/{course['id']}/enroll", headers=student).status_code == 201
    return course


def _assignment(client, teacher, course, **body):
    resp = client.post(
        f"/api/v1/courses/{course['id']}/assignments",
        json={"title": "Week 3", "kind": "file", **body},
        headers=teacher,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _base(course, assignment):
    return f"/api/v1/courses/{course['id']}/assignments/{assignment['id']}"


def _record_grades(monkeypatch):
    """Capture grade.posted emits (deliveries only persist when a webhook
    subscribes, so record at the call site instead)."""
    seen: list[dict] = []
    real = courses_grading.emit

    def spy(db, event_type, payload):
        if event_type == "grade.posted":
            seen.append(payload)
        return real(db, event_type, payload)

    monkeypatch.setattr(courses_grading, "emit", spy)
    return seen


def test_page_hides_answer_key_and_enforces_access(client, teacher, student, student2):
    course = _course(client, teacher, student)
    assignment = _assignment(client, teacher, course, body_md="# Read this first")
    base = _base(course, assignment)
    put = client.put(
        f"{base}/questions",
        json={"questions": [
            {"kind": "choice", "prompt_md": "Pick", "weight_percent": 100,
             "choices": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}], "correct": ["b"]},
        ]},
        headers=teacher,
    )
    assert put.status_code == 200, put.text
    assert put.json()[0]["correct"] == ["b"]

    page = client.get(base, headers=student)
    assert page.status_code == 200, page.text
    body = page.json()
    assert body["body_md"] == "# Read this first"
    assert body["questions"][0]["correct"] is None  # the key never reaches students
    assert "answer_key" not in page.text

    assert client.get(base, headers=teacher).json()["questions"][0]["correct"] == ["b"]
    assert client.get(base, headers=student2).status_code == 403  # not enrolled

    client.patch(base, json={"status": "archived"}, headers=teacher)
    assert client.get(base, headers=student).status_code == 404


def test_multi_file_attachments_download_and_delete(client, teacher, student):
    course = _course(client, teacher, student)
    assignment = _assignment(client, teacher, course)
    base = _base(course, assignment)
    up = client.post(
        f"{base}/attachments",
        files=[
            ("files", ("notes.pdf", b"%PDF notes", "application/pdf")),
            ("files", ("data.csv", b"a,b\n1,2\n", "text/csv")),
        ],
        headers=teacher,
    )
    assert up.status_code == 201, up.text
    atts = up.json()
    assert [a["filename"] for a in atts] == ["notes.pdf", "data.csv"]

    page = client.get(base, headers=student).json()
    assert [a["filename"] for a in page["attachments"]] == ["notes.pdf", "data.csv"]
    got = client.get(page["attachments"][1]["download_path"], headers=student)
    assert got.status_code == 200 and got.content == b"a,b\n1,2\n"
    assert "attachment;" in got.headers["content-disposition"]

    # Students cannot attach or delete.
    assert client.post(f"{base}/attachments", files=[("files", ("x.txt", b"x"))], headers=student).status_code == 403
    assert client.delete(f"{base}/attachments/{atts[0]['id']}", headers=teacher).status_code == 204
    assert [a["filename"] for a in client.get(base, headers=student).json()["attachments"]] == ["data.csv"]


def test_oversize_attachment_stores_nothing(client, teacher, monkeypatch):
    monkeypatch.setattr(get_settings(), "course_file_max_mb", 1)
    course = _course(client, teacher)
    assignment = _assignment(client, teacher, course)
    resp = client.post(
        f"{_base(course, assignment)}/attachments",
        files=[("files", ("ok.txt", b"fine")), ("files", ("huge.bin", b"\0" * (1024 * 1024 + 1)))],
        headers=teacher,
    )
    assert resp.status_code == 413
    assert client.get(_base(course, assignment), headers=teacher).json()["attachments"] == []


def test_question_weights_must_total_100(client, teacher):
    course = _course(client, teacher)
    base = _base(course, _assignment(client, teacher, course))
    resp = client.put(
        f"{base}/questions",
        json={"questions": [
            {"kind": "text", "weight_percent": 60},
            {"kind": "text", "weight_percent": 30},
            {"kind": "text", "graded": False, "weight_percent": 0},
        ]},
        headers=teacher,
    )
    assert resp.status_code == 422
    assert resp.json()["detail"]["error"] == "weights_must_total_100"
    assert resp.json()["detail"]["total"] == 90


def test_draft_turn_in_scores_choice_and_teacher_grades_text(client, teacher, student, monkeypatch):
    posted = _record_grades(monkeypatch)
    course = _course(client, teacher, student)
    assignment = _assignment(client, teacher, course, kind="quiz")
    base = _base(course, assignment)
    questions = client.put(
        f"{base}/questions",
        json={"questions": [
            {"kind": "text", "prompt_md": "Explain", "weight_percent": 60},
            {"kind": "choice", "prompt_md": "Port?", "weight_percent": 40,
             "choices": [{"id": "22", "label": "22"}, {"id": "80", "label": "80"}], "correct": ["22"]},
            {"kind": "text", "prompt_md": "Feedback (ungraded)", "graded": False},
        ]},
        headers=teacher,
    ).json()
    text_q, choice_q, ungraded_q = (q["id"] for q in questions)

    # Answers save as a draft, in any order, and can be changed.
    r = client.put(f"{base}/submission/answers/{choice_q}", json={"choice_ids": ["80"]}, headers=student)
    assert r.status_code == 200, r.text and r.json()["status"] == "draft"
    client.put(f"{base}/submission/answers/{choice_q}", json={"choice_ids": ["22"]}, headers=student)
    client.put(f"{base}/submission/answers/{text_q}", json={"text": "Because SSH."}, headers=student)
    assert client.put(f"{base}/submission/answers/{choice_q}", json={"choice_ids": ["99"]}, headers=student).status_code == 422

    turned = client.post(f"{base}/submission/turn-in", headers=student)
    assert turned.status_code == 200, turned.text
    sub = turned.json()
    assert sub["status"] == "submitted"
    awards = {a["question_id"]: a["awarded_percent"] for a in sub["answers"]}
    assert awards[choice_q] == 40
    assert sub["grade"] is None and sub["provisional"] == 40  # text still waits for the teacher
    assert posted == []

    # Turned in means locked.
    assert client.put(f"{base}/submission/answers/{text_q}", json={"text": "edit"}, headers=student).status_code == 409
    assert client.post(f"{base}/submission/turn-in", headers=student).status_code == 409

    # The teacher grades the text answer; the total is final and posted.
    assert client.post(
        f"{base}/submissions/{sub['id']}/answers/{text_q}/grade",
        json={"awarded_percent": 70}, headers=teacher,
    ).status_code == 422  # over the question's weight
    assert client.post(
        f"{base}/submissions/{sub['id']}/answers/{ungraded_q}/grade",
        json={"awarded_percent": 0}, headers=teacher,
    ).status_code == 422
    graded = client.post(
        f"{base}/submissions/{sub['id']}/answers/{text_q}/grade",
        json={"awarded_percent": 50, "feedback": "Mention the port."}, headers=teacher,
    )
    assert graded.status_code == 200, graded.text
    assert graded.json()["grade"] == 90
    assert [p["grade"] for p in posted] == [90]
    detail = client.get(f"{base}/submissions/{sub['id']}", headers=teacher).json()
    assert {x["question_id"]: x["feedback"] for x in detail["answers"]}[text_q] == "Mention the port."
    assert client.get(f"{base}/submissions/{sub['id']}", headers=student).status_code == 403
    book = client.get(f"{base}/submissions", headers=teacher).json()
    assert book[0]["grade"] == 90


def test_closed_assignment_refuses_answers_and_turn_in(client, teacher, student):
    course = _course(client, teacher, student)
    assignment = _assignment(client, teacher, course)
    base = _base(course, assignment)
    client.patch(base, json={"status": "closed"}, headers=teacher)
    assert client.post(f"{base}/submission/turn-in", headers=student).status_code == 409
    assert client.put(f"{base}/submission/answers/virtual", json={"text": "x"}, headers=student).status_code == 409


def test_file_answer_upload_and_access(client, teacher, student, student2):
    course = _course(client, teacher, student)
    client.post(f"/api/v1/courses/{course['id']}/enroll", headers=student2)
    assignment = _assignment(client, teacher, course, kind="file")
    base = _base(course, assignment)
    # A legacy file assignment answers through its virtual question.
    up = client.put(
        f"{base}/submission/answers/virtual/file",
        files={"file": ("report.pdf", b"%PDF my report", "application/pdf")},
        headers=student,
    )
    assert up.status_code == 200, up.text
    sub = up.json()
    qid = sub["answers"][0]["question_id"]
    assert qid != "virtual" and sub["answers"][0]["filename"] == "report.pdf"
    path = f"{base}/submissions/{sub['id']}/answers/{qid}/file"
    assert client.get(path, headers=student).content == b"%PDF my report"
    assert client.get(path, headers=teacher).content == b"%PDF my report"
    assert client.get(path, headers=student2).status_code == 403
    # The page now shows the real question.
    assert client.get(base, headers=student).json()["questions"][0]["id"] == qid


def test_removing_answered_question_needs_force(client, teacher, student):
    course = _course(client, teacher, student)
    base = _base(course, _assignment(client, teacher, course))
    qs = client.put(
        f"{base}/questions",
        json={"questions": [{"kind": "text", "weight_percent": 50}, {"kind": "text", "weight_percent": 50}]},
        headers=teacher,
    ).json()
    client.put(f"{base}/submission/answers/{qs[1]['id']}", json={"text": "hi"}, headers=student)
    keep_first = {"questions": [{"id": qs[0]["id"], "kind": "text", "weight_percent": 100}]}
    assert client.put(f"{base}/questions", json=keep_first, headers=teacher).status_code == 409
    forced = client.put(f"{base}/questions?force=true", json=keep_first, headers=teacher)
    assert forced.status_code == 200 and [q["id"] for q in forced.json()] == [qs[0]["id"]]


def test_legacy_assignment_presents_one_attachment_and_virtual_question(client, teacher, student):
    course = _course(client, teacher, student)
    assignment = _assignment(client, teacher, course, kind="lab")
    # An assignment made the old way: a single storage_key, no rows.
    get_storage().put("lab-archives", "legacy/handout.txt", io.BytesIO(b"old handout"), 11)
    db = SessionLocal()
    db.get(Assignment, assignment["id"]).storage_key = "lab-archives/legacy/handout.txt"
    db.commit()
    db.close()
    page = client.get(_base(course, assignment), headers=student).json()
    assert [(a["id"], a["filename"], a["size"]) for a in page["attachments"]] == [("legacy", "handout.txt", 11)]
    assert client.get(page["attachments"][0]["download_path"], headers=student).content == b"old handout"
    assert [(q["id"], q["kind"], q["weight_percent"]) for q in page["questions"]] == [("virtual", "lab", 100)]


def test_old_submit_route_still_works(client, teacher, student):
    course = _course(client, teacher, student)
    assignment = _assignment(client, teacher, course)
    base = _base(course, assignment)
    first = client.post(f"{base}/submissions", params={"text": "done"}, headers=student)
    assert first.status_code == 201
    assert client.post(f"{base}/submissions", headers=student).status_code == 409
    assert client.get(base, headers=student).json()["submission"]["status"] == "submitted"


def test_lab_question_autograde_flows_into_the_answer(client, teacher, student):
    """A lab + quiz assignment (lab 60, choice 40): turning in grades the lab
    from the running instance through write_back into the lab answer."""
    from palestrix.providers import register_provider

    template = _publish_template(client, teacher)
    scheme = _create_diff_scheme(client, teacher, template["id"]).json()
    weights = _weights_by_key(scheme, {"ssh": 50, "motd": 30, "file-insecure-tool-conf": 20})
    client.patch(f"/api/v1/grading/schemes/{scheme['id']}/weights", json={"weights": weights}, headers=teacher)
    assert client.post(f"/api/v1/grading/schemes/{scheme['id']}/publish", headers=teacher).status_code == 200

    course = _course(client, teacher, student, code="LAB 220")
    assignment = _assignment(client, teacher, course, kind="lab", lab_template_id=template["id"])
    base = _base(course, assignment)
    qs = client.put(
        f"{base}/questions",
        json={"questions": [
            {"kind": "lab", "lab_template_id": template["id"], "weight_percent": 60},
            {"kind": "choice", "weight_percent": 40,
             "choices": [{"id": "y", "label": "yes"}, {"id": "n", "label": "no"}], "correct": ["y"]},
        ]},
        headers=teacher,
    )
    assert qs.status_code == 200, qs.text
    lab_q, choice_q = (q["id"] for q in qs.json())

    GradedFakeProvider.filesystem = {
        "/etc/ssh/sshd_config": FINISHED["etc/ssh/sshd_config"],
        "/etc/ssh/sshd_config.d/hardening.conf": FINISHED["etc/ssh/sshd_config.d/hardening.conf"],
        "/etc/motd": UNFINISHED["etc/motd"],
        "/etc/insecure-tool.conf": UNFINISHED["etc/insecure-tool.conf"],
    }
    register_provider(GradedFakeProvider())
    try:
        inst = client.post("/api/v1/instances", json={"template_id": template["id"]}, headers=student).json()
        assert inst["state"] == "running"
        page = client.get(base, headers=student).json()
        assert page["labs"][lab_q]["id"] == inst["id"]

        client.put(f"{base}/submission/answers/{choice_q}", json={"choice_ids": ["y"]}, headers=student)
        turned = client.post(f"{base}/submission/turn-in", headers=student)
        assert turned.status_code == 200, turned.text
        sub = turned.json()
        awards = {a["question_id"]: a for a in sub["answers"]}
        # The checker passed ssh (50 of 100) -> half of the lab question's 60.
        assert awards[lab_q]["awarded_percent"] == 30
        assert awards[lab_q]["instance_id"] == inst["id"]
        assert awards[choice_q]["awarded_percent"] == 40
        assert sub["grade"] == 70
        client.delete(f"/api/v1/instances/{inst['id']}", headers=student)
    finally:
        _restore_demo_provider()


def test_racing_first_saves_share_one_draft(client, teacher, student):
    """Two first saves landing together must not 500 on the unique
    (assignment, user) constraint: the loser reuses the winner's draft."""
    from palestrix.api.assignment_pages import _create_draft
    from palestrix.models import Submission

    course = _course(client, teacher, student)
    assignment = _assignment(client, teacher, course)
    me = client.get("/api/v1/auth/me", headers=student).json()["id"]
    db = SessionLocal()
    a = db.get(Assignment, assignment["id"])
    first = _create_draft(db, a, me)
    db.commit()
    other = SessionLocal()
    try:
        # A second session that has not seen the first row yet.
        second = _create_draft(other, other.get(Assignment, assignment["id"]), me)
        assert second.id == first.id
        assert other.query(Submission).filter_by(assignment_id=a.id, user_id=me).count() == 1
    finally:
        other.close()
        db.close()


def test_answer_level_grade_queues_canvas_passback(client, canvas, teacher, student):
    """Risk table, roadmap §5: per-answer grading must reach Canvas exactly like
    a whole-submission grade did (Submission.grade stays the 0-100 total)."""
    from test_integrations import ISSUER, _id_token, _initiate, _linked_course_with_lab

    setup = _linked_course_with_lab(client, teacher, canvas_course_id="81")
    course_id, assignment_id, link_id = setup["course"]["id"], setup["assignment"]["id"], setup["link"]["id"]
    state, nonce = _initiate(client)
    launch = client.post(
        "/api/v1/integrations/canvas/launch",
        data={
            "id_token": _id_token(
                nonce, email="stud1@example.edu", sub="canvas-stud-1", canvas_course_id="81",
                template_id=setup["template"]["id"], context_id="ctx-81",
                resource_link_id=f"rl-{uuid.uuid4().hex[:6]}",
                lineitem=f"{ISSUER}/api/lti/courses/81/line_items/11?type=external",
            ),
            "state": state,
        },
        follow_redirects=False,
    )
    assert launch.status_code == 303, launch.text
    client.post(f"/api/v1/courses/{course_id}/enroll", headers=student)

    base = f"/api/v1/courses/{course_id}/assignments/{assignment_id}"
    [q] = client.put(f"{base}/questions", json={"questions": [{"kind": "text", "weight_percent": 100}]}, headers=teacher).json()
    client.put(f"{base}/submission/answers/{q['id']}", json={"text": "my answer"}, headers=student)
    sub = client.post(f"{base}/submission/turn-in", headers=student).json()
    assert client.get(f"/api/v1/integrations/links/{link_id}/grades", headers=teacher).json() == []  # not final yet

    graded = client.post(f"{base}/submissions/{sub['id']}/answers/{q['id']}/grade", json={"awarded_percent": 77}, headers=teacher)
    assert graded.status_code == 200 and graded.json()["grade"] == 77
    rows = client.get(f"/api/v1/integrations/links/{link_id}/grades", headers=teacher).json()
    assert len(rows) == 1 and rows[0]["student_handle"] == "stud1"
    assert canvas[1]["scores"][-1]["scoreGiven"] == 77.0
