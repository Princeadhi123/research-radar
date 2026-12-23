"""How much faster does a weekly run get with more workers? Real queue, real job graph, stand-in work.

Each job sleeps for its measured share of time instead of calling a model, so this measures the design, not the model.
The times are the averages of the automated run of week 2026-W51 on Snowflake (23 December 2026): thirteen sources searched and judged, five
papers read and rebuilt, two gap searches, seven pilots with their drafts. Every run is sped up just enough to last about a minute, and
workers ask for work that much more often too. Takes about a minute in all.   python -m radar.bench"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import ROOT

COUNTS = [1, 2, 4, 8, 16, 32, 64]
RUN_SECONDS, POLL = 55, 2.0  # how long one run should last here; how often an idle worker really asks for work
SECONDS = {"discover": 200, "analyse": 43, "build": 140, "gaps": 250, "pilot": 142}
FIELDS, PAPERS, GAPS = 8, 3, 3  # eight streams, to look past today's two
CHAIN = sum(SECONDS.values())  # one field, step after step
JOBS = FIELDS * (1 + PAPERS * 3 + 1 + GAPS)
WORK = FIELDS * (SECONDS["discover"] + PAPERS * (SECONDS["analyse"] + SECONDS["build"]) + SECONDS["gaps"] + GAPS * SECONDS["pilot"])


def child(workers: int, speed: float) -> None:
    from . import queue
    from .db import session_scope
    from sqlalchemy import select, func
    from .db import Job
    from .worker import work

    def handler(kind):
        def do(p):
            time.sleep(SECONDS[kind] / speed)
            f = p["f"]
            if kind == "discover":
                for i in range(PAPERS):
                    queue.enqueue("analyse", {"f": f, "i": i}, f"{f}:{i}", 4)
            elif kind == "analyse":
                queue.enqueue("build", p, f"{f}:{p['i']}", 3)
            elif kind == "build":
                queue.enqueue("built", p, f"{f}:{p['i']}")
                with session_scope() as s:
                    n = s.scalar(select(func.count()).where(Job.kind == "built", Job.dedupe_key.like(f"built:{f}:%")))
                if n == PAPERS:
                    queue.enqueue("gaps", {"f": f}, str(f), 2)
            elif kind == "gaps":
                for i in range(GAPS):
                    queue.enqueue("pilot", {"f": f, "i": i}, f"{f}:{i}", 1)
        return do

    import radar.worker as w
    table = {k: handler(k) for k in SECONDS} | {"built": lambda p: None}
    w.run_job.__defaults__ = (table,)
    for f in range(FIELDS):
        queue.enqueue("discover", {"f": f}, str(f), 5)
    t = time.perf_counter()
    done = work(workers, until_empty=True, poll=POLL / speed)
    print(json.dumps({"workers": workers, "s": time.perf_counter() - t, "done": done}))


def measure(n: int) -> tuple[int, float, float]:
    """(workers, minutes the week would take, speed-up used)"""
    speed = max(WORK / n, CHAIN) / RUN_SECONDS
    with tempfile.TemporaryDirectory() as d:
        env = os.environ | {"RADAR_DATABASE_URL": f"sqlite:///{Path(d, 'b.db').as_posix()}"}
        r = subprocess.run([sys.executable, "-m", "radar.bench", str(n), str(speed)], env=env, capture_output=True, text=True, cwd=ROOT, check=True)
    x = json.loads(r.stdout.strip().splitlines()[-1])
    assert x["done"] == {"done": JOBS}, x
    return n, x["s"] * speed / 60, speed


def describe(out: list[tuple[int, float, float]]) -> dict:
    """Words and chart from the numbers, whatever shape they take."""
    minutes = {n: m for n, m, _ in out}
    best = min(minutes.values())
    enough = min(n for n, m in minutes.items() if m <= best * 1.05)
    most, chain = max(minutes), CHAIN / 60
    after = (f"With {most} workers it is slower again, at {minutes[most]:.0f} minutes, because they get in each other\u2019s way at the queue."
             if minutes[most] > best * 1.1 else "More workers than that do not make it faster.")
    return {
        "text": [f"Take {FIELDS} fields instead of today\u2019s two, with three papers and three pilots each. One worker needs about {minutes[1]:.0f} minutes. "
                 f"{enough} workers need about {minutes[enough]:.0f}. {after}",
                 f"The reason is the order of the work. A field has to be searched, read, rebuilt, compared and tried in that order, and that chain alone takes about {chain:.1f} minutes. "
                 "So with unlimited workers the right move is not to hurry the same work. It is to cover more fields, and to give the same paper to several workers who check each other."],
        "charts": [{"title": f"A week of {FIELDS} fields drops from {minutes[1]:.0f} minutes to {minutes[enough]:.0f} with {enough} workers, and more do not help",
                    "kind": "line", "x_label": "Workers", "y_label": "Minutes to finish the week", "unit": "min",
                    "series": [{"name": "Measured on the real queue", "points": [{"x": n, "y": round(m, 2)} for n, m, _ in out]},
                               {"name": "Longest chain of steps", "points": [{"x": n, "y": round(chain, 2)} for n, _, _ in out]}],
                    "source": "Our benchmark",
                    "note": "The queue is real and the work is simulated: jobs wait for the times automated runs took. "
                            f"To finish in about a minute each, the runs were sped up {min(s for *_, s in out):.0f} to {max(s for *_, s in out):.0f} times, "
                            "which makes the queue\u2019s own overhead look larger than it is."}]}


def main() -> None:
    # The runs mostly wait, so they can share the computer.
    with ThreadPoolExecutor(len(COUNTS)) as pool:
        out = list(pool.map(measure, COUNTS))
    for n, m, speed in out:
        print(f"{n:3} workers  {m:6.1f} min   (ideal {max(WORK / n, CHAIN) / 60:5.1f}, sped up {speed:.0f} times)")
    (ROOT / "web" / "bench.json").write_text(json.dumps(describe(out), indent=1), encoding="utf-8")


if __name__ == "__main__":
    child(int(sys.argv[1]), float(sys.argv[2])) if len(sys.argv) > 2 else main()
