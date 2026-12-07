"""Access to the dashboard: one password, one signed session cookie.

Nothing of the dashboard is public (ROADMAP section 14). The password lives in
``.env`` as ``DASHBOARD_PASSWORD``; without it nobody can log in. A session is a
cookie the browser cannot read from scripts, signed with a key that only this
installation has, valid for thirty days. Five wrong passwords from one address lock
the login from that address for five minutes; everyone else can still log in.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets as random
import threading
import time
from collections import deque

from fastapi import HTTPException, Request, WebSocket
from sqlalchemy import Engine

from core import clock, settings
from core.logging import get_logger
from db import models
from db.session import get_engine, session_scope

COOKIE = "vertice_session"
SESSION_SECONDS = 30 * 24 * 3600
KEY_COMPONENT = "auth/session_key"
MAX_FAILURES, FAILURE_WINDOW_S = 5, 300
MAX_ADDRESSES = 10_000  # remembered at once; past that, the one that failed longest ago goes

log = get_logger(__name__)

# Recent failed logins (monotonic seconds) of each address. Five in five minutes lock
# the login from that address only: whoever guesses wrong cannot lock you out. The dict
# is kept in the order of each address's latest failure, the oldest first.
_failures: dict[str, deque[float]] = {}
_lock = threading.Lock()  # several logins are answered at once, each in its own thread


def configured() -> bool:
    return settings.get_secrets().dashboard_password is not None


def _key(engine: Engine | None = None) -> bytes:
    """The signing key of this installation, created the first time it is needed."""
    with session_scope(engine or get_engine()) as session:
        row = session.get(models.SystemStatus, KEY_COMPONENT)
        if row is None:
            row = models.SystemStatus(
                component=KEY_COMPONENT,
                status="ok",
                message=random.token_hex(32),
                updated_at=clock.now(),
            )
            session.add(row)
        return bytes.fromhex(row.message)


def _sign(expires: int) -> str:
    return hmac.new(_key(), str(expires).encode(), hashlib.sha256).hexdigest()


def new_token() -> str:
    expires = int(time.time()) + SESSION_SECONDS
    return f"{expires}.{_sign(expires)}"


def valid_token(token: str | None) -> bool:
    if not token or "." not in token:
        return False
    expires, _, signature = token.partition(".")
    if not expires.isdigit() or int(expires) < time.time():
        return False
    return hmac.compare_digest(signature, _sign(int(expires)))


def client_address(request: Request) -> str:
    """Where a login comes from. Behind Caddy it is the visitor's IP: Caddy rewrites
    X-Forwarded-For with the address it saw and uvicorn reads it from there. An IPv6
    address counts by its /64 network, the block that one home or one server gets."""
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host or "desconocida"
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address, 64), strict=False))
    return str(address)


def _recent(address: str, now: float) -> int:
    """Failures of ``address`` in the last five minutes (the caller holds the lock)."""
    return sum(now - moment < FAILURE_WINDOW_S for moment in _failures.get(address, ()))


def locked_out(address: str) -> bool:
    now = time.monotonic()
    with _lock:
        return _recent(address, now) >= MAX_FAILURES


def check_password(candidate: str, address: str) -> bool:
    """True when ``candidate`` is the dashboard password. A failure counts against
    ``address``."""
    password = settings.get_secrets().dashboard_password
    ok = password is not None and hmac.compare_digest(
        candidate.encode(), password.get_secret_value().encode()
    )
    if not ok:
        _count_failure(address)
    return ok


def _count_failure(address: str) -> None:
    now = time.monotonic()
    with _lock:
        moments = _failures.pop(address, None) or deque(maxlen=MAX_FAILURES)
        moments.append(now)
        _failures[address] = moments  # moved to the end: its failure is now the latest
        # From the front: forget whoever has not failed in five minutes and, while
        # there are too many, whoever failed longest ago.
        while _failures:
            oldest = next(iter(_failures))
            if len(_failures) <= MAX_ADDRESSES and now - _failures[oldest][-1] < FAILURE_WINDOW_S:
                break
            del _failures[oldest]
        locked = _recent(address, now) >= MAX_FAILURES
    if locked:
        log.warning("login_locked", address=address, minutes=FAILURE_WINDOW_S // 60)


def reset_failures(address: str | None = None) -> None:
    """Forget the failures of ``address`` (it just logged in), or everyone's."""
    with _lock:
        if address is None:
            _failures.clear()
        else:
            _failures.pop(address, None)


def require_session(request: Request) -> None:
    """Dependency of every protected route: a valid session, or 401."""
    if not configured():
        raise HTTPException(
            503, "falta DASHBOARD_PASSWORD en .env: sin contraseña nadie puede entrar"
        )
    if not valid_token(request.cookies.get(COOKIE)):
        raise HTTPException(401, "inicia sesión para continuar")


def socket_allowed(websocket: WebSocket) -> bool:
    return configured() and valid_token(websocket.cookies.get(COOKIE))
