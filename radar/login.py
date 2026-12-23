"""One password for the whole site. It is off until RADAR_PASSWORD_HASH is set, which a server on the internet must do.

Only a slow hash of the password is stored. A visitor who knows it gets a signed cookie, so nothing about visits is kept.
A new password or a new RADAR_SESSION_KEY signs everyone out."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from html import escape

COOKIE = "radar_session"
DAYS = 30
TRIES, WINDOW = 10, 15 * 60
OPEN = {"/login", "/api/health", "/style.css", "/theme.js", "/icon.svg"}  # what the login page itself needs
_COST = {"n": 2 ** 15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}
_wrong: dict[str, list[float]] = {}
_lock = threading.Lock()
_few = threading.BoundedSemaphore(4)  # one check takes 32 MB, so many at once could use up the memory


def make_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt:{salt.hex()}:{hashlib.scrypt(password.encode(), salt=salt, **_COST).hex()}"


def _matches(password: str, stored: str) -> bool:
    try:
        kind, salt, want = stored.split(":")
        if kind != "scrypt":
            return False
        with _few:
            return hmac.compare_digest(hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_COST), bytes.fromhex(want))
    except ValueError:
        return False


def _sign(until: str, stored: str, key: str) -> str:
    return hmac.new(f"{key}|{stored}".encode(), until.encode(), hashlib.sha256).hexdigest()


def session(stored: str, key: str) -> str:
    until = str(int(time.time()) + DAYS * 86400)
    return f"{until}.{_sign(until, stored, key)}"


def is_in(cookie: str, stored: str, key: str) -> bool:
    until, _, signature = cookie.partition(".")
    if not (until.isascii() and until.isdigit() and len(until) < 12 and signature):
        return False
    return hmac.compare_digest(signature.encode(), _sign(until, stored, key).encode()) and int(until) > time.time()


def attempt(who: str, password: str, stored: str) -> str:
    """'in', 'wrong' or 'blocked'. After TRIES wrong passwords an address has to wait, even with the right one."""
    now = time.monotonic()
    with _lock:
        for k in [k for k, times in _wrong.items() if now - times[-1] > WINDOW]:
            del _wrong[k]
        times = [t for t in _wrong.get(who, []) if now - t < WINDOW]
        if len(times) >= TRIES:
            return "blocked"
        _wrong[who] = times + [now]  # counted before the slow check, so guesses sent at the same moment count too
    if not _matches(password[:200], stored):
        return "wrong"
    with _lock:
        _wrong.pop(who, None)
    return "in"


def page(message: str = "") -> str:
    note = f'<p class="wrong" role="alert">{escape(message)}</p>' if message else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Sign in | Research Radar</title>
<link rel="icon" href="icon.svg" type="image/svg+xml">
<script src="theme.js"></script>
<link rel="stylesheet" href="style.css">
</head>
<body class="squared">
<div class="tools corner"><button data-switch hidden><svg viewBox="0 0 24 24" aria-hidden="true"><path class="moon" d="M20 14.2A8.3 8.3 0 1 1 9.8 4a6.6 6.6 0 0 0 10.2 10.2z"/><path class="sun" d="M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0M12 2.5v1.8M12 19.7v1.8M2.5 12h1.8M19.7 12h1.8M5.3 5.3l1.2 1.2M17.5 17.5l1.2 1.2M5.3 18.7l1.2-1.2M17.5 6.5l1.2-1.2"/></svg><span>Dark mode</span></button></div>
<div class="signin">
<main>
<h1><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 13.5l5 5L20.5 5"/></svg>Research Radar</h1>
<form method="post" action="login">
<label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required autofocus>
{note}
<button>Sign in</button>
</form>
</main>
</div>
</body>
</html>"""
