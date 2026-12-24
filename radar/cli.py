"""radar run | import | serve | work | schedule | export | results | page | status | retry | password | load"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from pathlib import Path

from . import queue, sandbox, showcase, views
from .config import ROOT, get_settings
from .db import utcnow
from .llm.client import USED, ModelUnavailable, get_provider
from .weeks import due_week, last_complete_week, next_run


def export(out: Path) -> int:
    """Write the whole site as plain files, ready for any CDN or static host."""
    if out.exists() and any(out.iterdir()) and not (out / "data" / "index.json").exists():
        raise SystemExit(f"{out} has other files in it; choose an empty folder")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "web", out)
    n = 0
    for path, data in views.everything():
        f = out / "data" / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        n += 1
    return n


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="radar", description="Weekly top papers, rebuilt, charted and mined for gaps.")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="queue a week and work until it is finished")
    r.add_argument("--week", default=None, help="like 2026-W51; default is the last complete week")
    r.add_argument("--workers", type=int, default=6)
    r.add_argument("--queue-only", action="store_true", help="leave the work to workers elsewhere")
    i = sub.add_parser("import", help="load finished folders from content/<week>")
    i.add_argument("week")
    i.add_argument("--author", required=True, help="who or what wrote the content")
    d = sub.add_parser("discover", help="collect and rank a week's papers, list the picks and fetch their text")
    d.add_argument("--week", default=None)
    g = sub.add_parser("repick", help="search again and choose a week's picks anew; finished papers that lose their place stay on the site")
    g.add_argument("--week", default=None)
    g.add_argument("--stream", choices=["general", "education"], default=None, help="only this one; default is both")
    v = sub.add_parser("serve", help="start the website")
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=8765)
    w = sub.add_parser("work", help="run workers")
    w.add_argument("--workers", type=int, default=4)
    w.add_argument("--kinds", default="", help="comma separated: discover,analyse,build,gaps,pilot")
    sub.add_parser("explain", help="write the reason in everyday words for results that have none")
    sub.add_parser("schedule", help="queue the new week every week at RADAR_SCHEDULE_UTC")
    sub.add_parser("results", help="print every finished result as one JSON text")
    g = sub.add_parser("page", help="refresh the public results page in docs/")
    g.add_argument("--from", dest="source", default=None, help="a file made with 'results', for example on the server; default is this computer's database")
    e = sub.add_parser("export", help="write the site as static files")
    e.add_argument("--out", default=str(ROOT / "dist"))
    pw = sub.add_parser("password", help="choose the password of a site on the internet; saves only its hash")
    pw.add_argument("--out", default=str(ROOT / "deploy" / "password.env"))
    lo = sub.add_parser("load", help="fill a new, empty database from a radar.db file")
    lo.add_argument("file")
    sub.add_parser("status", help="what is done, what waits, and why")
    sub.add_parser("retry", help="give failed jobs a fresh set of attempts")
    a = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")  # titles have letters that a redirected Windows console cannot write
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # it reports every small flaw in a PDF

    if a.cmd == "password":
        from getpass import getpass
        from .login import make_hash
        first = getpass("New password for the site (at least 12 characters, it stays invisible): ")
        if len(first) < 12:
            raise SystemExit("Too short: use at least 12 characters.")
        if getpass("The same again: ") != first:
            raise SystemExit("The two are not the same. Nothing was saved.")
        out = Path(a.out)
        out.write_text(f"RADAR_PASSWORD_HASH={make_hash(first)}\n", encoding="utf-8")
        print(f"Saved a scrambled copy in {out}. The password itself is not stored anywhere, so keep it in your password manager.")
    elif a.cmd == "load":
        from .move import load
        print("copied:", ", ".join(f"{n} {t}" for t, n in load(a.file).items()))
    elif a.cmd == "discover":
        from .pipeline import STREAMS, choose
        week = a.week or last_complete_week()
        for s in STREAMS:
            choose(week, s)
        from .sources.fulltext import CACHE, fetch_fulltext
        for st in views.week(week)["streams"]:
            for pick in st["papers"]:
                text = fetch_fulltext(pick["arxiv_id"], pick["links"], pick["title"])
                print(f"{week} {st['id']:9} {pick['place']}  {pick['arxiv_id']}  {pick['title']}\n    text: {(CACHE / (pick['arxiv_id'] + '.txt')).relative_to(ROOT).as_posix()} "
                      f"({len(text):,} characters)  {'finished' if pick['headline'] and pick['verdict'] else 'to do'}")
    elif a.cmd == "repick":
        from concurrent.futures import ThreadPoolExecutor
        from .pipeline import STREAMS, choose, queue_papers
        week = a.week or last_complete_week()
        with ThreadPoolExecutor(len(STREAMS)) as pool:
            for ids in pool.map(lambda s: choose(week, s, again=True), [a.stream] if a.stream else STREAMS):
                queue_papers(ids)
        for st in views.week(week)["streams"]:
            print(f"{st['name']}: {st['considered']:,} papers looked at")
            for q in st["papers"]:
                print(f"  {q['place']}  {q['arxiv_id']}  {q['title']}  [{'finished' if q['headline'] and q['verdict'] else 'to do'}]")
        _used()
        print(f"Now run: python -m radar.cli run --week {week}")
    elif a.cmd == "run":
        from .pipeline import start_week
        from .worker import release_ready, work
        week = a.week or last_complete_week()
        print(f"{week}: {start_week(week)} new discovery jobs")
        release_ready()
        if not a.queue_only:
            print("finished:", work(a.workers, until_empty=True, patient=True))
            _used()
            _status()
    elif a.cmd == "import":
        from .pipeline import import_week
        try:
            print("imported:", *import_week(a.week, a.author), sep="\n  ")
        except ValueError as e:
            print(f"Nothing was imported. {e}")
            return 1
    elif a.cmd == "serve":
        import uvicorn
        if get_settings().password_hash and len(get_settings().session_key) < 32:
            raise SystemExit("Set RADAR_SESSION_KEY too: python -c \"import secrets; print(secrets.token_hex(32))\"")
        uvicorn.run("radar.api:app", host=a.host, port=a.port, log_level="warning")
    elif a.cmd == "work":
        from .worker import release_ready, work
        release_ready()
        work(a.workers, [k for k in a.kinds.split(",") if k] or None)
    elif a.cmd == "explain":
        from .pipeline import explain_missing
        print("{} of {} results explained".format(*explain_missing()))
        _used()
    elif a.cmd == "schedule":
        import time
        from .pipeline import start_week
        spec = get_settings().schedule_utc
        while True:
            start_week(due_week(spec, utcnow()))  # also catches up if the machine was off; the dedupe key makes this harmless
            at = next_run(spec, utcnow())
            logging.info("next run at %s UTC", at)
            while (left := (at - utcnow()).total_seconds()) > 0:
                if again := queue.second_chance():
                    logging.info("%s failed job(s) get one more attempt", again)
                time.sleep(min(left, 300))
    elif a.cmd == "results":
        print(json.dumps(dict(views.everything()), default=str))
    elif a.cmd == "page":
        docs = json.loads(Path(a.source).read_text("utf-8")) if a.source else dict(views.everything())
        print(f"docs/ now shows {showcase.write(docs)} week(s)")
    elif a.cmd == "export":
        print(f"wrote {export(Path(a.out))} documents to {a.out}")
    elif a.cmd == "retry":
        print(f"{queue.retry_failed()} jobs back in the queue")
    elif a.cmd == "status":
        _status()
    return 0


def _used() -> None:
    if USED["calls"]:
        print(f"  Snowflake  {USED['calls']} questions, {USED['tokens_in']:,} tokens in, {USED['tokens_out']:,} out")


def _status() -> None:
    for kind, by in queue.counts().items():
        print(f"  {kind:9}", ", ".join(f"{n} {st}" for st, n in sorted(by.items())))
    for kind, status, why in queue.problems():
        print(f"  {kind} {status}: {why[:300]}")
    try:
        print("  model    ", get_provider().name)
    except ModelUnavailable as e:
        print("  model    ", f"none ({e})")
    print("  sandbox  ", sandbox.available() or "ready")


if __name__ == "__main__":
    sys.exit(main())
