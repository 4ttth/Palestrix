"""Shared upload and download plumbing for user files (course attachments, answers).

Two rules every route that moves a user's file obeys:

- Uploads are size-checked while they are copied, not by trusting
  ``UploadFile.size`` (a chunked request has none), and an oversize upload never
  reaches object storage.
- Downloads stream from ``Storage.open()``; ``Storage.get()`` would hold the
  whole object in memory per request.
"""

import tempfile
from collections.abc import Iterator
from typing import BinaryIO
from urllib.parse import quote

from fastapi import HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse

from ..storage import get_storage

CHUNK = 1024 * 1024
# Spool small uploads in memory, larger ones to a temp file on disk.
SPOOL_MEMORY = 8 * 1024 * 1024


def content_disposition(filename: str) -> str:
    """RFC 6266 / 5987: an ASCII fallback plus the exact UTF-8 name."""
    fallback = "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "_" for c in filename) or "download"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


def checked_upload(file: UploadFile, max_bytes: int, label: str = "file") -> tuple[BinaryIO, int]:
    """Copy an upload into a spooled temp file, counting bytes as it goes.

    Returns the rewound temp file and its size. Raises 413 as soon as the count
    passes ``max_bytes`` (before anything is stored), and 422 for an empty file.
    The caller owns the returned file and should close it after storing it.
    """
    limit_mb = max_bytes // (1024 * 1024)
    too_big = HTTPException(
        status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"{label} exceeds the {limit_mb} MB limit"
    )
    if file.size is not None and file.size > max_bytes:
        raise too_big
    spool = tempfile.SpooledTemporaryFile(max_size=SPOOL_MEMORY)
    total = 0
    try:
        while chunk := file.file.read(CHUNK):
            total += len(chunk)
            if total > max_bytes:
                raise too_big
            spool.write(chunk)
    except BaseException:
        spool.close()
        raise
    if total == 0:
        spool.close()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{label} is empty")
    spool.seek(0)
    return spool, total


def stream_download(bucket: str, key: str, filename: str, content_type: str | None = None) -> StreamingResponse:
    """Stream an object to the client as an attachment download. 404 if it is gone."""
    storage = get_storage()
    try:
        meta = storage.stat(bucket, key)
        handle = storage.open(bucket, key)
    except FileNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "file not found") from None

    def body() -> Iterator[bytes]:
        try:
            while chunk := handle.read(CHUNK):
                yield chunk
        finally:
            handle.close()

    return StreamingResponse(
        body(),
        media_type=content_type or "application/octet-stream",
        headers={
            "Content-Disposition": content_disposition(filename),
            "Content-Length": str(meta.size),
            "X-Content-Type-Options": "nosniff",
        },
    )
