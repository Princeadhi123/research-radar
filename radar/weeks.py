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
