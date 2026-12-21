"""Assignment pages: questions, attachments, answers, and the grade they add up to.

Roadmap M2 (docs/roadmap-authoring-and-courses.md §3.2). Two legacy shims keep
every assignment made before pages existed working without a data migration:

- An assignment with ``storage_key`` and no attachment rows presents that file
  as one attachment with the id ``legacy``.
- An assignment with no question rows presents one *virtual* question (id
  ``virtual``) derived from its ``kind``. The first write that needs a real row
  (an answer, a lab grade, a teacher's question edit) materialises it.

``Submission.grade`` stays the authoritative 0-100 total that the gradebook and
Canvas passback read; ``recompute`` derives it from graded answers.
"""

from __future__ import annotations

import mimetypes
import posixpath
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .events import emit
from .models import (
    Assignment,
    AssignmentAttachment,
    AssignmentQuestion,
    Course,
    GradeCheck,
    GradingScheme,
    Submission,
    SubmissionAnswer,
    User,
)
from .storage import get_storage

VIRTUAL_QUESTION_ID = "virtual"
LEGACY_ATTACHMENT_ID = "legacy"

_KIND_TO_QUESTION = {"lab": "lab", "file": "file", "writeup": "file", "quiz": "text"}


# -- questions -----------------------------------------------------------------


def real_questions(db: Session, assignment: Assignment) -> list[AssignmentQuestion]:
    return list(
        db.scalars(
            select(AssignmentQuestion)
            .where(AssignmentQuestion.assignment_id == assignment.id)
            .order_by(AssignmentQuestion.position, AssignmentQuestion.id)
        )
    )


def virtual_question(assignment: Assignment) -> AssignmentQuestion:
    """The one question a legacy assignment implies. Transient: never added
    to the session."""
    kind = _KIND_TO_QUESTION.get(assignment.kind, "file")
    return AssignmentQuestion(
        id=VIRTUAL_QUESTION_ID,
        assignment_id=assignment.id,
        position=0,
        kind=kind,
        prompt_md="",
        weight_percent=100,
        graded=True,
        lab_template_id=assignment.lab_template_id if kind == "lab" else None,
        choices=[],
        answer_key={},
    )


def effective_questions(db: Session, assignment: Assignment) -> list[AssignmentQuestion]:
    return real_questions(db, assignment) or [virtual_question(assignment)]


def materialize_questions(db: Session, assignment: Assignment) -> list[AssignmentQuestion]:
    """Real question rows, creating the virtual one if there are none yet."""
    rows = real_questions(db, assignment)
    if rows:
        return rows
    v = virtual_question(assignment)
    row = AssignmentQuestion(
        assignment_id=assignment.id,
        position=0,
        kind=v.kind,
        prompt_md="",
        weight_percent=100,
        graded=True,
        lab_template_id=v.lab_template_id,
        choices=[],
        answer_key={},
    )
    db.add(row)
    db.flush()
    return [row]


def resolve_question(db: Session, assignment: Assignment, question_id: str) -> AssignmentQuestion | None:
    """A real question by id; ``virtual`` materialises the legacy question."""
    if question_id == VIRTUAL_QUESTION_ID:
        rows = materialize_questions(db, assignment)
        return rows[0] if len(rows) == 1 else None
    q = db.get(AssignmentQuestion, question_id)
    if q is None or q.assignment_id != assignment.id:
        return None
    return q


# -- attachments ---------------------------------------------------------------


@dataclass
class EffectiveAttachment:
    id: str
    filename: str
    size: int
    content_type: str
    storage_key: str  # bucket/key


def effective_attachments(db: Session, assignment: Assignment) -> list[EffectiveAttachment]:
    rows = db.scalars(
        select(AssignmentAttachment)
        .where(AssignmentAttachment.assignment_id == assignment.id)
        .order_by(AssignmentAttachment.position, AssignmentAttachment.created_at)
    ).all()
    out = [
        EffectiveAttachment(r.id, r.filename, r.size, r.content_type, r.storage_key) for r in rows
    ]
    if assignment.storage_key and not any(a.storage_key == assignment.storage_key for a in out):
        bucket, _, key = assignment.storage_key.partition("/")
        filename = posixpath.basename(key) or "attachment"
        try:
            size = get_storage().stat(bucket, key).size
        except (FileNotFoundError, AssertionError):
            size = 0
        out.insert(
            0,
            EffectiveAttachment(
                LEGACY_ATTACHMENT_ID,
                filename,
                size,
                mimetypes.guess_type(filename)[0] or "application/octet-stream",
                assignment.storage_key,
            ),
        )
    return out


def next_attachment_position(db: Session, assignment: Assignment) -> int:
    top = db.scalar(
        select(func.max(AssignmentAttachment.position)).where(
            AssignmentAttachment.assignment_id == assignment.id
        )
    )
    return (top or 0) + 1


# -- scoring -------------------------------------------------------------------


def score_choice(question: AssignmentQuestion, choice_ids: list[str] | None) -> int:
    """All-or-nothing: the selected set must equal the key."""
    correct = set((question.answer_key or {}).get("correct") or [])
    if not correct:
        return 0
    return question.weight_percent if set(choice_ids or []) == correct else 0


def lab_award(check: GradeCheck, scheme: GradingScheme, question: AssignmentQuestion) -> int:
    """The checker's total is out of the scheme's target (D3); the lab question
    is worth its own weight. Equal when weight == target (the authored case)."""
    target = scheme.target_percent or 100
    return min(question.weight_percent, check.total_percent * question.weight_percent // target)


def answers_for(db: Session, submission: Submission) -> dict[str, SubmissionAnswer]:
    rows = db.scalars(
        select(SubmissionAnswer).where(SubmissionAnswer.submission_id == submission.id)
    ).all()
    return {a.question_id: a for a in rows}


def grade_state(
    db: Session, assignment: Assignment, submission: Submission
) -> tuple[int | None, int | None]:
    """(grade, provisional) as answers currently stand. ``grade`` is the sum of
    graded questions' awards when every one has an award, else None, with the
    partial sum as ``provisional``. A submission with no answers at all is a
    legacy row: its stored grade stands."""
    answers = answers_for(db, submission)
    if not answers:
        return submission.grade, None
    graded = [q for q in real_questions(db, assignment) if q.graded]
    awards = [answers[q.id].awarded_percent if q.id in answers else None for q in graded]
    total = sum(a for a in awards if a is not None)
    if graded and all(a is not None for a in awards):
        return total, None
    return None, total


def recompute(db: Session, assignment: Assignment, submission: Submission) -> int | None:
    grade, _ = grade_state(db, assignment, submission)
    if answers_for(db, submission):
        submission.grade = grade
    return submission.grade


def post_grade(
    db: Session,
    course: Course,
    assignment: Assignment,
    submission: Submission,
    source: str | None = None,
) -> bool:
    """Announce a final grade: the ``grade.posted`` event and the external
    passbacks it queues. Returns True when a passback was queued, so a request
    handler knows to dispatch it after commit."""
    from .integrations.passback import queue_grade_passbacks

    student = db.get(User, submission.user_id)
    payload = {
        "submission_id": submission.id,
        "assignment_id": assignment.id,
        "course_id": course.id,
        "student": student.handle if student else submission.user_id,
        "grade": submission.grade,
    }
    if source:
        payload["source"] = source
    emit(db, "grade.posted", payload)
    return bool(queue_grade_passbacks(db, course, assignment, submission))
