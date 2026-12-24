from __future__ import annotations

import datetime as dt
import re


def last_complete_week(today: dt.date | None = None) -> str:
    """The last Monday-to-Sunday week whose papers are all out. arXiv shows papers sent in from Friday afternoon to Sunday
    only on Tuesday around 01:00 UTC, so on a Monday the week that just ended does not count yet."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    y, w, _ = (today - dt.timedelta(days=8)).isocalendar()
    return f"{y}-W{w:02d}"


def parse_week(week: str) -> tuple[dt.date, dt.date]:
    """'2026-W51' -> (Monday, Sunday). Raises ValueError on anything else."""
    m = re.fullmatch(r"(\d{4})-W(\d{2})", week or "")
    if not m:
        raise ValueError(f"week must look like 2026-W51, got {week!r}")
    start = dt.date.fromisocalendar(int(m[1]), int(m[2]), 1)
    return start, start + dt.timedelta(days=6)


def due_week(spec: str, now: dt.datetime) -> str:
    """The week that the latest run was for. A restart on Tuesday night, before the run, must not start the new week early."""
    return last_complete_week((next_run(spec, now) - dt.timedelta(days=7)).date())


def next_run(spec: str, now: dt.datetime) -> dt.datetime:
    """'TUE 05:00' -> the next Tuesday 05:00 UTC strictly after `now`."""
    day, clock = spec.split()
    hour, minute = map(int, clock.split(":"))
    ahead = (["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"].index(day.upper()) - now.weekday()) % 7
    t = (now + dt.timedelta(days=ahead)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return t if t > now else t + dt.timedelta(days=7)
