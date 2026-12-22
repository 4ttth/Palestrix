import posixpath

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import schemas
from ..db import SessionLocal, get_db
from ..events import dispatch_pending, emit
from ..models import (
    ACTIVE_STATES,
    Assignment,
    Course,
    Enrollment,
    Instance,
    LabTemplate,
    Role,
    Submission,
    User,
)
from ..rbac import Principal
from ..config import get_settings
from ..storage import get_storage
from ._files import checked_upload
from .deps import get_principal, require_capability

router = APIRouter(prefix="/courses", tags=["courses"])


def _course_or_404(db: Session, course_id: str) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such course")
    return course


def _require_course_teacher(principal: Principal, course: Course) -> None:
    if principal.role is Role.superadmin:
        return
    if course.teacher_id != principal.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not your course")


def _course_out(db: Session, course: Course) -> schemas.CourseOut:
    out = schemas.CourseOut.model_validate(course)
    out.students = db.scalar(
        select(func.count(Enrollment.id)).where(Enrollment.course_id == course.id)
    )
    out.assignments = db.scalar(
        select(func.count(Assignment.id)).where(Assignment.course_id == course.id)
    )
    return out


def _assignment_out(db: Session, assignment: Assignment) -> schemas.AssignmentOut:
    out = schemas.AssignmentOut.model_validate(assignment)
    out.submissions = db.scalar(
        select(func.count(Submission.id)).where(
            Submission.assignment_id == assignment.id
        )
    )
    out.graded = db.scalar(
        select(func.count(Submission.id)).where(
            Submission.assignment_id == assignment.id, Submission.grade.is_not(None)
        )
    )
    return out


@router.post("", response_model=schemas.CourseOut, status_code=201)
def create_course(
    body: schemas.CourseIn,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    course = Course(**body.model_dump(), teacher_id=principal.user_id)
    db.add(course)
    db.commit()
    return _course_out(db, course)


@router.get("", response_model=list[schemas.CourseOut])
def list_courses(
    principal: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    if principal.role in (Role.admin, Role.superadmin):
        rows = db.scalars(select(Course)).all()
    elif principal.role is Role.teacher:
        rows = db.scalars(
            select(Course).where(Course.teacher_id == principal.user_id)
        ).all()
    else:
        rows = db.scalars(
            select(Course)
            .join(Enrollment, Enrollment.course_id == Course.id)
            .where(Enrollment.user_id == principal.user_id)
        ).all()
    return [_course_out(db, c) for c in rows]


@router.get("/deadlines", response_model=list[schemas.DeadlineOut])
def deadlines(
    all: bool = False,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """What the student has due across their enrolments, soonest first (no due
    date last). By default: anything overdue and not yet turned in, anything due
    in the next 30 days, and undated work not yet turned in; ``all=true`` lists
    every non-archived assignment. Students only: a teacher's view of due work
    is the gradebook."""
    from datetime import datetime, timedelta, timezone

    if principal.role is not Role.student:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "deadlines are a student view")
    rows = db.execute(
        select(Assignment, Course)
        .join(Course, Course.id == Assignment.course_id)
        .join(Enrollment, Enrollment.course_id == Course.id)
        .where(Enrollment.user_id == principal.user_id, Assignment.status != "archived")
    ).all()
    subs = {
        s.assignment_id: s
        for s in db.scalars(
            select(Submission).where(
                Submission.user_id == principal.user_id,
                Submission.assignment_id.in_([a.id for a, _ in rows] or [""]),
            )
        )
    }
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=30)

    def aware(dt: datetime | None) -> datetime | None:
        if dt is None:
            return None
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # SQLite drops the zone

    out = []
    for assignment, course in rows:
        sub = subs.get(assignment.id)
        if sub is None:
            state = "not_started"
        elif (sub.status or "submitted") == "draft":
            state = "draft"
        elif sub.grade is not None:
            state = "graded"
        else:
            state = "submitted"
        due = aware(assignment.due_at)
        pending = state in ("not_started", "draft")
        if not all and not (
            (due is None and pending)
            or (due is not None and due < now and pending)
            or (due is not None and now <= due <= horizon)
        ):
            continue
        out.append(
            schemas.DeadlineOut(
                assignment_id=assignment.id,
                course_id=course.id,
                course_code=course.code,
                course_title=course.title,
                title=assignment.title,
                kind=assignment.kind,
                due_at=due,
                status=assignment.status,
                state=state,
                grade=sub.grade if sub is not None and state == "graded" else None,
            )
        )
    far = datetime.max.replace(tzinfo=timezone.utc)
    out.sort(key=lambda d: (d.due_at is None, d.due_at or far, d.title))
    return out


@router.get("/{course_id}/roster", response_model=list[schemas.RosterRowOut])
def roster(
    course_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """The teacher's enrollment list for one course."""
    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    rows = db.execute(
        select(Enrollment, User)
        .join(User, User.id == Enrollment.user_id)
        .where(Enrollment.course_id == course_id)
        .order_by(Enrollment.created_at)
    ).all()
    return [
        schemas.RosterRowOut(
            user_id=user.id,
            handle=user.handle,
            name=user.name,
            email=user.email,
            enrolled_at=enrollment.created_at,
        )
        for enrollment, user in rows
    ]


@router.post("/{course_id}/launch", response_model=list[schemas.ClassLaunchRowOut])
def launch_for_class(
    course_id: str,
    body: schemas.ClassLaunchIn,
    background: BackgroundTasks,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Start a lab for every enrolled student, ahead of an exam or a session,
    so the rush is over before they arrive. Each lab belongs to its student and
    counts against their tenant like any other. A student who already has this
    lab open keeps it; one refusal does not stop the rest."""
    from .instances import find_template, launch_instance

    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    template = find_template(db, body.template_id)
    students = db.scalars(
        select(User).join(Enrollment, Enrollment.user_id == User.id)
        .where(Enrollment.course_id == course.id).order_by(User.handle)
    ).all()
    has_it = set(
        db.scalars(
            select(Instance.owner_id).where(
                Instance.template_id == template.id, Instance.state.in_(ACTIVE_STATES)
            )
        )
    )
    out = []
    for student in students:
        row = {"user_id": student.id, "handle": student.handle}
        if student.id in has_it:
            out.append({**row, "outcome": "already_running"})
            continue
        try:
            instance = launch_instance(
                db, template=template, owner_id=student.id, tenant_id=student.tenant_id, ttl_minutes=body.ttl_minutes
            )
        except HTTPException as exc:
            db.rollback()
            detail = exc.detail
            if isinstance(detail, dict):
                detail = f"{detail.get('quota')} quota reached ({detail.get('used')} of {detail.get('limit')} in use)"
            out.append({**row, "outcome": "refused", "reason": str(detail)})
            continue
        out.append({**row, "outcome": "launched", "instance_id": instance.id})
    background.add_task(dispatch_pending, SessionLocal())
    return out


@router.post("/{course_id}/enrollments", status_code=201)
def enroll_student(
    course_id: str,
    body: schemas.EnrollIn,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Teacher-driven enrollment by handle (students can also self-enroll
    through POST /{course_id}/enroll)."""
    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    student = db.scalar(select(User).where(User.handle == body.handle))
    if student is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such user")
    if student.role is not Role.student:
        raise HTTPException(
            422, "only students can be enrolled"
        )
    exists = db.scalar(
        select(Enrollment).where(
            Enrollment.course_id == course_id, Enrollment.user_id == student.id
        )
    )
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "already enrolled")
    db.add(Enrollment(course_id=course_id, user_id=student.id))
    db.commit()
    return {"enrolled": True, "user_id": student.id}


@router.delete("/{course_id}/enrollments/{user_id}", status_code=204)
def unenroll_student(
    course_id: str,
    user_id: str,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    enrollment = db.scalar(
        select(Enrollment).where(
            Enrollment.course_id == course_id, Enrollment.user_id == user_id
        )
    )
    if enrollment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not enrolled")
    db.delete(enrollment)
    db.commit()


@router.post("/{course_id}/enroll", status_code=201)
def enroll(
    course_id: str,
    principal: Principal = Depends(require_capability("courses:enroll")),
    db: Session = Depends(get_db),
):
    _course_or_404(db, course_id)
    exists = db.scalar(
        select(Enrollment).where(
            Enrollment.course_id == course_id, Enrollment.user_id == principal.user_id
        )
    )
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "already enrolled")
    db.add(Enrollment(course_id=course_id, user_id=principal.user_id))
    db.commit()
    return {"enrolled": True}


@router.post(
    "/{course_id}/assignments", response_model=schemas.AssignmentOut, status_code=201
)
def create_assignment(
    course_id: str,
    body: schemas.AssignmentIn,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    assignment = Assignment(course_id=course_id, **body.model_dump())
    db.add(assignment)
    db.commit()
    return _assignment_out(db, assignment)


@router.get("/{course_id}/assignments", response_model=list[schemas.AssignmentOut])
def list_assignments(
    course_id: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    course = _course_or_404(db, course_id)
    if principal.role is Role.student:
        enrolled = db.scalar(
            select(Enrollment).where(
                Enrollment.course_id == course_id,
                Enrollment.user_id == principal.user_id,
            )
        )
        if not enrolled:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "not enrolled")
    elif principal.role is Role.teacher:
        _require_course_teacher(principal, course)
    query = select(Assignment).where(Assignment.course_id == course_id)
    if principal.role is Role.student:
        # Archived means "off the student's course page". Closed stays
        # visible: they still need to see the grade they were given.
        query = query.where(Assignment.status != "archived")
    rows = db.scalars(query).all()
    return [_assignment_out(db, a) for a in rows]


def _assignment_or_404(db: Session, course_id: str, assignment_id: str) -> Assignment:
    assignment = db.get(Assignment, assignment_id)
    if assignment is None or assignment.course_id != course_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such assignment")
    return assignment


@router.patch(
    "/{course_id}/assignments/{assignment_id}", response_model=schemas.AssignmentOut
)
def update_assignment(
    course_id: str,
    assignment_id: str,
    body: schemas.AssignmentUpdateIn,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Edit an assignment, or move it through its lifecycle.

    Until now an assignment was write-once: a typo in the title, a wrong due
    date, or a lab template pointed at the wrong environment could only be
    fixed by creating a second assignment and leaving the first in place.

    Only keys actually present in the request body are applied, so
    ``{"due_at": null}`` clears the due date while omitting the key leaves
    it alone."""
    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    assignment = _assignment_or_404(db, course_id, assignment_id)

    changes = body.model_dump(exclude_unset=True)
    if changes.get("lab_template_id"):
        if db.get(LabTemplate, changes["lab_template_id"]) is None:
            raise HTTPException(
                422, "no such lab template"
            )
    if "title" in changes and not (changes["title"] or "").strip():
        raise HTTPException(422, "title is required")
    for field, value in changes.items():
        setattr(assignment, field, value.strip() if field == "title" else value)
    db.commit()
    return _assignment_out(db, assignment)


@router.delete("/{course_id}/assignments/{assignment_id}", status_code=204)
def delete_assignment(
    course_id: str,
    assignment_id: str,
    force: bool = False,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Delete an assignment and, with ``force``, the work submitted to it.

    Deleting an assignment that students have already submitted to destroys
    their grades, so that needs saying out loud rather than happening on a
    stray click: without ``force`` this refuses and names the count, and the
    message points at closing instead, which is what a teacher wanting to
    stop new submissions actually means."""
    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    assignment = _assignment_or_404(db, course_id, assignment_id)

    submitted = db.scalar(
        select(func.count(Submission.id)).where(
            Submission.assignment_id == assignment_id
        )
    )
    if submitted and not force:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{submitted} submission(s) would be destroyed; close or archive "
            "the assignment to stop new ones, or repeat with force=true",
        )
    db.execute(delete(Submission).where(Submission.assignment_id == assignment_id))
    db.delete(assignment)
    db.commit()
    return None


@router.post(
    "/{course_id}/assignments/{assignment_id}/attachment",
    response_model=schemas.AssignmentOut,
)
def upload_assignment_file(
    course_id: str,
    assignment_id: str,
    file: UploadFile,
    principal: Principal = Depends(require_capability("courses:write")),
    db: Session = Depends(get_db),
):
    """Single-file upload, kept for older clients: it appends one attachment
    to the assignment page (POST …/attachments takes many). Live-environment
    publishing is /labs/templates."""
    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    assignment = db.get(Assignment, assignment_id)
    if assignment is None or assignment.course_id != course_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such assignment")
    from ..courses_grading import next_attachment_position
    from ..models import AssignmentAttachment, uid

    settings = get_settings()
    data, size = checked_upload(file, settings.course_file_max_mb * 1024 * 1024, "attachment")
    filename = posixpath.basename(file.filename or "attachment") or "attachment"
    att_id = uid()
    key = f"{course_id}/{assignment_id}/{att_id}/{filename}"
    try:
        stored = get_storage().put("course-files", key, data, size)
    finally:
        data.close()
    db.add(
        AssignmentAttachment(
            id=att_id,
            assignment_id=assignment.id,
            storage_key=stored,
            filename=filename[:256],
            size=size,
            content_type=(file.content_type or "application/octet-stream")[:128],
            position=next_attachment_position(db, assignment),
        )
    )
    db.commit()
    return _assignment_out(db, assignment)


@router.get(
    "/{course_id}/assignments/{assignment_id}/submissions",
    response_model=list[schemas.GradebookRowOut],
)
def gradebook(
    course_id: str,
    assignment_id: str,
    principal: Principal = Depends(require_capability("courses:grade")),
    db: Session = Depends(get_db),
):
    """The teacher's per-assignment gradebook: every submission with its
    grade and, for auto-graded labs, the checker's objective-by-objective
    breakdown behind that grade."""
    from ..courses_grading import grade_state
    from ..models import GradeCheck

    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    assignment = db.get(Assignment, assignment_id)
    if assignment is None or assignment.course_id != course_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such assignment")
    rows = db.execute(
        select(Submission, User)
        .join(User, User.id == Submission.user_id)
        .where(Submission.assignment_id == assignment_id)
        .order_by(Submission.submitted_at)
    ).all()
    out = []
    for submission, student in rows:
        auto = db.scalar(
            select(GradeCheck)
            .where(GradeCheck.submission_id == submission.id)
            .order_by(GradeCheck.created_at.desc(), GradeCheck.id.desc())
        )
        out.append(
            schemas.GradebookRowOut(
                submission_id=submission.id,
                user_id=student.id,
                handle=student.handle,
                name=student.name,
                grade=submission.grade,
                status=submission.status or "submitted",
                provisional=grade_state(db, assignment, submission)[1],
                submitted_at=submission.submitted_at,
                auto=schemas.GradeCheckOut.model_validate(auto) if auto else None,
            )
        )
    return out


@router.post(
    "/{course_id}/assignments/{assignment_id}/submissions",
    response_model=schemas.SubmissionOut,
    status_code=201,
)
def submit(
    course_id: str,
    assignment_id: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    text: str | None = None,
):
    if principal.role is not Role.student:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "students submit assignments")
    enrolled = db.scalar(
        select(Enrollment).where(
            Enrollment.course_id == course_id, Enrollment.user_id == principal.user_id
        )
    )
    if not enrolled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not enrolled")
    assignment = _assignment_or_404(db, course_id, assignment_id)
    if assignment.status != "open":
        # Closing is the teacher's deadline switch, so say which one it is
        # rather than a bare 409 the student cannot act on.
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"this assignment is {assignment.status} and is not accepting "
            "submissions",
        )
    existing = db.scalar(
        select(Submission).where(
            Submission.assignment_id == assignment_id,
            Submission.user_id == principal.user_id,
        )
    )
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "already submitted")
    from ..courses_grading import real_questions
    from ..models import SubmissionAnswer, utcnow

    # The one-shot submit of older clients: create and turn in at once, with
    # the text as the answer to the first text question when the page has one.
    submission = Submission(
        assignment_id=assignment_id,
        user_id=principal.user_id,
        text=text,
        status="submitted",
        turned_in_at=utcnow(),
    )
    db.add(submission)
    db.flush()
    first_text = next((q for q in real_questions(db, assignment) if q.kind == "text"), None)
    if text is not None and first_text is not None:
        db.add(SubmissionAnswer(submission_id=submission.id, question_id=first_text.id, text=text))
    db.commit()
    return submission


@router.post(
    "/{course_id}/assignments/{assignment_id}/submissions/{submission_id}/grade",
    response_model=schemas.SubmissionOut,
)
def grade(
    course_id: str,
    assignment_id: str,
    submission_id: str,
    body: schemas.GradeIn,
    background: BackgroundTasks,
    principal: Principal = Depends(require_capability("courses:grade")),
    db: Session = Depends(get_db),
):
    course = _course_or_404(db, course_id)
    _require_course_teacher(principal, course)
    submission = db.get(Submission, submission_id)
    if submission is None or submission.assignment_id != assignment_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such submission")
    submission.grade = body.grade
    submission.graded_by = principal.user_id
    student = db.get(User, submission.user_id)
    emit(
        db,
        "grade.posted",
        {
            "submission_id": submission.id,
            "assignment_id": assignment_id,
            "course_id": course_id,
            "student": student.handle if student else submission.user_id,
            "grade": body.grade,
        },
    )
    # Phase 8: grade.posted triggers external passback — the score queues for
    # every linked platform that can receive it (mapped student, bound line
    # item) and is delivered right after this request commits.
    from ..integrations.passback import dispatch_due_passbacks, queue_grade_passbacks

    assignment = db.get(Assignment, assignment_id)
    queued = queue_grade_passbacks(db, course, assignment, submission)
    db.commit()
    background.add_task(dispatch_pending, SessionLocal())
    if queued:
        background.add_task(dispatch_due_passbacks, SessionLocal())
    return submission
