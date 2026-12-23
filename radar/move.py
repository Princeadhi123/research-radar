"""Move a finished radar.db file into another database, such as the Postgres of a server."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, func, select, text

from .db import Base, Paper, Turn, get_engine


def load(file: str | Path) -> dict[str, int]:
    """Copy everything, job history included, so that the other side does not pay for the same work again. Only into an empty database."""
    path = Path(file).resolve()
    if not path.is_file():
        raise SystemExit(f"{path} does not exist")
    source, target, copied = create_engine(f"sqlite:///file:{path.as_posix()}?mode=ro&uri=true"), get_engine(), {}
    with source.connect() as old, target.begin() as new:
        if new.scalar(select(func.count(Paper.id))):
            raise SystemExit("This database already has papers. Nothing was changed.")
        for table in Base.metadata.sorted_tables:
            if table is Turn.__table__:
                continue
            # Postgres refuses the null characters that some PDFs contain
            rows = [{k: v.replace("\x00", "") if isinstance(v, str) else v for k, v in r._mapping.items()} for r in old.execute(select(table))]
            for i in range(0, len(rows), 200):
                new.execute(table.insert(), rows[i:i + 200])
            copied[table.name] = len(rows)
            if target.dialect.name == "postgresql" and "id" in table.c:  # new rows must not get numbers that are taken
                new.execute(text(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), (SELECT COALESCE(MAX(id), 0) + 1 FROM {table.name}), false)"))
    source.dispose()
    return copied
