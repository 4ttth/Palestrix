"""The queue worker's supervisor, and which line each job waits in."""

import signal
import sys
import types

from palestrix import worker
from palestrix.config import get_settings
from palestrix.orchestration import queue


def test_slow_work_never_waits_in_the_lab_line(monkeypatch):
    sent = []

    class FakeQueue:
        def __init__(self, name, connection=None):
            self.name = name

        def enqueue(self, _path, job, _kwargs, job_timeout=None):
            sent.append((job, self.name, job_timeout))

    monkeypatch.setitem(sys.modules, "rq", types.SimpleNamespace(Queue=FakeQueue))
    monkeypatch.setitem(sys.modules, "redis", types.SimpleNamespace(from_url=lambda url: None))
    monkeypatch.setattr(get_settings(), "queue_backend", "redis")
    queue.enqueue("instance.provision", instance_id="lab-1")
    queue.enqueue("sandbox.detonate", job_timeout=480, run_id="r")
    queue.enqueue("authoring.save", session_id="s")
    assert sent == [
        ("instance.provision", "palestrix", 900),
        ("sandbox.detonate", "palestrix-sandbox", 480),
        ("authoring.save", "palestrix-authoring", 3600),
    ]


def test_supervisor_replaces_a_dead_worker_and_stops_them_all(monkeypatch):
    handlers = {}
    monkeypatch.setattr(worker.signal, "signal", lambda number, handler: handlers.setdefault(number, handler))
    started = []

    class Process:
        returncode = None

        def __init__(self, name):
            self.name, self.polls, self.terminated, self.waited = name, 0, False, False
            started.append(self)

        def poll(self):
            self.polls += 1
            if len(started) == 3 and self.polls > 2:
                handlers[signal.SIGTERM]()  # enough seen: ask for a shutdown
            if self is started[0]:
                self.returncode = 1
            return self.returncode

        def terminate(self):
            self.terminated = True

        def wait(self):
            self.waited = True

    worker.supervise(["palestrix", "palestrix-sandbox"], start=Process, pause=0.001)
    assert [p.name for p in started] == ["palestrix", "palestrix-sandbox", "palestrix"]
    assert not started[0].terminated
    assert all(p.terminated and p.waited for p in started[1:])
