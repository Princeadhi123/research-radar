"""The web server. Reading is cacheable, and open unless a password is set; starting work needs the admin token."""
from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import re
import time
from typing import Callable
from urllib.parse import parse_qs

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, login, queue, views
from .config import ROOT, get_settings
from .db import utcnow
from .llm.client import ModelUnavailable, get_provider
from .pipeline import STREAMS, start_week
from .weeks import due_week, next_run

app = FastAPI(title="Research Radar", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
KEEP_SECONDS = 30
_kept: dict[tuple[str, str], tuple[float, str, bytes, bytes]] = {}


@app.middleware("http")
async def headers(request: Request, call_next):
    s, path = get_settings(), request.scope["path"]  # not request.url: a visitor can bend that with the Host header
    # Starting a run has its own token, so that a script can do it without signing in.
    guarded = bool(s.password_hash) and path not in login.OPEN and not (request.method == "POST" and path.startswith("/api/weeks/"))
    if guarded and not login.is_in(request.cookies.get(login.COOKIE, ""), s.password_hash, s.session_key):
        r = JSONResponse({"detail": "Sign in first"}, 401) if path.startswith(("/data/", "/api/")) else RedirectResponse("/login", 303)
        r.headers["Cache-Control"] = "no-store"
    else:
        r = await call_next(request)
        if s.password_hash:  # nothing on the way to the reader may keep a copy, and after an update nobody may mix old and new files
            r.headers["Cache-Control"] = "private, no-cache" if guarded else "no-store" if path == "/login" else "no-cache"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Content-Security-Policy"] = CSP.replace("form-action 'none'", "form-action 'self'") if path == "/login" else CSP
    return r


def _document(request: Request, make: Callable[[], dict | None]) -> Response:
    """Everyone reads the same few documents, so each is built from the database at most once per KEEP_SECONDS."""
    key, now = (get_settings().database_url, request.scope["path"]), time.monotonic()
    hit = _kept.get(key)
    if hit is None or now - hit[0] > KEEP_SECONDS:
        data = make()
        if data is None:  # misses are not kept: made-up addresses must not be able to fill the memory
            raise HTTPException(404, "Not found")
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        hit = _kept[key] = (now, f'W/"{hashlib.sha256(body).hexdigest()[:20]}"', body, gzip.compress(body, 6))
    _, tag, body, packed = hit
    head = {"ETag": tag, "Vary": "Accept-Encoding", "Cache-Control": "public, max-age=60, s-maxage=600, stale-while-revalidate=86400"}
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=head)
    if "gzip" in request.headers.get("accept-encoding", ""):
        return Response(packed, media_type="application/json", headers=head | {"Content-Encoding": "gzip"})
    return Response(body, media_type="application/json", headers=head)


def _week(week: str) -> str:
    if not re.fullmatch(r"\d{4}-W\d{2}", week):
        raise HTTPException(404, "Not found")
    return week


@app.api_route("/login", methods=["GET", "HEAD"])
def login_page(request: Request):
    s = get_settings()
    if not s.password_hash or login.is_in(request.cookies.get(login.COOKIE, ""), s.password_hash, s.session_key):
        return RedirectResponse("/", 303)
    return HTMLResponse(login.page())


@app.post("/login")
async def sign_in(request: Request):
    s, body = get_settings(), b""
    if not s.password_hash:
        return RedirectResponse("/", 303)
    async for part in request.stream():
        body += part
        if len(body) > 2000:
            raise HTTPException(413, "Too long")
    who = (request.headers.get("x-real-ip") if s.behind_proxy else None) or (request.client.host if request.client else "")
    password = parse_qs(body.decode("utf-8", "replace")).get("password", [""])[0]
    how = await run_in_threadpool(login.attempt, who, password, s.password_hash)
    if how == "blocked":
        return HTMLResponse(login.page("Too many wrong passwords. Try again in 15 minutes."), 429)
    if how == "wrong":
        return HTMLResponse(login.page("That password is not right."), 401)
    r = RedirectResponse("/", 303)
    r.set_cookie(login.COOKIE, login.session(s.password_hash, s.session_key), max_age=login.DAYS * 86400, httponly=True, samesite="lax", secure=s.behind_proxy)
    return r


@app.get("/api/session")
def session():
    return {"password": bool(get_settings().password_hash)}


@app.post("/api/signout")
def sign_out():
    r = JSONResponse({"ok": True})
    r.delete_cookie(login.COOKIE, httponly=True, samesite="lax", secure=get_settings().behind_proxy)
    return r


@app.get("/data/index.json")
def index(request: Request):
    return _document(request, views.index)


@app.get("/data/{week}/week.json")
def week(week: str, request: Request):
    try:
        return _document(request, lambda: views.week(_week(week)))
    except ValueError:
        raise HTTPException(404, "Not found")


@app.get("/data/{week}/papers/{arxiv_id}.json")
def paper(week: str, arxiv_id: str, request: Request):
    return _document(request, lambda: views.paper(_week(week), arxiv_id))


@app.get("/data/{week}/gaps/{slug}.json")
def gap(week: str, slug: str, request: Request):
    def make():
        data = views.gap(slug)
        return data if data and data["week"] == week else None
    return _document(request, make)


@app.api_route("/api/health", methods=["GET", "HEAD"])
def health():
    return {"ok": True, "version": __version__}


@app.get("/api/status")
def status(request: Request):
    """Counts, the names of the models, and when the next week starts. Reasons can hold account details, so they stay in `radar status`."""
    def make():
        s = get_settings()
        try:
            m = get_provider(s)
            models = {"reads": m.name, "codes": getattr(m, "code_name", m.name)}
        except ModelUnavailable:
            models = None
        out = {"jobs": queue.counts(), "models": models, "next_run": None, "due": None}
        if s.behind_proxy:  # only the server has a clock
            now, at = utcnow(), next_run(s.schedule_utc, utcnow())
            due = due_week(s.schedule_utc, now)
            out |= {"next_run": at.isoformat() + "Z", "due": {"week": due, "fields": views.fields_with_picks(due), "of": len(STREAMS), "hours": int((now - at).total_seconds() // 3600) + 168}}
        return out
    return _document(request, make)


@app.post("/api/weeks/{week}/run", status_code=202)
def run(week: str, authorization: str = Header(default="")):
    token = get_settings().admin_token
    if not token:
        raise HTTPException(403, "Starting runs over the web is off. Set RADAR_ADMIN_TOKEN to turn it on.")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "Wrong or missing token")
    try:
        return {"queued": start_week(week)}
    except ValueError as e:
        raise HTTPException(422, str(e))


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
