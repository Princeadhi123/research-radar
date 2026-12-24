"""A durable job queue in the database.

Any number of workers can pull from it. A worker holds a job on a lease and keeps renewing it; if the worker dies the lease
runs out and another worker takes over. Every job has a dedupe key, so asking twice for the same work creates it once."""
from __future__ import annotations

import datetime as dt
import random

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from .db import Job, printable, session_scope, utcnow

LEASE = dt.timedelta(minutes=5)
WAITS = (60, 15 * 60, 2 * 3600)  # seconds before the next attempt: long enough for a source or the model to come back


def enqueue(kind: str, payload: dict, key: str, priority: int = 0, url: str | None = None) -> bool:
    """True if this created the job, False if it already existed."""
    try:
        with session_scope(url) as s:
            if s.scalar(select(Job.id).where(Job.dedupe_key == f"{kind}:{key}")):
                return False
            s.add(Job(kind=kind, payload=payload, dedupe_key=f"{kind}:{key}", priority=priority))
        return True  # if two ask at the same moment, the database refuses the second
    except IntegrityError:
        return False


def claim_statement(dialect: str, worker: str, kinds: list[str] | None, now: dt.datetime):
    ready = or_(and_(Job.status == "queued", Job.run_after <= now), and_(Job.status == "running", Job.leased_until < now, Job.attempts < Job.max_attempts))
    pick = select(Job.id).where(ready).order_by(Job.priority.desc(), Job.id).limit(1)
    if kinds:
        pick = pick.where(Job.kind.in_(kinds))
    if dialect == "postgresql":
        pick = pick.with_for_update(skip_locked=True)  # workers step past each other instead of queueing up
    # One statement picks and marks the job; repeating `ready` closes the gap where two workers chose the same row.
    return (update(Job).where(Job.id == pick.scalar_subquery(), ready)
            .values(status="running", worker=worker, leased_until=now + LEASE, attempts=Job.attempts + 1)
            .returning(Job.id).execution_options(synchronize_session=False))


def claim(worker: str, kinds: list[str] | None = None, url: str | None = None) -> Job | None:
    with session_scope(url) as s:
        got = s.execute(claim_statement(s.bind.dialect.name, worker, kinds, utcnow())).scalar()
        return s.get(Job, got) if got else None


def give_up_dead(url: str | None = None) -> list[tuple[str, dict]]:
    """Jobs whose worker died on the last attempt. Nobody was left to report it, and without this they would be tried, and paid for, for ever."""
    with session_scope(url) as s:
        rows = s.execute(update(Job).where(Job.status == "running", Job.leased_until < utcnow(), Job.attempts >= Job.max_attempts)
                         .values(status="failed", error="its worker died every time", leased_until=None, finished_at=utcnow())
                         .returning(Job.kind, Job.payload).execution_options(synchronize_session=False))
        return [tuple(r) for r in rows]


def _mine(job: Job):
    # A worker that lost its lease must not overwrite the result of the one that took over.
    return and_(Job.id == job.id, Job.worker == job.worker, Job.attempts == job.attempts, Job.status == "running")


def _set(job: Job, url, **values) -> bool:
    with session_scope(url) as s:
        return s.execute(update(Job).where(_mine(job)).values(**values).execution_options(synchronize_session=False)).rowcount == 1


def drop_waiting(s, kind: str, keys: list[str]) -> None:
    """Forget jobs that nobody has started, inside the caller's transaction. Asking for them again later works as if they were new."""
    s.execute(delete(Job).where(Job.kind == kind, Job.dedupe_key.in_([f"{kind}:{k}" for k in keys]), Job.status.in_(["queued", "blocked"])))


def heartbeat(job: Job, url: str | None = None) -> bool:
    return _set(job, url, leased_until=utcnow() + LEASE)


def finish(job: Job, url: str | None = None) -> bool:
    return _set(job, url, status="done", error="", leased_until=None, finished_at=utcnow())


def fail(job: Job, error: str, url: str | None = None, final: bool = False) -> bool:
    error = printable(error)
    if final or job.attempts >= job.max_attempts:
        return _set(job, url, status="failed", error=error[:4000], leased_until=None, finished_at=utcnow())
    wait = WAITS[min(job.attempts, len(WAITS)) - 1] * (0.75 + random.random() / 2)
    return _set(job, url, status="queued", error=error[:4000], leased_until=None, run_after=utcnow() + dt.timedelta(seconds=wait))


def block(job: Job, reason: str, url: str | None = None) -> bool:
    """Something a person has to set up (a model, Docker). Does not use up an attempt."""
    return _set(job, url, status="blocked", error=printable(reason)[:4000], leased_until=None, attempts=Job.attempts - 1)


def hand_back(job: Job, url: str | None = None) -> bool:
    """This worker has to stop now. Somebody else can start at once, and the attempt does not count."""
    return _set(job, url, status="queued", leased_until=None, run_after=utcnow(), attempts=Job.attempts - 1)


def second_chance(kinds: tuple[str, ...] = ("discover", "gaps"), url: str | None = None) -> int:
    """When one of these fails for good, a whole field goes without papers or questions. So it gets one more attempt a day, for four days."""
    now = utcnow()
    with session_scope(url) as s:
        return s.execute(update(Job).where(Job.status == "failed", Job.kind.in_(kinds), Job.finished_at < now - dt.timedelta(hours=20), Job.created_at > now - dt.timedelta(days=4, hours=12))
                         .values(status="queued", attempts=Job.max_attempts - 1, run_after=now, finished_at=None).execution_options(synchronize_session=False)).rowcount


def has_blocked(kinds: list[str], url: str | None = None) -> bool:
    with session_scope(url) as s:
        return s.scalar(select(Job.id).where(Job.status == "blocked", Job.kind.in_(kinds)).limit(1)) is not None


def release_blocked(kinds: list[str], url: str | None = None) -> int:
    with session_scope(url) as s:
        return s.execute(update(Job).where(Job.status == "blocked", Job.kind.in_(kinds)).values(status="queued", run_after=utcnow(), error="")
                         .execution_options(synchronize_session=False)).rowcount


def left(kinds: list[str] | None = None, patient: bool = False, url: str | None = None) -> int:
    """How many jobs can still produce work: running or ready, and with `patient` also those waiting for another attempt.
    A job puts its follow-up jobs in the queue before it is marked done, so this cannot touch zero half way through a week."""
    now = utcnow()
    waiting = Job.status == "queued" if patient else and_(Job.status == "queued", Job.run_after <= now)
    q = select(func.count()).select_from(Job).where(or_(waiting, Job.status == "running"))
    if kinds:
        q = q.where(Job.kind.in_(kinds))
    with session_scope(url) as s:
        return s.scalar(q)


def retry_failed(url: str | None = None) -> int:
    with session_scope(url) as s:
        return s.execute(update(Job).where(Job.status == "failed").values(status="queued", attempts=0, run_after=utcnow(), finished_at=None)
                         .execution_options(synchronize_session=False)).rowcount


def problems(url: str | None = None) -> list[tuple[str, str, str]]:
    """(kind, status, reason) for everything that waits or failed. For the operator, never for the public site."""
    with session_scope(url) as s:
        rows = s.execute(select(Job.kind, Job.status, Job.error).where(Job.status.in_(("blocked", "failed"))).distinct())
        return [tuple(r) for r in rows]


def counts(url: str | None = None) -> dict[str, dict[str, int]]:
    with session_scope(url) as s:
        out: dict[str, dict[str, int]] = {}
        for kind, status, n in s.execute(select(Job.kind, Job.status, func.count()).group_by(Job.kind, Job.status)):
            out.setdefault(kind, {})[status] = n
        return out
