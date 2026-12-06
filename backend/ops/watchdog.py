"""Alerts when a piece of the server stops (ROADMAP section 17, phase 9).

The API and the worker watch each other, and an outside monitor watches the server:

* the worker writes a heartbeat in the database every minute;
* the API reads it: when the worker has been silent for ``ops.stale_minutes`` it sends
  a Telegram alert, and one more when the worker is back;
* the worker asks the API for ``/api/health`` and does the same when the dashboard
  stops answering;
* with ``HEALTHCHECK_PING_URL`` set, the worker tells that outside monitor "still
  alive" every ``ops.ping_every_minutes`` while both pieces answer. When the whole
  server goes down nobody inside can say so: the monitor notices the missing pings
  and alerts on its own.

Each outage is told once. What was already said is kept in ``system_status``, so a
restart does not repeat it; an alert Telegram did not accept is tried again.
"""

from __future__ import annotations

import json
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx2 as httpx
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from core import clock
from core.logging import get_logger
from core.settings import AppConfig, Secrets
from db import models
from db.session import session_scope

log = get_logger(__name__)

HEARTBEAT = "worker/heartbeat"
WORKER_WATCH = "watchdog/worker"  # written by the API: what it said about the worker
API_WATCH = "watchdog/api"  # written by the worker: what it said about the API
HELP = "docs/despliegue.md, «Si algo se cae»"
TIMEOUT_S = 10.0

# Sends a plain Telegram message; True when Telegram accepted it.
Sender = Callable[[str], Awaitable[bool]]


# --- reading the state ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WorkerState:
    # "ok": it beat recently; "stale": it stopped beating; "unknown": it never beat
    # (only the API is running, as in development).
    status: str
    last_beat: datetime | None
    started_at: datetime | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "status": self.status,
            "last_beat": self.last_beat.isoformat() if self.last_beat else None,
            "started_at": self.started_at.isoformat() if self.started_at else None,
        }


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _load(row: models.SystemStatus | None) -> dict[str, Any]:
    if row is None or not row.message:
        return {}
    try:
        data = json.loads(row.message)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _when(value: Any) -> datetime | None:
    return _aware(datetime.fromisoformat(value)) if isinstance(value, str) and value else None


def _row(session: Session, component: str, now: datetime) -> models.SystemStatus:
    row = session.get(models.SystemStatus, component)
    if row is None:
        row = models.SystemStatus(component=component, status="ok", updated_at=now)
        session.add(row)
    return row


def worker_state(session: Session, now: datetime, stale_after: timedelta) -> WorkerState:
    row = session.get(models.SystemStatus, HEARTBEAT)
    if row is None:
        return WorkerState("unknown", None)
    last = _aware(row.updated_at)
    started = _when(_load(row).get("started_at"))
    return WorkerState("stale" if now - last > stale_after else "ok", last, started)


def beat(engine: Engine, *, started_at: datetime, now: datetime | None = None) -> None:
    """The worker's heartbeat: "I am alive" with the time."""
    now = now or clock.now()
    with session_scope(engine) as session:
        row = _row(session, HEARTBEAT, now)
        row.status = "ok"
        row.message = json.dumps({"started_at": started_at.isoformat(), "pid": os.getpid()})
        row.updated_at = now


# --- the messages --------------------------------------------------------------------------------


def since_label(moment: datetime, now: datetime, tz: ZoneInfo) -> str:
    """'las 10:32 NY · 09:32 Monterrey', with the date when it was another day."""
    label = clock.dual_label(moment, tz)
    if clock.market_date(moment) == clock.market_date(now):
        return f"las {label}"
    return f"el {clock.to_market(moment):%Y-%m-%d} a las {label}"


def duration_label(span: timedelta) -> str:
    minutes = max(int(span.total_seconds() // 60), 1)
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    if hours < 48:
        return f"{hours} h {rest} min" if rest else f"{hours} h"
    return f"{hours // 24} días"


def worker_down_text(last_beat: datetime, now: datetime, tz: ZoneInfo) -> str:
    return (
        f"ALERTA · El worker no da señales desde {since_label(last_beat, now, tz)}. Sin él no hay "
        "vigilante de stops, ni Plan del día, ni respuestas por Telegram. Vigila tus stops en "
        f"el bróker y revisa el servidor ({HELP})."
    )


def worker_back_text(last_beat: datetime, now: datetime) -> str:
    return (
        f"El worker volvió a responder (estuvo callado {duration_label(now - last_beat)}). "
        "Las tareas del día que faltaban corren solas; revisa tus posiciones por si algún stop "
        "se tocó mientras tanto."
    )


def api_down_text(since: datetime, now: datetime, tz: ZoneInfo, detail: str) -> str:
    return (
        f"ALERTA · El dashboard no responde desde {since_label(since, now, tz)} ({detail}). El "
        "vigilante sigue funcionando y las alertas siguen llegando por aquí. Revisa el "
        f"servidor ({HELP})."
    )


def api_back_text(since: datetime, now: datetime) -> str:
    return f"El dashboard volvió a responder (estuvo caído {duration_label(now - since)})."


# --- the API watching the worker -----------------------------------------------------------------


class WorkerWatch:
    """The API's eye on the worker's heartbeat."""

    def __init__(self, engine: Engine, config: AppConfig, send: Sender) -> None:
        self._engine, self._send = engine, send
        self._stale = timedelta(minutes=config.ops.stale_minutes)
        self._tz = ZoneInfo(config.system.timezone_user)

    async def check(self, now: datetime | None = None) -> str | None:
        """Alert once when the heartbeat goes silent and once when it is back.
        Returns the message sent, if any."""
        now = now or clock.now()
        with session_scope(self._engine) as session:
            state = worker_state(session, now, self._stale)
            said = _load(session.get(models.SystemStatus, WORKER_WATCH))
        silent_since = _when(said.get("silent_since"))
        if state.status == "stale" and silent_since != state.last_beat:
            text = worker_down_text(state.last_beat, now, self._tz)
            if not await self._send(text):
                return None  # tried again at the next check
            self._remember({"silent_since": state.last_beat.isoformat()}, "caido", now)
            log.warning("worker_silent", last_beat=state.last_beat.isoformat())
            return text
        if state.status == "ok" and silent_since is not None:
            text = worker_back_text(silent_since, now)
            await self._send(text)
            self._remember({}, "ok", now)
            log.info("worker_back", silent_since=silent_since.isoformat())
            return text
        return None

    def _remember(self, data: dict, status: str, now: datetime) -> None:
        with session_scope(self._engine) as session:
            row = _row(session, WORKER_WATCH, now)
            row.status, row.message, row.updated_at = status, json.dumps(data), now


# --- the worker: heartbeat, the API and the outside monitor --------------------------------------


class ServerWatch:
    """The worker's side: its heartbeat, its eye on the API and the outside monitor."""

    def __init__(
        self,
        engine: Engine,
        config: AppConfig,
        send: Sender,
        *,
        api_url: str | None = None,
        ping_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        started_at: datetime | None = None,
    ) -> None:
        self._engine, self._send = engine, send
        self.api_url = api_url.rstrip("/") if api_url else None
        self._ping_url = ping_url
        self._stale = timedelta(minutes=config.ops.stale_minutes)
        self._ping_every = timedelta(minutes=config.ops.ping_every_minutes)
        self._tz = ZoneInfo(config.system.timezone_user)
        self._http = httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport)
        self.started_at = started_at or clock.now()
        self.last_ping: datetime | None = None

    @property
    def pings(self) -> bool:
        return self._ping_url is not None

    async def once(self, now: datetime | None = None) -> dict[str, bool]:
        now = now or clock.now()
        beat(self._engine, started_at=self.started_at, now=now)
        api_ok = await self._watch_api(now) if self.api_url else True
        pinged = False
        if self._ping_url and api_ok:
            due = self.last_ping is None or now - self.last_ping >= self._ping_every
            pinged = due and await self._ping(now)
        return {"api_ok": api_ok, "pinged": pinged}

    async def _ask_api(self) -> tuple[bool, str]:
        try:
            response = await self._http.get(f"{self.api_url}/api/health")
        except httpx.TimeoutException:
            return False, "no contesta"
        except httpx.HTTPError as error:
            return False, f"sin conexión: {type(error).__name__}"
        if response.status_code != 200:
            return False, f"responde {response.status_code}"
        return True, "ok"

    async def _watch_api(self, now: datetime) -> bool:
        ok, detail = await self._ask_api()
        with session_scope(self._engine) as session:
            said = _load(session.get(models.SystemStatus, API_WATCH))
        failing_since = _when(said.get("failing_since"))
        if ok:
            if failing_since is not None:
                if said.get("alerted"):
                    await self._send(api_back_text(failing_since, now))
                    log.info("api_back", failing_since=failing_since.isoformat())
                self._remember({}, "ok", now)
            return True
        failing_since = failing_since or now
        alerted = bool(said.get("alerted"))
        if not alerted and now - failing_since >= self._stale:
            alerted = await self._send(api_down_text(failing_since, now, self._tz, detail))
            log.warning("api_silent", failing_since=failing_since.isoformat(), detail=detail)
        self._remember(
            {"failing_since": failing_since.isoformat(), "alerted": alerted, "detail": detail},
            "caido",
            now,
        )
        return False

    def _remember(self, data: dict, status: str, now: datetime) -> None:
        with session_scope(self._engine) as session:
            row = _row(session, API_WATCH, now)
            row.status, row.message, row.updated_at = status, json.dumps(data), now

    async def _ping(self, now: datetime) -> bool:
        # The URL is a secret (whoever has it can fake the pings): it is never logged.
        try:
            response = await self._http.get(self._ping_url)
        except httpx.HTTPError as error:
            log.warning("monitor_ping_failed", error=type(error).__name__)
            return False
        if response.status_code >= 400:
            log.warning("monitor_ping_refused", status=response.status_code)
            return False
        self.last_ping = now
        return True

    async def aclose(self) -> None:
        await self._http.aclose()


# --- wiring --------------------------------------------------------------------------------------


async def unsent(text: str) -> bool:
    """Without Telegram the alerts only reach the log."""
    log.warning("watchdog_alert_not_sent", reason="telegram sin configurar", text=text)
    return False


async def _nothing() -> None:
    return None


def telegram_sender(
    config: AppConfig, secrets: Secrets
) -> tuple[Sender, Callable[[], Awaitable[None]]]:
    """A function that sends a plain message to the configured chat, and how to close
    what it opened."""
    if not config.notify.telegram or secrets.missing_for("telegram"):
        return unsent, _nothing

    from collectors.registry import build_runtime
    from notify.messages import OutMessage
    from notify.telegram import TelegramClient

    runtime = build_runtime(config, secrets)
    client = TelegramClient(runtime)

    async def send(text: str) -> bool:
        return await client.send(OutMessage(text)) is not None

    return send, runtime.aclose


def api_watch_enabled() -> bool:
    """Only the deployed API watches the worker (``VERTICE_WATCHDOG=1`` in compose):
    in development the worker is often not running on purpose."""
    return os.environ.get("VERTICE_WATCHDOG", "").strip() == "1"


def api_url() -> str | None:
    """Where the worker finds the API (``VERTICE_API_URL``); unset, it does not watch it."""
    value = os.environ.get("VERTICE_API_URL", "").strip()
    return value or None
