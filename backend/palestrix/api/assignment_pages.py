"""The assignment as a page (roadmap M2, docs/roadmap-authoring-and-courses.md §3.3).

Everything a student needs on one screen: the teacher's content, every
attachment, the questions, their own draft answers, and their live instance
for any lab question. Students answer in any order (a draft), then turn in;
choice and lab questions score themselves, text and file questions wait for
the teacher. ``Submission.grade`` stays the 0-100 total the gradebook and
Canvas passback read, recomputed from the answers.

Lives beside api/courses.py (same ``/courses`` prefix) so that module keeps the
course and roster surface it already had.
"""

from __future__ import annotations

import posixpath

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import grading, schemas
from ..config import get_settings
from ..courses_grading import (
    LEGACY_ATTACHMENT_ID,
    VIRTUAL_QUESTION_ID,
    answers_for,
    effective_attachments,
    effective_questions,
    grade_state,
    materialize_questions,
    next_attachment_position,
    post_grade,
    real_questions,
    recompute,
    resolve_question,
    score_choice,
)
from ..db import SessionLocal, get_db
from ..events import dispatch_pending
from ..grading.weights import validate_weights
from ..models import (
    Assignment,
    AssignmentAttachment,
    AssignmentQuestion,
    Course,
    Enrollment,
    GradingScheme,
    Instance,
    InstanceState,
    LabTemplate,
    Role,
    Submission,
    SubmissionAnswer,
    uid,
    utcnow,
)
from ..rbac import Principal
from ..storage import get_storage
from ._files import checked_upload, stream_download
from .courses import _assignment_or_404, _assignment_out, _course_or_404, _require_course_teacher
from .deps import get_principal, require_capability
from .instances import _instance_out

router = APIRouter(prefix="/courses", tags=["assignment pages"])

BASE = "/{course_id}/assignments/{assignment_id}"
ALIVE = (InstanceState.requested, InstanceState.provisioning, InstanceState.running, InstanceState.stopped)


# -- access --------------------------------------------------------------------


def _is_enrolled(db: Session, course_id: str, user_id: str) -> bool:
    return (
        db.scalar(
            select(Enrollment.id).where(
                Enrollment.course_id == course_id, Enrollment.user_id == user_id
            )
        )
        is not None
    )


def _load(
    db: Session, principal: Principal, course_id: str, assignment_id: str
) -> tuple[Course, Assignment, bool]:
    """Course and assignment for a reader; returns whether the reader teaches it.
    Students must be enrolled and never see archived assignments (404, the
    same answer as a missing one). Mirrors list_assignments: teachers must own
    the course; admins and superadmins read everything."""
    course = _course_or_404(db, course_id)
    assignment = _assignment_or_404(db, course_id, assignment_id)
    if principal.role is Role.student:
        if not _is_enrolled(db, course_id, principal.user_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "not enrolled")
        if assignment.status == "archived":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such assignment")
        return course, assignment, False
    if principal.role is Role.teacher:
        _require_course_teacher(principal, course)
    return course, assignment, True


def _teacher(db: Session, principal: Principal, course_id: str, assignment_id: str) -> tuple[Course, Assignment]:
    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    return course, _assignment_or_404(db, course_id, assignment_id)


def _cap_bytes() -> int:
    return get_settings().course_file_max_mb * 1024 * 1024


# -- serialisation -------------------------------------------------------------


def _question_out(q: AssignmentQuestion, teacher: bool) -> schemas.QuestionOut:
    return schemas.QuestionOut(
        id=q.id,
        position=q.position,
        kind=q.kind,
        prompt_md=q.prompt_md or "",
        weight_percent=q.weight_percent,
        graded=q.graded,
        lab_template_id=q.lab_template_id,
        choices=list(q.choices or []),
        correct=list((q.answer_key or {}).get("correct") or []) if teacher else None,
    )


def _submission_out(db: Session, assignment: Assignment, sub: Submission) -> schemas.SubmissionDetailOut:
    grade, provisional = grade_state(db, assignment, sub)
    return schemas.SubmissionDetailOut(
        id=sub.id,
        user_id=sub.user_id,
        status=sub.status or "submitted",
        grade=sub.grade if grade is None and provisional is None else grade,
        provisional=provisional,
        submitted_at=sub.submitted_at,
        turned_in_at=sub.turned_in_at,
        answers=[
            schemas.AnswerOut(
                question_id=a.question_id,
                text=a.text,
                filename=a.filename,
                choice_ids=a.choice_ids,
                instance_id=a.instance_id,
                grade_check_id=a.grade_check_id,
                awarded_percent=a.awarded_percent,
                feedback=a.feedback,
                updated_at=a.updated_at,
            )
            for a in answers_for(db, sub).values()
        ],
    )


def _own_submission(db: Session, assignment: Assignment, user_id: str) -> Submission | None:
    return db.scalar(
        select(Submission).where(
            Submission.assignment_id == assignment.id, Submission.user_id == user_id
        )
    )


def _live_instance(db: Session, user_id: str, template_id: str | None) -> Instance | None:
    if not template_id:
        return None
    return db.scalar(
        select(Instance)
        .where(
            Instance.owner_id == user_id,
            Instance.template_id == template_id,
            Instance.state.in_(ALIVE),
        )
        .order_by(Instance.created_at.desc())
    )


def _page(db: Session, principal: Principal, course: Course, assignment: Assignment, teacher: bool) -> schemas.AssignmentPageOut:
    questions = effective_questions(db, assignment)
    sub = _own_submission(db, assignment, principal.user_id)
    labs: dict[str, schemas.InstanceOut | None] = {}
    for q in questions:
        if q.kind == "lab":
            inst = _live_instance(db, principal.user_id, q.lab_template_id)
            labs[q.id] = _instance_out(db, inst) if inst else None
    base = f"/api/v1/courses/{course.id}/assignments/{assignment.id}/attachments"
    return schemas.AssignmentPageOut(
        assignment=_assignment_out(db, assignment),
        body_md=assignment.body_md or "",
        attachments=[
            schemas.AttachmentOut(
                id=a.id,
                filename=a.filename,
                size=a.size,
                content_type=a.content_type,
                download_path=f"{base}/{a.id}",
            )
            for a in effective_attachments(db, assignment)
        ],
        questions=[_question_out(q, teacher) for q in questions],
        submission=_submission_out(db, assignment, sub) if sub else None,
        labs=labs,
    )


# -- the page ------------------------------------------------------------------


@router.get(BASE, response_model=schemas.AssignmentPageOut)
def assignment_page(
    course_id: str,
    assignment_id: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """The page payload. Students never receive the answer key."""
    course, assignment, teacher = _load(db, principal, course_id, assignment_id)
    return _page(db, principal, course, assignment, teacher)


# -- attachments ---------------------------------------------------------------


@router.post(BASE + "/attachments", response_model=list[schemas.AttachmentOut], status_code=201)
def add_attachments(
    course_id: str,
    assignment_id: str,
    files: list[UploadFile],
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Attach one or more files (each up to PALESTRIX_COURSE_FILE_MAX_MB).
    Every file is size-checked before any is stored, so a 413 stores nothing."""
    course, assignment = _teacher(db, principal, course_id, assignment_id)
    if not files:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "no files")
    checked = [(f, *checked_upload(f, _cap_bytes(), "attachment")) for f in files]
    storage = get_storage()
    position = next_attachment_position(db, assignment)
    created: list[AssignmentAttachment] = []
    try:
        for i, (f, data, size) in enumerate(checked):
            att_id = uid()
            filename = posixpath.basename(f.filename or "attachment") or "attachment"
            key = f"{course.id}/{assignment.id}/{att_id}/{filename}"
            row = AssignmentAttachment(
                id=att_id,
                assignment_id=assignment.id,
                storage_key=storage.put("course-files", key, data, size),
                filename=filename[:256],
                size=size,
                content_type=(f.content_type or "application/octet-stream")[:128],
                position=position + i,
            )
            db.add(row)
            created.append(row)
    finally:
        for _, data, _ in checked:
            data.close()
    db.commit()
    base = f"/api/v1/courses/{course.id}/assignments/{assignment.id}/attachments"
    return [
        schemas.AttachmentOut(
            id=r.id, filename=r.filename, size=r.size, content_type=r.content_type,
            download_path=f"{base}/{r.id}",
        )
        for r in created
    ]


@router.delete(BASE + "/attachments/{attachment_id}", status_code=204)
def remove_attachment(
    course_id: str,
    assignment_id: str,
    attachment_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    _, assignment = _teacher(db, principal, course_id, assignment_id)
    if attachment_id == LEGACY_ATTACHMENT_ID and assignment.storage_key:
        key = assignment.storage_key
        assignment.storage_key = None
    else:
        row = db.get(AssignmentAttachment, attachment_id)
        if row is None or row.assignment_id != assignment.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such attachment")
        key = row.storage_key
        db.delete(row)
    db.commit()
    bucket, _, obj = key.partition("/")
    try:
        get_storage().delete(bucket, obj)
    except Exception:  # noqa: BLE001 -- the row is gone; a stray object is harmless
        pass
    return None


@router.get(BASE + "/attachments/{attachment_id}")
def download_attachment(
    course_id: str,
    assignment_id: str,
    attachment_id: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    _, assignment, _ = _load(db, principal, course_id, assignment_id)
    for a in effective_attachments(db, assignment):
        if a.id == attachment_id:
            bucket, _, key = a.storage_key.partition("/")
            return stream_download(bucket, key, a.filename, a.content_type)
    raise HTTPException(status.HTTP_404_NOT_FOUND, "no such attachment")


# -- questions -----------------------------------------------------------------


def _validate_question(db: Session, q: schemas.QuestionIn) -> None:
    def bad(msg: str):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, msg)

    if q.kind == "lab":
        if not q.lab_template_id or db.get(LabTemplate, q.lab_template_id) is None:
            bad("a lab question needs an existing lab template")
        scheme = db.scalar(
            select(GradingScheme).where(GradingScheme.lab_template_id == q.lab_template_id)
        )
        if q.graded and scheme is not None and scheme.source == "authored" and q.weight_percent != scheme.target_percent:
            bad(f"this lab's rubric totals {scheme.target_percent}%, so its question must weigh {scheme.target_percent}%")
    if q.kind == "choice":
        ids = [c.id for c in q.choices]
        if len(ids) < 2:
            bad("a choice question needs at least two choices")
        if len(set(ids)) != len(ids):
            bad("choice ids must be unique")
        if not set(q.correct) <= set(ids):
            bad("the answer key names a choice that does not exist")
        if q.graded and not q.correct:
            bad("a graded choice question needs at least one correct choice")
    if not q.graded and q.weight_percent:
        bad("an ungraded question carries no weight")


@router.put(BASE + "/questions", response_model=list[schemas.QuestionOut])
def replace_questions(
    course_id: str,
    assignment_id: str,
    body: schemas.QuestionsIn,
    force: bool = False,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Replace the whole ordered question set. Graded weights must total 100.
    Removing a question students have answered needs ``force=true`` (it
    deletes those answers); an item's ``id`` keeps an existing question."""
    _, assignment = _teacher(db, principal, course_id, assignment_id)
    for q in body.questions:
        _validate_question(db, q)
    validate_weights(sum(q.weight_percent for q in body.questions if q.graded), 100)

    existing = {q.id: q for q in real_questions(db, assignment)}
    keep = {q.id for q in body.questions if q.id and q.id in existing}
    unknown = [q.id for q in body.questions if q.id and q.id not in existing and q.id != VIRTUAL_QUESTION_ID]
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"unknown question id {unknown[0]}")
    removed = [qid for qid in existing if qid not in keep]
    if removed:
        answered = db.scalar(
            select(SubmissionAnswer.id).where(SubmissionAnswer.question_id.in_(removed))
        )
        if answered and not force:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "students have answered a question this removes; repeat with force=true to delete those answers",
            )
        db.execute(delete(SubmissionAnswer).where(SubmissionAnswer.question_id.in_(removed)))
        db.execute(delete(AssignmentQuestion).where(AssignmentQuestion.id.in_(removed)))

    for position, q in enumerate(body.questions):
        row = existing.get(q.id) if q.id in keep else None
        if row is None:
            row = AssignmentQuestion(assignment_id=assignment.id)
            db.add(row)
        row.position = position
        row.kind = q.kind
        row.prompt_md = q.prompt_md
        row.weight_percent = q.weight_percent if q.graded else 0
        row.graded = q.graded
        row.lab_template_id = q.lab_template_id if q.kind == "lab" else None
        row.choices = [c.model_dump() for c in q.choices] if q.kind == "choice" else []
        row.answer_key = {"correct": list(q.correct)} if q.kind == "choice" else {}
    db.flush()

    # Re-score what can be re-scored, then re-total every submission with answers.
    questions = real_questions(db, assignment)
    by_id = {q.id: q for q in questions}
    for sub in db.scalars(select(Submission).where(Submission.assignment_id == assignment.id)):
        answers = answers_for(db, sub)
        if not answers:
            continue
        for qid, ans in answers.items():
            q = by_id.get(qid)
            if q is not None and q.kind == "choice" and sub.status == "submitted":
                ans.awarded_percent = score_choice(q, ans.choice_ids) if q.graded else None
        recompute(db, assignment, sub)
    db.commit()
    return [_question_out(q, True) for q in questions]


# -- answering -----------------------------------------------------------------


def _create_draft(db: Session, assignment: Assignment, user_id: str) -> Submission:
    """The caller's first draft. Two first saves can race (a text box saving
    on blur while a choice saves on click), and the second insert would trip
    the one-submission-per-student constraint: on that conflict, use the row
    the other request just made."""
    sub = Submission(assignment_id=assignment.id, user_id=user_id, status="draft")
    try:
        with db.begin_nested():
            db.add(sub)
            db.flush()
        return sub
    except IntegrityError:
        existing = _own_submission(db, assignment, user_id)
        if existing is None:
            raise
        return existing


def _student_draft(
    db: Session, principal: Principal, course_id: str, assignment_id: str, question_id: str
) -> tuple[Assignment, Submission, AssignmentQuestion]:
    if principal.role is not Role.student:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "students answer assignments")
    _, assignment, _ = _load(db, principal, course_id, assignment_id)
    if assignment.status != "open":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"this assignment is {assignment.status} and is not accepting answers",
        )
    sub = _own_submission(db, assignment, principal.user_id)
    if sub is not None and (sub.status or "submitted") != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, "already turned in")
    question = resolve_question(db, assignment, question_id)
    if question is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such question")
    if sub is None:
        sub = _create_draft(db, assignment, principal.user_id)
        if (sub.status or "submitted") != "draft":
            raise HTTPException(status.HTTP_409_CONFLICT, "already turned in")
    return assignment, sub, question


def _answer_row(db: Session, sub: Submission, question: AssignmentQuestion) -> SubmissionAnswer:
    ans = db.scalar(
        select(SubmissionAnswer).where(
            SubmissionAnswer.submission_id == sub.id, SubmissionAnswer.question_id == question.id
        )
    )
    if ans is None:
        ans = SubmissionAnswer(submission_id=sub.id, question_id=question.id)
        db.add(ans)
    return ans


@router.put(BASE + "/submission/answers/{question_id}", response_model=schemas.SubmissionDetailOut)
def save_answer(
    course_id: str,
    assignment_id: str,
    question_id: str,
    body: schemas.AnswerIn,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Save a text or choice answer to the caller's draft (created on first save)."""
    assignment, sub, question = _student_draft(db, principal, course_id, assignment_id, question_id)
    ans = _answer_row(db, sub, question)
    if question.kind == "text":
        ans.text = body.text or ""
    elif question.kind == "choice":
        valid = {c["id"] for c in question.choices or []}
        picked = list(dict.fromkeys(body.choice_ids or []))
        if not set(picked) <= valid:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "unknown choice")
        ans.choice_ids = picked
    elif question.kind == "file":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "upload file answers to …/answers/{question_id}/file")
    else:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "lab questions are answered by doing the lab")
    db.commit()
    return _submission_out(db, assignment, sub)


@router.put(BASE + "/submission/answers/{question_id}/file", response_model=schemas.SubmissionDetailOut)
def save_file_answer(
    course_id: str,
    assignment_id: str,
    question_id: str,
    file: UploadFile,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Upload a file answer (same size cap as attachments); replaces any earlier one."""
    assignment, sub, question = _student_draft(db, principal, course_id, assignment_id, question_id)
    if question.kind != "file":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "this question does not take a file")
    data, size = checked_upload(file, _cap_bytes(), "answer")
    filename = posixpath.basename(file.filename or "answer") or "answer"
    key = f"{course_id}/{assignment.id}/submissions/{principal.user_id}/{question.id}/{filename}"
    storage = get_storage()
    ans = _answer_row(db, sub, question)
    old = ans.storage_key
    try:
        ans.storage_key = storage.put("course-files", key, data, size)
    finally:
        data.close()
    ans.filename = filename[:256]
    db.commit()
    if old and old != ans.storage_key:
        bucket, _, obj = old.partition("/")
        try:
            storage.delete(bucket, obj)
        except Exception:  # noqa: BLE001
            pass
    return _submission_out(db, assignment, sub)


@router.post(BASE + "/submission/turn-in", response_model=schemas.SubmissionDetailOut)
def turn_in(
    course_id: str,
    assignment_id: str,
    background: BackgroundTasks,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Draft -> submitted. Choice answers score against the key; each lab
    question is graded from the student's running instance when there is one
    (otherwise the lab's own stop/destroy/TTL triggers grade it later)."""
    if principal.role is not Role.student:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "students turn in assignments")
    course, assignment, _ = _load(db, principal, course_id, assignment_id)
    if assignment.status != "open":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"this assignment is {assignment.status} and is not accepting submissions",
        )
    sub = _own_submission(db, assignment, principal.user_id)
    if sub is not None and (sub.status or "submitted") != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, "already turned in")
    questions = materialize_questions(db, assignment)
    if sub is None:
        sub = _create_draft(db, assignment, principal.user_id)
        if (sub.status or "submitted") != "draft":
            raise HTTPException(status.HTTP_409_CONFLICT, "already turned in")
    sub.status = "submitted"
    sub.turned_in_at = utcnow()
    answers = answers_for(db, sub)
    for q in questions:
        if q.kind == "choice" and q.graded:
            ans = answers.get(q.id) or _answer_row(db, sub, q)
            ans.awarded_percent = score_choice(q, ans.choice_ids)
    db.flush()
    for q in questions:
        if q.kind != "lab":
            continue
        inst = _live_instance(db, principal.user_id, q.lab_template_id)
        if inst is not None and inst.state is InstanceState.running:
            try:
                grading.autograde_if_due(db, inst, trigger="student", force=True)
            except grading.GradingUnavailable as exc:
                raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    recompute(db, assignment, sub)
    queued = post_grade(db, course, assignment, sub) if sub.grade is not None else False
    db.commit()
    background.add_task(dispatch_pending, SessionLocal())
    if queued:
        from ..integrations.passback import dispatch_due_passbacks

        background.add_task(dispatch_due_passbacks, SessionLocal())
    return _submission_out(db, assignment, sub)


# -- teacher grading and file access -------------------------------------------


@router.get(BASE + "/submissions/{submission_id}", response_model=schemas.SubmissionDetailOut)
def submission_detail(
    course_id: str,
    assignment_id: str,
    submission_id: str,
    principal: Principal = Depends(require_capability("courses:grade")),
    db: Session = Depends(get_db),
):
    """One student's submission with every answer, for the teacher grading it."""
    _, assignment = _teacher(db, principal, course_id, assignment_id)
    sub = db.get(Submission, submission_id)
    if sub is None or sub.assignment_id != assignment.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such submission")
    return _submission_out(db, assignment, sub)


@router.post(BASE + "/submissions/{submission_id}/answers/{question_id}/grade", response_model=schemas.SubmissionDetailOut)
def grade_answer(
    course_id: str,
    assignment_id: str,
    submission_id: str,
    question_id: str,
    body: schemas.AnswerGradeIn,
    background: BackgroundTasks,
    principal: Principal = Depends(require_capability("courses:grade")),
    db: Session = Depends(get_db),
):
    """Award points (0 to the question's weight) and optional feedback. When
    every graded question has an award the total is final and is posted."""
    course, assignment = _teacher(db, principal, course_id, assignment_id)
    sub = db.get(Submission, submission_id)
    if sub is None or sub.assignment_id != assignment.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such submission")
    question = resolve_question(db, assignment, question_id)
    if question is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such question")
    if not question.graded:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "this question is ungraded")
    if body.awarded_percent > question.weight_percent:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"this question is worth {question.weight_percent}%",
        )
    ans = _answer_row(db, sub, question)
    ans.awarded_percent = body.awarded_percent
    ans.feedback = body.feedback
    db.flush()
    before = sub.grade
    recompute(db, assignment, sub)
    sub.graded_by = principal.user_id
    queued = False
    if sub.grade is not None:
        queued = post_grade(db, course, assignment, sub)
    elif before is not None:
        sub.grade = None  # a re-grade reopened a question; the total is provisional again
    db.commit()
    background.add_task(dispatch_pending, SessionLocal())
    if queued:
        from ..integrations.passback import dispatch_due_passbacks

        background.add_task(dispatch_due_passbacks, SessionLocal())
    return _submission_out(db, assignment, sub)


@router.get(BASE + "/submissions/{submission_id}/answers/{question_id}/file")
def download_answer_file(
    course_id: str,
    assignment_id: str,
    submission_id: str,
    question_id: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """A file answer, for the course's teacher or the student who uploaded it."""
    course = _course_or_404(db, course_id)
    assignment = _assignment_or_404(db, course_id, assignment_id)
    sub = db.get(Submission, submission_id)
    if sub is None or sub.assignment_id != assignment.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such submission")
    if sub.user_id != principal.user_id:
        if principal.role is Role.student:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "not your submission")
        if principal.role is Role.teacher:
            _require_course_teacher(principal, course)
    ans = db.scalar(
        select(SubmissionAnswer).where(
            SubmissionAnswer.submission_id == sub.id, SubmissionAnswer.question_id == question_id
        )
    )
    if ans is None or not ans.storage_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no file for this answer")
    bucket, _, key = ans.storage_key.partition("/")
    return stream_download(bucket, key, ans.filename or "answer")
