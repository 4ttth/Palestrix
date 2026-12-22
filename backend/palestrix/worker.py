"""Orchestration worker for Redis deployments.

Run:  python -m palestrix.worker

Supervises one process per queue worker (PALESTRIX_LAB_WORKERS for labs, one
for sandbox detonations, one for lab saves) and owns the TTL reaper loop. The
inline queue backend (development default) needs no worker — jobs run
inside the API process — so this entry point refuses to start unless
PALESTRIX_QUEUE_BACKEND=redis, to catch a half-configured deployment early.
"""

from __future__ import annotations

import logging
import signal
import subprocess
import sys
import threading

from .config import get_settings
from .db import Base, engine
from . import models  # noqa: F401  (register all tables on Base.metadata)
from .integrations import activate_configured_platforms
from .orchestration import activate_configured_adapters
from .orchestration.reaper import start_reaper
from .sandbox import activate_configured_detonator
from .tenancy import activate_configured_cloud

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
logger = logging.getLogger("palestrix.worker")


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    if settings.queue_backend != "redis":
        print(
            "PALESTRIX_QUEUE_BACKEND is "
            f"'{settings.queue_backend}'; the worker only serves the 'redis' "
            "backend (inline runs jobs inside the API process).",
            file=sys.stderr,
        )
        return 2

    from .orchestration.queue import LAB_QUEUE, SLOW_QUEUES

    if argv:
        return _consume(argv[0])

    Base.metadata.create_all(bind=engine)
    from .migrations import upgrade

    upgrade(engine)
    _activate()
    reaper = start_reaper()
    lines = [LAB_QUEUE] * max(1, settings.lab_workers) + sorted(set(SLOW_QUEUES.values()))
    logger.info(
        "worker up: queues=%s redis=%s reaper=%s",
        ",".join(lines),
        settings.redis_url,
        "on" if reaper else "off",
    )
    try:
        supervise(lines)
    finally:
        if reaper is not None:
            reaper.stop()
    return 0


def _activate() -> None:
    activate_configured_adapters()
    activate_configured_detonator()
    activate_configured_cloud()
    activate_configured_platforms()  # Phase 8: grade passbacks retry on the reaper tick


def _consume(queue: str) -> int:
    """One RQ worker for one queue; a child of ``supervise``."""
    import redis as redis_lib
    from rq import Queue, Worker

    _activate()
    connection = redis_lib.from_url(get_settings().redis_url)
    Worker([Queue(queue, connection=connection)], connection=connection).work()
    return 0


def supervise(lines: list[str], start=None, pause: float = 2.0) -> None:
    """Keep one worker process per entry of ``lines`` alive until told to stop.
    A worker that dies is replaced; the others carry on meanwhile."""
    start = start or (lambda queue: subprocess.Popen([sys.executable, "-m", "palestrix.worker", queue]))
    stopping = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stopping.set())
    running = [(queue, start(queue)) for queue in lines]
    while not stopping.wait(pause):
        for at, (queue, process) in enumerate(running):
            if process.poll() is not None:
                logger.warning("the %s worker stopped (exit %s); starting another", queue, process.returncode)
                running[at] = (queue, start(queue))
    # Each finishes the job in hand, then exits.
    for _, process in running:
        process.terminate()
    for _, process in running:
        process.wait()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
