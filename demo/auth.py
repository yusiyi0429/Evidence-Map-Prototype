"""Password gate for a deployed demo: one shared password, a signed session cookie, and a login page.

Off unless DEMO_PASSWORD_HASH (a bcrypt hash, e.g. from `caddy hash-password`) is set, so local runs and tests are
unaffected. DEMO_SESSION_SECRET signs the cookie; without it a random secret is drawn at start, which signs everyone
out whenever the app restarts.
"""
import hashlib
import hmac
import os
import secrets
import threading
import time
from urllib.parse import quote

import bcrypt
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from pipeline.kb import ROOT

COOKIE = "demo_session"
MAX_AGE = 7 * 24 * 3600
OPEN_PATHS = {"/login", "/api/login", "/api/logout", "/api/health"}  # /api/health: the container healthcheck
FAILURES_ALLOWED, FAILURE_WINDOW = 10, 15 * 60  # per client, then 429 until the window passes

router = APIRouter()
_random_secret = secrets.token_bytes(32)
_failures: dict[str, list[float]] = {}
_lock = threading.Lock()


def enabled() -> bool:
    return bool(os.environ.get("DEMO_PASSWORD_HASH"))


def _secret() -> bytes:
    s = os.environ.get("DEMO_SESSION_SECRET")
    return s.encode() if s else _random_secret


def _sign(expires: int) -> str:
    return hmac.new(_secret(), str(expires).encode(), hashlib.sha256).hexdigest()


def make_token(now: float | None = None) -> str:
    expires = int(now if now is not None else time.time()) + MAX_AGE
    return f"{expires}.{_sign(expires)}"


def valid(token: str | None, now: float | None = None) -> bool:
    if not token or "." not in token:
        return False
    expires, sig = token.split(".", 1)
    if not expires.isdigit() or int(expires) < (now if now is not None else time.time()):
        return False
    return hmac.compare_digest(sig, _sign(int(expires)))


def _client(request: Request) -> str:
    """Caddy appends the address it saw to X-Forwarded-For, so the last entry is the one a visitor cannot forge."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "?"


def _recent_failures(client: str, now: float) -> list[float]:
    times = [t for t in _failures.get(client, []) if now - t < FAILURE_WINDOW]
    _failures[client] = times
    return times


async def gate(request: Request, call_next):
    """Middleware: without a valid session, pages redirect to /login and API calls get 401."""
    if not enabled() or request.url.path in OPEN_PATHS or valid(request.cookies.get(COOKIE)):
        return await call_next(request)
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "login required"}, status_code=401)
    target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    return RedirectResponse(f"/login?next={quote(target)}" if target != "/" else "/login", status_code=303)


class Login(BaseModel):
    password: str


@router.get("/login")
def login_page(request: Request):
    if not enabled() or valid(request.cookies.get(COOKIE)):
        return RedirectResponse("/", status_code=303)
    return FileResponse(ROOT / "demo/static/login.html", headers={"cache-control": "no-store"})


@router.post("/api/login", status_code=204)
def login(body: Login, request: Request, response: Response):
    if not enabled():
        return
    client, now = _client(request), time.time()
    with _lock:
        failures = _recent_failures(client, now)
        if len(failures) >= FAILURES_ALLOWED:
            retry = int(FAILURE_WINDOW - (now - failures[0])) + 1
            raise HTTPException(429, f"too many attempts; retry in {retry} s", headers={"retry-after": str(retry)})
    ok = bcrypt.checkpw(body.password.encode(), os.environ["DEMO_PASSWORD_HASH"].strip().encode())
    if not ok:
        with _lock:
            _recent_failures(client, now).append(now)
        raise HTTPException(401, "wrong password")
    with _lock:
        _failures.pop(client, None)
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(COOKIE, make_token(now), max_age=MAX_AGE, httponly=True, secure=secure, samesite="lax")


@router.post("/api/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(COOKIE)
