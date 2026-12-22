"""M1: storage streaming and the course-file upload cap (docs/roadmap-authoring-and-courses.md)."""

import io

import pytest
from fastapi import HTTPException, UploadFile

from palestrix.api._files import checked_upload, content_disposition, stream_download
from palestrix.config import get_settings
from palestrix.storage import BUCKETS, get_storage


def test_course_files_bucket_exists():
    assert "course-files" in BUCKETS


def test_local_storage_open_stat_delete_round_trip():
    storage = get_storage()
    payload = b"lecture notes " * 1000
    storage.put("course-files", "m1/roundtrip/notes.txt", io.BytesIO(payload), len(payload))

    meta = storage.stat("course-files", "m1/roundtrip/notes.txt")
    assert meta.size == len(payload)
    assert meta.last_modified is not None

    with storage.open("course-files", "m1/roundtrip/notes.txt") as fh:
        assert fh.read() == payload

    storage.delete("course-files", "m1/roundtrip/notes.txt")
    assert not storage.exists("course-files", "m1/roundtrip/notes.txt")
    storage.delete("course-files", "m1/roundtrip/notes.txt")  # missing is not an error
    with pytest.raises(FileNotFoundError):
        storage.stat("course-files", "m1/roundtrip/notes.txt")
    with pytest.raises(FileNotFoundError):
        storage.open("course-files", "m1/roundtrip/notes.txt")


def test_checked_upload_counts_bytes_when_size_is_unknown():
    """A chunked request has no Content-Length, so UploadFile.size is None; the cap
    must still hold by counting while copying."""
    upload = UploadFile(io.BytesIO(b"x" * 2048), filename="big.bin", size=None)
    with pytest.raises(HTTPException) as err:
        checked_upload(upload, max_bytes=1024)
    assert err.value.status_code == 413

    ok = UploadFile(io.BytesIO(b"y" * 512), filename="ok.bin", size=None)
    data, size = checked_upload(ok, max_bytes=1024)
    assert size == 512 and data.read() == b"y" * 512
    data.close()

    empty = UploadFile(io.BytesIO(b""), filename="empty.bin", size=None)
    with pytest.raises(HTTPException) as err:
        checked_upload(empty, max_bytes=1024)
    assert err.value.status_code == 422


def test_content_disposition_keeps_unicode_names():
    header = content_disposition('Pagsusulit "1" — ñ.pdf')
    assert 'filename="Pagsusulit _1_ _ _.pdf"' in header
    assert "filename*=UTF-8''Pagsusulit%20%221%22%20%E2%80%94%20%C3%B1.pdf" in header


def test_stream_download_streams_bytes_and_404s_when_missing():
    storage = get_storage()
    payload = bytes(range(256)) * 64
    storage.put("course-files", "m1/stream/data.bin", io.BytesIO(payload), len(payload))

    resp = stream_download("course-files", "m1/stream/data.bin", "data.bin", "application/octet-stream")
    assert resp.headers["content-length"] == str(len(payload))
    assert resp.headers["content-disposition"].startswith("attachment;")

    with pytest.raises(HTTPException) as err:
        stream_download("course-files", "m1/stream/missing.bin", "missing.bin")
    assert err.value.status_code == 404


def _course_and_assignment(client, teacher):
    course = client.post(
        "/api/v1/courses",
        json={"code": "FIL 101", "title": "Course Files", "section": "A"},
        headers=teacher,
    ).json()
    assignment = client.post(
        f"/api/v1/courses/{course['id']}/assignments",
        json={"title": "Reading", "kind": "file"},
        headers=teacher,
    ).json()
    return course, assignment


def test_teacher_upload_lands_in_course_files(client, teacher):
    course, assignment = _course_and_assignment(client, teacher)
    resp = client.post(
        f"/api/v1/courses/{course['id']}/assignments/{assignment['id']}/attachment",
        files={"file": ("syllabus.pdf", b"%PDF-1.7 tiny", "application/pdf")},
        headers=teacher,
    )
    assert resp.status_code == 200, resp.text
    # The single-file route appends an attachment row stored in course-files.
    page = client.get(f"/api/v1/courses/{course['id']}/assignments/{assignment['id']}", headers=teacher).json()
    [att] = page["attachments"]
    assert att["filename"] == "syllabus.pdf" and att["size"] == len(b"%PDF-1.7 tiny")
    from palestrix.db import SessionLocal
    from palestrix.models import AssignmentAttachment

    db = SessionLocal()
    row = db.get(AssignmentAttachment, att["id"])
    assert row.storage_key.startswith(f"course-files/{course['id']}/{assignment['id']}/")
    db.close()


def test_oversize_upload_is_413_and_stores_nothing(client, teacher, monkeypatch):
    monkeypatch.setattr(get_settings(), "course_file_max_mb", 1)
    course, assignment = _course_and_assignment(client, teacher)
    resp = client.post(
        f"/api/v1/courses/{course['id']}/assignments/{assignment['id']}/attachment",
        files={"file": ("huge.iso", b"\0" * (1024 * 1024 + 1), "application/octet-stream")},
        headers=teacher,
    )
    assert resp.status_code == 413
    assert not get_storage().exists("course-files", f"{course['id']}/{assignment['id']}/huge.iso")
