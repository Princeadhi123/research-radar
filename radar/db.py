"""Storage. The same models run on SQLite (one laptop) and Postgres (many workers)."""
from __future__ import annotations

import datetime as dt
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from sqlalchemy import (JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, create_engine, event, text)
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import get_settings


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def printable(text: str) -> str:
    """Without control characters: Postgres refuses a null, and a terminal obeys some of the others."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)


class Base(DeclarativeBase):
    pass


class Paper(Base):
    """One paper picked up for one stream in one week."""
    __tablename__ = "papers"
    __table_args__ = (UniqueConstraint("week", "stream", "arxiv_id"), Index("ix_paper_week_stream_rank", "week", "stream", "rank"))
    id: Mapped[int] = mapped_column(primary_key=True)
    week: Mapped[str] = mapped_column(String(8))
    stream: Mapped[str] = mapped_column(String(16))
    arxiv_id: Mapped[str] = mapped_column(String(64))  # the arXiv number, or a short name made from the DOI for papers from elsewhere
    title: Mapped[str] = mapped_column(Text)
    abstract: Mapped[str] = mapped_column(Text)
    authors: Mapped[list] = mapped_column(JSON, default=list)
    published: Mapped[str] = mapped_column(String(10), default="")
    links: Mapped[dict] = mapped_column(JSON, default=dict)
    signals: Mapped[dict] = mapped_column(JSON, default=dict)
    scores: Mapped[dict] = mapped_column(JSON, default=dict)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    rank: Mapped[int] = mapped_column(Integer, default=0)      # position in the full candidate list
    selected: Mapped[int] = mapped_column(Integer, default=0)  # 1..top_n if picked, otherwise 0
    analysis: Mapped["Analysis | None"] = relationship(back_populates="paper", uselist=False, cascade="all, delete-orphan")
    build: Mapped["Build | None"] = relationship(back_populates="paper", uselist=False, cascade="all, delete-orphan")


class Analysis(Base):
    __tablename__ = "analyses"
    paper_id: Mapped[int] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"), primary_key=True)
    body: Mapped[dict] = mapped_column(JSON)
    author: Mapped[str] = mapped_column(String(80))  # which model wrote it
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    paper: Mapped[Paper] = relationship(back_populates="analysis")


class Build(Base):
    """A small rebuild of the paper's central claim: the code, and what it measured."""
    __tablename__ = "builds"
    paper_id: Mapped[int] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))  # done | failed | blocked
    code: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    log: Mapped[str] = mapped_column(Text, default="")
    author: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    paper: Mapped[Paper] = relationship(back_populates="build")


class Gap(Base):
    __tablename__ = "gaps"
    __table_args__ = (Index("ix_gap_week_stream", "week", "stream"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    week: Mapped[str] = mapped_column(String(8))
    stream: Mapped[str] = mapped_column(String(16))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    body: Mapped[dict] = mapped_column(JSON)
    study: Mapped[dict] = mapped_column(JSON, default=dict)   # pilot results, once run
    draft: Mapped[str] = mapped_column(Text, default="")      # paper draft in Markdown
    author: Mapped[str] = mapped_column(String(80), default="")


class Job(Base):
    """Durable work queue. Workers lease jobs; an expired lease puts the job back."""
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("dedupe_key"), Index("ix_job_claim", "status", "run_after", "priority"))
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued | running | done | failed
    priority: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=4)
    run_after: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    leased_until: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    worker: Mapped[str] = mapped_column(String(80), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class Turn(Base):
    """When the next request to a site may go out. Shared, so a hundred workers are as polite as one."""
    __tablename__ = "turns"
    host: Mapped[str] = mapped_column(String(80), primary_key=True)
    free_at: Mapped[float] = mapped_column(Float)  # seconds since 1970


class Search(Base):
    """Where we looked for one stream in one week, and how the picks were made."""
    __tablename__ = "searches"
    week: Mapped[str] = mapped_column(String(8), primary_key=True)
    stream: Mapped[str] = mapped_column(String(16), primary_key=True)
    papers: Mapped[int] = mapped_column(Integer)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    jury: Mapped[str] = mapped_column(String(80), default="")  # the model that judged; empty when the word rules did
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class Fulltext(Base):
    """A paper's text, fetched once for all workers. The site never shows it."""
    __tablename__ = "fulltexts"
    arxiv_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    text: Mapped[str] = mapped_column(Text)


_opening = threading.Lock()


def get_engine(url: str | None = None):
    with _opening:  # threads that start together share one engine
        return _engine(url or get_settings().database_url)


@lru_cache(maxsize=8)
def _engine(url: str):
    if url.startswith("sqlite"):
        if (file := make_url(url).database) and file != ":memory:":
            Path(file).parent.mkdir(parents=True, exist_ok=True)  # a fresh copy of the project has no data folder yet
        engine = create_engine(url, connect_args={"timeout": 30, "check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _pragmas(conn, _):
            for wait in (0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 0):  # on a new file this fails at once if another process is opening it too
                try:
                    conn.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError:
                    if not wait:
                        raise
                    time.sleep(wait)
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
    else:
        engine = create_engine(url, pool_size=10, max_overflow=20, pool_pre_ping=True)
    with engine.begin() as conn:
        # Workers that start together take turns creating the tables.
        conn.execute(text("BEGIN IMMEDIATE" if url.startswith("sqlite") else "SELECT pg_advisory_xact_lock(726311)"))
        Base.metadata.create_all(conn)
    return engine


@contextmanager
def session_scope(url: str | None = None):
    maker = sessionmaker(get_engine(url), expire_on_commit=False)
    s = maker()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
