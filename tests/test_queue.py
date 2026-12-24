import datetime as dt
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import update

from radar import queue
from radar.db import Job, session_scope, utcnow


def age(job_id, **values):
    with session_scope() as s:
        s.execute(update(Job).where(Job.id == job_id).values(**values))


def test_same_work_is_queued_once(db):
    assert queue.enqueue("a", {}, "k") and not queue.enqueue("a", {}, "k")


def test_many_workers_never_share_a_job(db):
    for i in range(120):
        queue.enqueue("a", {"i": i}, str(i))

    def drain(n):
        got = []
        while job := queue.claim(f"w{n}"):
            got.append(job.id)
            queue.finish(job)
        return got

    with ThreadPoolExecutor(12) as ex:
        ids = [i for part in ex.map(drain, range(12)) for i in part]
    assert len(ids) == 120 == len(set(ids))
    assert queue.counts() == {"a": {"done": 120}}


def test_a_dead_workers_job_is_taken_over_and_it_cannot_write_back(db):
    queue.enqueue("a", {}, "k")
    dead = queue.claim("dead")
    assert queue.claim("next") is None
    age(dead.id, leased_until=utcnow() - dt.timedelta(seconds=1))
    alive = queue.claim("next")
    assert alive.id == dead.id and alive.attempts == 2
    assert not queue.finish(dead) and not queue.heartbeat(dead)
    assert queue.finish(alive)


def test_failures_back_off_then_stop(db):
    queue.enqueue("a", {}, "k")
    for n in range(1, 5):
        job = queue.claim("w")
        assert job.attempts == n
        queue.fail(job, "boom")
        assert queue.claim("w") is None  # not before its waiting time is over
        age(job.id, run_after=utcnow())
    assert queue.counts() == {"a": {"failed": 1}}


def test_blocked_work_waits_without_using_attempts(db):
    queue.enqueue("a", {}, "k")
    queue.block(queue.claim("w"), "no model")
    assert queue.claim("w") is None
    assert queue.release_blocked(["a"]) == 1
    assert queue.claim("w").attempts == 1


def test_kinds_and_priority(db):
    queue.enqueue("a", {}, "1"); queue.enqueue("b", {}, "2", priority=9); queue.enqueue("a", {}, "3", priority=5)
    assert queue.claim("w", ["a"]).dedupe_key == "a:3"
    assert queue.claim("w").kind == "b"


def test_postgres_workers_skip_locked_rows():
    """Checks the SQL we would send. Running it against a live Postgres is still to be done."""
    from sqlalchemy.dialects import postgresql
    sql = " ".join(str(queue.claim_statement("postgresql", "w", ["build"], utcnow()).compile(dialect=postgresql.dialect())).split())
    assert "FOR UPDATE SKIP LOCKED" in sql and sql.startswith("UPDATE jobs SET") and "RETURNING jobs.id" in sql


def test_many_idle_workers_stop_promptly_and_none_leaves_early(db):
    """A chain of jobs, each queued by the one before, with far more workers than work."""
    import time
    from radar import worker

    def step(p):
        time.sleep(0.05)
        if p["n"] < 6:
            queue.enqueue("a", {"n": p["n"] + 1}, str(p["n"] + 1))

    real = worker.run_job
    worker.run_job = lambda job: real(job, {"a": step})
    try:
        queue.enqueue("a", {"n": 0}, "0")
        t = time.monotonic()
        assert worker.work(32, until_empty=True, poll=0.02) == {"done": 7}
        took = time.monotonic() - t
        assert took < 30, f"took {took:.0f} s"  # about 1 s on an idle computer, 5 s and more on a busy one
    finally:
        worker.run_job = real


def test_left_counts_what_can_still_happen(db):
    queue.enqueue("a", {}, "1")
    assert queue.left() == 1
    job = queue.claim("w")
    assert queue.left() == 1
    queue.fail(job, "x")
    assert queue.left() == 0 and queue.left(patient=True) == 1


def test_many_workers_can_start_on_a_new_database(db):
    from concurrent.futures import ThreadPoolExecutor
    from radar import queue
    with ThreadPoolExecutor(12) as ex:
        made = list(ex.map(lambda i: queue.enqueue("analyse", {}, "same"), range(12)))
    assert sum(made) == 1


def test_a_job_that_kills_its_worker_is_not_tried_for_ever(db):
    queue.enqueue("a", {"paper": 1}, "k")
    for n in range(1, 5):
        job = queue.claim("w")
        assert job.attempts == n and queue.give_up_dead() == []
        age(job.id, leased_until=utcnow() - dt.timedelta(seconds=1))
    assert queue.claim("w") is None
    assert queue.give_up_dead() == [("a", {"paper": 1})] and queue.give_up_dead() == []
    assert queue.counts() == {"a": {"failed": 1}} and queue.left() == 0


def test_control_characters_do_not_reach_the_database(db):
    queue.enqueue("a", {}, "k")
    queue.fail(queue.claim("w"), "bad \x00\x1b[2J thing\nnext line")
    from radar.db import Job, session_scope
    with session_scope() as s:
        assert s.query(Job).one().error == "bad [2J thing\nnext line"


def test_waits_are_long_enough_for_a_source_to_come_back(db):
    queue.enqueue("a", {}, "k")
    for least, most in ((40, 80), (10 * 60, 20 * 60), (80 * 60, 160 * 60)):
        job = queue.claim("w")
        queue.fail(job, "boom")
        with session_scope() as s:
            assert least < (s.get(Job, job.id).run_after - utcnow()).total_seconds() < most
        age(job.id, run_after=utcnow())


def test_a_failed_search_gets_one_more_attempt_a_day_and_not_for_ever(db):
    for kind in ("discover", "build"):
        queue.enqueue(kind, {}, "k")
        queue.fail(queue.claim("w", [kind]), "boom", final=True)
    assert queue.second_chance() == 0                                   # not on the same day
    with session_scope() as s:
        s.execute(update(Job).values(finished_at=utcnow() - dt.timedelta(hours=21)))
    assert queue.second_chance() == 1 and queue.second_chance() == 0     # a single paper that failed does not come back
    job = queue.claim("w")
    assert job.kind == "discover" and job.attempts == job.max_attempts   # one attempt, not four
    queue.fail(job, "boom")
    age(job.id, finished_at=utcnow() - dt.timedelta(hours=21), created_at=utcnow() - dt.timedelta(days=5))
    assert queue.second_chance() == 0


def test_an_update_hands_running_work_back_at_once(db, monkeypatch):
    import signal
    import threading
    import time
    from radar import worker
    handler, busy, end = {}, threading.Event(), threading.Event()
    monkeypatch.setattr(worker.signal, "signal", lambda which, do: handler.setdefault(which, do))
    real = worker.run_job
    monkeypatch.setattr(worker, "run_job", lambda job: real(job, {"a": lambda p: (busy.set(), end.wait(20))}))
    queue.enqueue("a", {}, "k")

    def update_comes():
        busy.wait(20)
        handler[signal.SIGTERM]()
        for _ in range(200):
            if queue.counts() == {"a": {"queued": 1}}:
                break
            time.sleep(0.05)
        seen.append(queue.counts())
        end.set()
    seen = []
    t = threading.Thread(target=update_comes)
    t.start()
    worker.work(1, poll=0.02)
    t.join()
    assert seen == [{"a": {"queued": 1}}] == [queue.counts()]           # and the old worker cannot mark it as done
    assert queue.claim("next").attempts == 1
