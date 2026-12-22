"""Object storage wiring.

One interface, two backends:
- LocalStorage: filesystem under PALESTRIX_STORAGE_LOCAL_ROOT (development).
- MinioStorage: MinIO or any S3-compatible endpoint (production; see
  docs/usecase-a-baremetal.md and usecase-b-cloud-aws.md).

Buckets are fixed: isos, lab-archives, writeups, sandbox-samples,
sandbox-reports, backups, course-files. The sandbox module is scoped to its own two
buckets only (docs/sandbox-security.md §What the sandbox module never gets).

Reads that reach a browser go through open(), a stream: get() returns the whole
object as bytes and is only for small, server-side reads (archives a worker
unpacks, sealed reports). A 200 MB course file read with get() would hold 200 MB
per request per worker.
"""

import io
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import BinaryIO, Protocol

from .config import get_settings

BUCKETS = (
    "isos",
    "lab-archives",
    "writeups",
    "sandbox-samples",
    "sandbox-reports",
    "backups",
    "course-files",
)


@dataclass
class StoredObject:
    key: str
    size: int
    last_modified: datetime | None = None


class Storage(Protocol):
    def put(self, bucket: str, key: str, data: BinaryIO, size: int) -> str: ...
    def get(self, bucket: str, key: str) -> bytes: ...
    def exists(self, bucket: str, key: str) -> bool: ...
    def list(self, bucket: str) -> list[StoredObject]: ...
    def open(self, bucket: str, key: str) -> BinaryIO:
        """A readable stream of the object; the caller closes it.
        Raises FileNotFoundError when the object does not exist."""
        ...
    def stat(self, bucket: str, key: str) -> StoredObject:
        """Size and modification time. Raises FileNotFoundError when missing."""
        ...
    def delete(self, bucket: str, key: str) -> None:
        """Remove the object; a missing object is not an error."""
        ...


class LocalStorage:
    def __init__(self, root: str) -> None:
        self.root = Path(root)
        for bucket in BUCKETS:
            (self.root / bucket).mkdir(parents=True, exist_ok=True)

    def _path(self, bucket: str, key: str) -> Path:
        assert bucket in BUCKETS, f"unknown bucket {bucket}"
        path = (self.root / bucket / key).resolve()
        assert path.is_relative_to(self.root.resolve()), "path escape blocked"
        return path

    def put(self, bucket: str, key: str, data: BinaryIO, size: int) -> str:
        import shutil

        path = self._path(bucket, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Chunked copy: uploads (multi-GB ISOs especially) must never be
        # buffered whole in memory.
        with open(path, "wb") as fh:
            shutil.copyfileobj(data, fh, length=4 * 1024 * 1024)
        return f"{bucket}/{key}"

    def get(self, bucket: str, key: str) -> bytes:
        return self._path(bucket, key).read_bytes()

    def exists(self, bucket: str, key: str) -> bool:
        return self._path(bucket, key).exists()

    def open(self, bucket: str, key: str) -> BinaryIO:
        return open(self._path(bucket, key), "rb")

    def stat(self, bucket: str, key: str) -> StoredObject:
        st = self._path(bucket, key).stat()  # FileNotFoundError if missing
        return StoredObject(
            key=key,
            size=st.st_size,
            last_modified=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc),
        )

    def delete(self, bucket: str, key: str) -> None:
        self._path(bucket, key).unlink(missing_ok=True)

    def list(self, bucket: str) -> list[StoredObject]:
        root = self._path(bucket, "")
        out = []
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            stat = path.stat()
            out.append(
                StoredObject(
                    key=path.relative_to(root).as_posix(),
                    size=stat.st_size,
                    last_modified=datetime.fromtimestamp(
                        stat.st_mtime, tz=timezone.utc
                    ),
                )
            )
        return out


class MinioStorage:
    def __init__(self) -> None:
        from minio import Minio  # imported lazily: dev installs may omit it

        settings = get_settings()
        self.client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )
        for bucket in BUCKETS:
            if not self.client.bucket_exists(bucket):
                self.client.make_bucket(bucket)

    def put(self, bucket: str, key: str, data: BinaryIO, size: int) -> str:
        self.client.put_object(bucket, key, data, size)
        return f"{bucket}/{key}"

    def get(self, bucket: str, key: str) -> bytes:
        resp = self.client.get_object(bucket, key)
        try:
            return resp.read()
        finally:
            resp.close()
            resp.release_conn()

    def exists(self, bucket: str, key: str) -> bool:
        from minio.error import S3Error

        try:
            self.client.stat_object(bucket, key)
            return True
        except S3Error:
            return False

    def open(self, bucket: str, key: str) -> BinaryIO:
        from minio.error import S3Error

        try:
            resp = self.client.get_object(bucket, key)
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchObject"):
                raise FileNotFoundError(f"{bucket}/{key}") from exc
            raise
        return _MinioStream(resp)

    def stat(self, bucket: str, key: str) -> StoredObject:
        from minio.error import S3Error

        try:
            st = self.client.stat_object(bucket, key)
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchObject"):
                raise FileNotFoundError(f"{bucket}/{key}") from exc
            raise
        return StoredObject(key=key, size=st.size or 0, last_modified=st.last_modified)

    def delete(self, bucket: str, key: str) -> None:
        self.client.remove_object(bucket, key)  # S3 delete is idempotent

    def list(self, bucket: str) -> list[StoredObject]:
        return [
            StoredObject(
                key=obj.object_name,
                size=obj.size or 0,
                last_modified=obj.last_modified,
            )
            for obj in self.client.list_objects(bucket, recursive=True)
        ]


class _MinioStream(io.RawIOBase):
    """A MinIO GET response as a file object. Closing it returns the HTTP
    connection to the pool, which a bare urllib3 response does not do."""

    def __init__(self, resp) -> None:
        self._resp = resp

    def readable(self) -> bool:
        return True

    def readinto(self, buf) -> int:
        data = self._resp.read(len(buf))
        n = len(data)
        buf[:n] = data
        return n

    def close(self) -> None:
        if not self.closed:
            try:
                self._resp.close()
                self._resp.release_conn()
            finally:
                super().close()


@lru_cache
def get_storage() -> Storage:
    settings = get_settings()
    if settings.storage_backend == "minio":
        return MinioStorage()
    return LocalStorage(settings.storage_local_root)
