"""A worker: take a job, do it, take the next. Start as many as you like, on as many machines as you like."""
from __future__ import annotations

import logging
import os
import random
import signal
import socket
import threading
import time
import uuid

from . import queue, sandbox
from .db import Job
from .llm.client import ModelUnavailable, get_provider
from .pipeline import HANDLERS, give_up
from .sandbox import SandboxUnavailable

log = logging.getLogger("radar.worker")
RECHECK_SECONDS = 300


def run_job(job: Job, handlers: dict = HANDLERS) -> str:
    stop = threading.Event()

    def beat():
        while not stop.wait(queue.LEASE.total_seconds() / 4):
            try:
                queue.heartbeat(job)
            except Exception:  # a missed beat is survivable; the lease covers several
                log.exception("heartbeat failed")

    threading.Thread(target=beat, daemon=True).start()
    try:
        handlers[job.kind](job.payload)
    except (ModelUnavailable, SandboxUnavailable) as e:
        queue.block(job, str(e))
        log.warning("%s %s waits: %s", job.kind, job.id, e)
        return "blocked"
    except Exception as e:
        log.exception("%s %s failed (attempt %s)", job.kind, job.id, job.attempts)
        error = f"{type(e).__name__}: {e}"
        if queue.fail(job, error) and job.attempts >= job.max_attempts:
            give_up(job.kind, job.payload, error)
        return "failed"
    finally:
        stop.set()
    queue.finish(job)
    return "done"


def ready_kinds() -> list[str]:
    """Which waiting jobs could run now?"""
    try:
        get_provider()
    except ModelUnavailable:
        return []
    return ["analyse", "gaps"] + ([] if sandbox.available() else ["build", "pilot"])


def release_ready() -> int:
    kinds = ready_kinds()
    return queue.release_blocked(kinds) if kinds else 0


def work(threads: int = 1, kinds: list[str] | None = None, until_empty: bool = False, patient: bool = False, poll: float = 2.0) -> dict[str, int]:
    """Run workers in this process. `until_empty` returns when no work is left; `patient` also waits for jobs that will be tried again."""
    tally: dict[str, int] = {}
    halt, lock = threading.Event(), threading.Lock()

    def loop():
        me = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"[:80]
        while not halt.is_set():
            try:
                if job := queue.claim(me, kinds):
                    log.info("%s %s started", job.kind, job.id)
                    how = run_job(job)
                    with lock:
                        tally[how] = tally.get(how, 0) + 1
                    continue
                for kind, payload in queue.give_up_dead():
                    log.error("%s %s failed: its worker died every time", kind, payload)
                    give_up(kind, payload, "its worker died every time")
                if until_empty and queue.left(kinds, patient) == 0:
                    return
            except Exception:
                log.exception("worker loop error")
            halt.wait(poll * (0.75 + random.random() / 2))

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda *_: halt.set())
    pool = [threading.Thread(target=loop) for _ in range(threads)]
    for t in pool:
        t.start()
    looked = time.monotonic()
    try:
        while any(t.is_alive() for t in pool):
            pool[0].join(0.1) if pool[0].is_alive() else time.sleep(0.05)
            if not until_empty and time.monotonic() - looked > RECHECK_SECONDS:
                looked = time.monotonic()
                release_ready()  # someone may have started Docker or filled in .env since
    except KeyboardInterrupt:
        halt.set()
        for t in pool:
            t.join()
    return tally
