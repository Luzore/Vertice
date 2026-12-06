"""System status endpoints."""

from __future__ import annotations

from datetime import timedelta
from zoneinfo import ZoneInfo

from alembic.migration import MigrationContext
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import __version__, auth
from collectors.health import data_health
from core import clock, market_calendar, settings
from core.logging import get_logger
from db.migrate import head_revision
from db.session import get_engine, session_scope
from ops import watchdog

router = APIRouter()
log = get_logger(__name__)


def _database_status() -> dict[str, str | None]:
    """``ok`` only when the database answers and its schema is fully migrated."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
            revision = MigrationContext.configure(connection).get_current_revision()
    except Exception as exc:  # report the failure instead of crashing the health check
        log.error("database_check_failed", error=str(exc))
        return {"status": "error", "schema_revision": None}
    if revision != head_revision():
        return {"status": "needs_migration", "schema_revision": revision}
    return {"status": "ok", "schema_revision": revision}


def _worker_status(config: settings.AppConfig) -> dict[str, str | None]:
    """Whether the worker (watcher, daily tasks, Telegram) still beats."""
    stale = timedelta(minutes=config.ops.stale_minutes)
    try:
        with session_scope(get_engine()) as session:
            return watchdog.worker_state(session, clock.now(), stale).as_dict()
    except Exception as exc:  # a database without the table yet
        log.warning("worker_check_failed", error=type(exc).__name__)
        return {"status": "unknown", "last_beat": None, "started_at": None}


@router.get("/health", response_model=None)
def health(strict: bool = False) -> dict | JSONResponse:
    """Liveness check: version, clock in the three time zones, market, database and
    worker. It is public and says nothing private.

    With ``?strict=1`` it answers 503 unless the database is fine and the worker beats:
    for an outside monitor that asks instead of waiting for pings."""
    config = settings.get_config()
    moment = clock.now()
    database = _database_status()
    worker = _worker_status(config)
    body = {
        "status": "ok" if database["status"] == "ok" else "degraded",
        "system": config.system.name,
        "version": __version__,
        "mode": config.system.mode,
        "clock": "simulated" if clock.is_simulated() else "real",
        "time": {
            "utc": moment.isoformat(),
            "new_york": clock.to_market(moment).isoformat(),
            "user": clock.to_user(moment, ZoneInfo(config.system.timezone_user)).isoformat(),
            "user_timezone": config.system.timezone_user,
        },
        "market": market_calendar.market_status(moment),
        "database": database,
        "worker": worker,
    }
    if strict and (database["status"] != "ok" or worker["status"] != "ok"):
        return JSONResponse(body, status_code=503)
    return body


@router.get("/status/sources", dependencies=[Depends(auth.require_session)])
def sources() -> dict:
    """Health of every data source, and whether a critical one is down."""
    config = settings.get_config()
    with session_scope(get_engine()) as session:
        health = data_health(session, config.data)
    return {
        "state": health.state,
        "problems": health.problems,
        "sources": [
            {
                "source": item.source,
                "critical": item.critical,
                "status": item.status,
                "message": item.message,
                "updated_at": item.updated_at.isoformat() if item.updated_at else None,
                "datasets": item.datasets,
            }
            for item in health.sources
        ],
    }
