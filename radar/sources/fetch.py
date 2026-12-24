"""Polite HTTP: a pace that all workers share, retries with backoff, a generic user agent."""
from __future__ import annotations

import ipaddress
import random
import socket
import time
from urllib.parse import urljoin, urlsplit

import httpx
from sqlalchemy import text

from ..db import session_scope

HEADERS = {"User-Agent": "research-radar/0.1"}
RETRY = {429, 500, 502, 503, 504}
PAUSE = {"export.arxiv.org": 3.0, "arxiv.org": 1.0, "api.crossref.org": 1.5, "api.openalex.org": 0.2}  # seconds between requests; arXiv asks for three on its API
# Books the next free slot in one statement. A slot more than an hour ahead can only come from a wrong clock, so it is ignored.
BOOK = text("""INSERT INTO turns (host, free_at) VALUES (:host, :now + :pause)
ON CONFLICT (host) DO UPDATE SET free_at = CASE WHEN turns.free_at > :now AND turns.free_at < :now + 3600 THEN turns.free_at ELSE :now END + :pause
RETURNING free_at""")


def _take_turn(url: str) -> None:
    host = urlsplit(url).hostname or ""
    pause = PAUSE.get(host, 0.0)
    if not pause:
        return
    with session_scope() as s:
        at = s.execute(BOOK, {"host": host, "now": time.time(), "pause": pause}).scalar_one() - pause
    time.sleep(max(0.0, at - time.time()))


def get(url: str, params: dict | None = None, tries: int = 4, timeout: float = 30.0) -> httpx.Response:
    last: Exception | None = None
    for attempt in range(tries):
        try:
            _take_turn(url)
            r = httpx.get(url, params=params, headers=HEADERS, timeout=timeout, follow_redirects=True)
            if r.status_code not in RETRY:
                r.raise_for_status()
                return r
            last = httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
            wait = float(r.headers.get("retry-after", 0) or 0) if r.headers.get("retry-after", "").isdigit() else 0
        except httpx.TransportError as e:
            last, wait = e, 0
        if wait > 300:
            break  # "come back tomorrow": asking again now would only be rude
        if attempt < tries - 1:
            time.sleep(min(30, max(wait, 1.5 * 2 ** attempt + random.random())))
    raise last  # type: ignore[misc]


def _public(host: str) -> bool:
    try:
        found = {a[4][0] for a in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
    except OSError:
        return False
    return bool(found) and all(ipaddress.ip_address(a.split("%")[0]).is_global for a in found)


def get_open(url: str, limit: int = 30_000_000, timeout: float = 45.0) -> bytes:
    """A file from an address that a catalogue gave us. Anybody can write such an address, so it may only lead to the public internet:
    every step is checked, also where the connection really went, and the size is limited."""
    for _ in range(6):
        at = urlsplit(url)
        if at.scheme not in ("http", "https") or at.port not in (None, 80, 443) or at.username or not at.hostname or not _public(at.hostname):
            raise ValueError("not a public web address")
        _take_turn(url)
        with httpx.stream("GET", url, headers=HEADERS | {"Accept-Encoding": "identity"}, timeout=timeout) as r:
            stream = r.extensions.get("network_stream")
            peer = stream.get_extra_info("server_addr") if stream else None
            if peer and not ipaddress.ip_address(peer[0].split("%")[0]).is_global:
                raise ValueError("not a public web address")
            if r.is_redirect:
                url = urljoin(url, r.headers.get("location", ""))
                continue
            r.raise_for_status()
            if r.headers.get("content-encoding", "identity").strip().lower() not in ("", "identity"):
                raise ValueError("packed although we asked for it plain")  # a kilobyte can unpack to gigabytes
            data, end = bytearray(), time.monotonic() + 120
            for part in r.iter_raw():
                data += part
                if len(data) > limit or time.monotonic() > end:
                    raise ValueError("the file is too large or too slow")
            return bytes(data)
    raise ValueError("too many redirects")
