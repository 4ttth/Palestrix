"""The orchestration job queue.

Two backends behind one ``enqueue()`` call (PALESTRIX_QUEUE_BACKEND):

- ``inline`` (development/test default): the job runs immediately in the
  calling process. Launch requests therefore return with provisioning
  already finished, exactly like the Phase 2 demo flow.
- ``redis``: the job is queued on Redis via RQ and consumed by the worker
  fleet (``python -m palestrix.worker``). Launch requests return with the
  instance still ``requested``; clients follow progress over the SSE log
  stream. The HTTP contract is identical either way — only the state a
  client happens to observe differs.

Handlers are plain functions registered by name in jobs.py. Jobs receive
ids, never ORM objects: every handler opens its own session, so a job is
valid in any process.
"""

from __future__ import annotations

import logging
from typing import Callable

from ..config import get_settings

logger = logging.getLogger("palestrix.queue")

_handlers: dict[str, Callable[..., None]] = {}


def job(name: str) -> Callable:
    """Register a job handler under a queue-wide name."""

    def wrap(fn: Callable[..., None]) -> Callable[..., None]:
        _handlers[name] = fn
        return fn

    return wrap


def _ensure_handlers() -> None:
    # Handlers live in jobs.py; imported lazily to avoid a cycle (jobs imports
    # this module for the decorator). The sandbox module (Phase 6) registers
    # its own handler the same way, so an RQ worker that only imports this
    # queue still finds sandbox.detonate. Both imports are unconditional and
    # idempotent (the module cache makes repeats cheap) — a guard on
    # ``_handlers`` would miss orchestration's handlers whenever the sandbox
    # handler was registered first at startup.
    from . import jobs  # noqa: F401
    from ..sandbox import jobs as _sandbox_jobs  # noqa: F401


def run_job(name: str, kwargs: dict) -> None:
    """Execute one job in the current process. This is also the function RQ
    workers import by dotted path, so its signature must stay stable."""
    _ensure_handlers()
    handler = _handlers.get(name)
    if handler is None:
        raise LookupError(f"no handler registered for job '{name}'")
    handler(**kwargs)


def run_job_and_dispatch(name: str, kwargs: dict) -> None:
    """RQ entry point: run the job, then make one webhook delivery attempt
    for anything it emitted (in-app requests do this as a background task;
    in a worker there is no request to piggyback on).

    This runs in RQ's forked work horse, so the first thing it must do is
    drop the connection pool it inherited -- see ``_dispose_inherited_pool``.
    """
    _dispose_inherited_pool()
    if name == "instance.provision":
        announce_line()  # this one left the line, so everyone behind moved up
    run_job(name, kwargs)
    from ..db import SessionLocal
    from ..events import dispatch_pending

    dispatch_pending(SessionLocal())


def waiting_provisions(connection=None) -> list[str]:
    """Instance ids still waiting for a worker, first in line first."""
    settings = get_settings()
    if settings.queue_backend != "redis":
        return []
    import redis as redis_lib
    from rq import Queue

    queue = Queue(LAB_QUEUE, connection=connection or redis_lib.from_url(settings.redis_url))
    ids = []
    for queued in queue.jobs:
        name, kwargs = (list(queued.args) + [None, None])[:2]
        if name == "instance.provision" and isinstance(kwargs, dict):
            ids.append(kwargs.get("instance_id"))
    return [i for i in ids if i]


def announce_line() -> None:
    """Write each waiting student's place in line to their log stream. Never
    fails a launch or a job: it is information, not work."""
    from ..db import SessionLocal
    from ..providers import add_log

    try:
        waiting = waiting_provisions()
        if not waiting:
            return
        with SessionLocal() as db:
            for place, instance_id in enumerate(waiting, start=1):
                add_log(db, instance_id, f"queue: number {place} in line")
            db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.info("could not announce the queue: %s", exc)


def _dispose_inherited_pool() -> None:
    """Drop the parent's pooled connections in a freshly forked child.

    RQ forks a work horse per job, and the child inherits every live socket
    in the engine's pool. Both processes then believe they own the same
    PostgreSQL connection; interleaved traffic corrupts the TLS record
    stream, and the server drops the link mid-transaction::

        LOG:  SSL error: decryption failed or bad record mac
        LOG:  unexpected EOF on client connection with an open transaction

    On the client that surfaces as ``OperationalError: consuming input
    failed: SSL error: unexpected eof while reading``, which rolls the job's
    whole transaction back -- so a provision that really did clone,
    configure and boot a VM records nothing and leaves the row stuck in
    ``provisioning`` with an orphaned guest on the hypervisor.

    ``close=False`` is the important part: it abandons the inherited sockets
    rather than closing them. Closing would send a termination packet down a
    connection the parent still owns, breaking it there too. ``pool_pre_ping``
    does not help -- the connection is alive, it is shared.
    """
    from ..db import engine

    engine.dispose(close=False)


LAB_QUEUE = "palestrix"
# Work that takes minutes waits in its own line. On a shared one, a single
# five-minute detonation held up every lab launch behind it.
SLOW_QUEUES = {"sandbox.detonate": "palestrix-sandbox", "authoring.save": "palestrix-authoring"}
# RQ kills a job after 180 seconds unless told otherwise, which would strand a
# slow clone or a save halfway.
TIMEOUTS = {"instance.provision": 900, "authoring.save": 3600}


def enqueue(name: str, *, job_timeout: int | None = None, **kwargs) -> None:
    """Queue ``name`` with ``kwargs``.

    ``job_timeout`` bounds one execution on the redis backend. It matters:
    RQ's default is 180s (``rq.Queue.DEFAULT_TIMEOUT``), which is shorter than
    a live malware detonation, so a job that does not set it is killed
    mid-flight and leaves its row frozen in whatever state it last committed.
    Callers whose work can outrun three minutes must pass one.
    """
    settings = get_settings()
    if settings.queue_backend == "redis":
        import redis as redis_lib  # deployment dependency, imported lazily
        from rq import Queue

        Queue(
            SLOW_QUEUES.get(name, LAB_QUEUE), connection=redis_lib.from_url(settings.redis_url)
        ).enqueue(
            "palestrix.orchestration.queue.run_job_and_dispatch",
            name,
            kwargs,
            job_timeout=job_timeout or TIMEOUTS.get(name),
        )
        return
    run_job(name, kwargs)
