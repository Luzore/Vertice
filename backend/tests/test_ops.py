"""Running on the server (phase 9): daily backups and the alerts when a piece stops."""

from __future__ import annotations

import contextlib
import gzip
import sqlite3
import time as wallclock
from datetime import date, time, timedelta
from pathlib import Path

import httpx2 as httpx
import pytest
from sqlalchemy import select, text

from core import clock, settings
from db import models
from db.session import session_scope
from ops import backup as backups
from ops import watchdog
from tests.conftest import SHIPPED_CONFIG, logged_in_client

CONFIG = settings.load_config(SHIPPED_CONFIG)
DAY = date(2026, 11, 11)


def note(engine, component: str, message: str = "") -> None:
    with session_scope(engine) as session:
        session.add(
            models.SystemStatus(
                component=component, status="ok", message=message, updated_at=clock.now()
            )
        )


def components(path: Path) -> set[str]:
    """What a backup holds, read from the compressed copy itself."""
    plain = path.with_suffix(".leido")
    plain.write_bytes(gzip.decompress(path.read_bytes()))
    with contextlib.closing(sqlite3.connect(plain)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        found = {row[0] for row in connection.execute("SELECT component FROM system_status")}
    plain.unlink()
    return found


# --- backups -----------------------------------------------------------------------------------


def test_a_backup_is_a_checked_compressed_copy_of_the_database(engine, db_url, tmp_path):
    note(engine, "test/before-the-backup")

    made = backups.make_backup(day=DAY, url=db_url)

    assert made.path == tmp_path / "backups" / "vertice-2026-11-11.db.gz"
    assert made.day == DAY and made.size_bytes == made.path.stat().st_size > 0
    assert "test/before-the-backup" in components(made.path)
    assert sorted(p.name for p in made.path.parent.iterdir()) == ["vertice-2026-11-11.db.gz"]


def test_only_the_newest_fourteen_backups_are_kept(engine, db_url, tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "notas.txt").write_text("no es un respaldo")
    days = [DAY + timedelta(days=n) for n in range(16)]

    for day in days:
        backups.make_backup(day=day, url=db_url, keep=CONFIG.ops.backup_keep)

    kept = backups.existing(folder)
    assert CONFIG.ops.backup_keep == 14
    assert [b.day for b in kept] == sorted(days[2:], reverse=True)  # newest first
    assert (folder / "notas.txt").exists()  # other files are left alone


def test_the_backup_of_a_day_made_again_is_replaced_by_a_fresh_copy(engine, db_url):
    first = backups.make_backup(day=DAY, url=db_url)
    note(engine, "test/after-the-first-copy")

    again = backups.make_backup(day=DAY, url=db_url)

    assert again.path == first.path
    assert len(backups.existing(first.path.parent)) == 1
    assert "test/after-the-first-copy" in components(again.path)


def test_a_backup_does_not_take_what_is_not_committed(engine, db_url):
    with engine.connect() as connection:
        connection.execute(
            text(
                "INSERT INTO system_status (component, status, updated_at) "
                "VALUES ('test/half-done', 'ok', '2026-11-11 15:00:00')"
            )
        )
        made = backups.make_backup(day=DAY, url=db_url)  # while that write is open
        connection.rollback()

    assert "test/half-done" not in components(made.path)


def test_restore_puts_a_backup_in_place_and_keeps_the_previous_database(engine, db_url, tmp_path):
    note(engine, "test/in-the-backup")
    made = backups.make_backup(day=DAY, url=db_url)
    note(engine, "test/after-the-backup")
    engine.dispose()

    previous = backups.restore(made.path, url=db_url)

    assert previous.name.startswith("vertice-test.db.antes-de-restaurar-")
    with session_scope(engine) as session:
        names = set(session.scalars(select(models.SystemStatus.component)))
    assert "test/in-the-backup" in names and "test/after-the-backup" not in names
    with contextlib.closing(sqlite3.connect(previous)) as connection:
        kept = {row[0] for row in connection.execute("SELECT component FROM system_status")}
    assert "test/after-the-backup" in kept


def test_a_damaged_backup_is_never_restored(engine, db_url, tmp_path):
    note(engine, "test/still-here")
    damaged = tmp_path / "vertice-2026-11-10.db.gz"
    damaged.write_bytes(gzip.compress(b"esto no es una base SQLite" * 100))
    engine.dispose()

    with pytest.raises(backups.BackupError, match="no es una base SQLite válida"):
        backups.restore(damaged, url=db_url)

    with session_scope(engine) as session:
        assert session.get(models.SystemStatus, "test/still-here") is not None
    assert not list(tmp_path.glob("*.restaurando"))


def test_the_size_of_a_backup_reads_well():
    def size(n: int) -> str:
        return backups.Backup(DAY, Path("x"), n).size_label

    assert [size(n) for n in (200, 150_000, 3_500_000)] == ["1 KB", "146 KB", "3.3 MB"]


def test_only_a_sqlite_file_can_be_backed_up(tmp_path):
    with pytest.raises(backups.BackupError, match="solo saben copiar una base SQLite"):
        backups.make_backup(url="postgresql://localhost/vertice")
    with pytest.raises(backups.BackupError, match="no existe la base"):
        backups.make_backup(url=f"sqlite:///{tmp_path / 'nada.db'}")


def test_the_backup_command_line(engine, db_url, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("DATABASE_URL", db_url)

    assert backups.main(["list"]) == 0
    assert "Todavía no hay respaldos" in capsys.readouterr().out
    assert backups.main(["now", "--date", "2026-11-11"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Respaldo listo: ") and out.endswith("se conservan 14.\n")
    assert backups.main(["list"]) == 0
    assert "2026-11-11" in capsys.readouterr().out
    file = tmp_path / "backups" / "vertice-2026-11-11.db.gz"
    assert backups.main(["restore", str(file)]) == 1  # refused without --yes
    assert "Detén la API y el worker" in capsys.readouterr().out
    engine.dispose()
    assert backups.main(["restore", str(file), "--yes"]) == 0
    assert "Base restaurada" in capsys.readouterr().out


@pytest.mark.anyio
async def test_the_backup_runs_once_a_day_after_the_nightly_review(busy, tmp_path):
    from engine.service import Service
    from tests.test_live import ScriptedFeed

    service = Service(busy, CONFIG, feed=ScriptedFeed())
    friday = date(2026, 11, 6)
    with clock.simulated(clock.market_time(friday, time(17, 29))) as moment:
        assert "backup" not in await service.run_due()
        moment.set(clock.market_time(friday, time(17, 31)))
        assert "backup" in await service.run_due()
        assert "backup" not in await service.run_due()

    assert [b.day for b in backups.existing(tmp_path / "backups")] == [friday]
    job = service._job("backup")  # noqa: SLF001
    assert job["ok"] and job["detail"].startswith("vertice-2026-11-06.db.gz (")


# --- the worker's heartbeat, read by the API ---------------------------------------------------


STALE = timedelta(minutes=CONFIG.ops.stale_minutes)


class Outbox:
    """A Telegram that records what it was asked to send."""

    def __init__(self, accepts: bool = True) -> None:
        self.sent: list[str] = []
        self.accepts = accepts

    async def __call__(self, text: str) -> bool:
        if self.accepts:
            self.sent.append(text)
        return self.accepts


def ny(hour: int, minute: int, day: date = DAY):
    return clock.market_time(day, time(hour, minute))


def test_the_worker_state_comes_from_its_heartbeat(engine):
    with session_scope(engine) as session:
        assert watchdog.worker_state(session, ny(10, 0), STALE).status == "unknown"

    watchdog.beat(engine, started_at=ny(9, 0), now=ny(10, 0))

    with session_scope(engine) as session:
        fresh = watchdog.worker_state(session, ny(10, 5), STALE)
        silent = watchdog.worker_state(session, ny(10, 6), STALE)
    assert (fresh.status, fresh.last_beat, fresh.started_at) == ("ok", ny(10, 0), ny(9, 0))
    assert silent.status == "stale"


@pytest.mark.anyio
async def test_the_api_alerts_once_when_the_worker_goes_silent_and_once_when_it_is_back(engine):
    outbox = Outbox()
    watch = watchdog.WorkerWatch(engine, CONFIG, outbox)
    watchdog.beat(engine, started_at=ny(9, 0), now=ny(10, 0))

    assert await watch.check(ny(10, 4)) is None
    assert await watch.check(ny(10, 6)) == (
        "ALERTA · El worker no da señales desde las 10:00 NY · 09:00 Monterrey. Sin él no hay "
        "vigilante de stops, ni Plan del día, ni respuestas por Telegram. Vigila tus stops en el "
        "bróker y revisa el servidor (docs/despliegue.md, «Si algo se cae»)."
    )
    assert await watch.check(ny(10, 7)) is None
    restarted = watchdog.WorkerWatch(engine, CONFIG, outbox)  # the API restarted
    assert await restarted.check(ny(10, 8)) is None
    assert len(outbox.sent) == 1

    watchdog.beat(engine, started_at=ny(10, 20), now=ny(10, 20))
    assert await restarted.check(ny(10, 21)) == (
        "El worker volvió a responder (estuvo callado 21 min). Las tareas del día que faltaban "
        "corren solas; revisa tus posiciones por si algún stop se tocó mientras tanto."
    )
    assert await restarted.check(ny(10, 22)) is None
    assert len(outbox.sent) == 2


@pytest.mark.anyio
async def test_an_alert_telegram_did_not_take_is_sent_again(engine):
    outbox = Outbox(accepts=False)
    watch = watchdog.WorkerWatch(engine, CONFIG, outbox)
    watchdog.beat(engine, started_at=ny(9, 0), now=ny(10, 0))

    assert await watch.check(ny(10, 6)) is None
    outbox.accepts = True
    assert (await watch.check(ny(10, 7))).startswith("ALERTA · El worker no da señales")


@pytest.mark.anyio
async def test_a_worker_silent_since_another_day_says_the_date(engine):
    outbox = Outbox()
    watchdog.beat(engine, started_at=ny(9, 0), now=ny(15, 0, date(2026, 11, 10)))

    await watchdog.WorkerWatch(engine, CONFIG, outbox).check(ny(9, 0))

    assert "desde el 2026-11-10 a las 15:00 NY · 14:00 Monterrey." in outbox.sent[0]


def test_how_long_something_was_down_reads_well():
    label = watchdog.duration_label
    assert [label(timedelta(seconds=s)) for s in (20, 61, 3600, 5400, 49 * 3600)] == [
        "1 min", "1 min", "1 h", "1 h 30 min", "2 días",
    ]  # fmt: skip


# --- the worker: heartbeat, the API and the outside monitor --------------------------------------


class Server:
    """The API and the outside monitor, as the worker sees them over HTTP."""

    def __init__(self) -> None:
        self.api_up = True
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        if request.url.host == "backend":
            if not self.api_up:
                raise httpx.ConnectError("connection refused", request=request)
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(200, text="OK")


@pytest.fixture
def server():
    return Server()


@pytest.fixture
async def worker_watch(engine, server):
    outbox = Outbox()
    watch = watchdog.ServerWatch(
        engine,
        CONFIG,
        outbox,
        api_url="http://backend:8000/",
        ping_url="https://hc-ping.example/0b4d-secreto",
        transport=httpx.MockTransport(server.handler),
        started_at=ny(9, 0),
    )
    yield watch, outbox
    await watch.aclose()


@pytest.mark.anyio
async def test_each_beat_of_the_worker_is_written_for_the_api(engine, worker_watch):
    watch, _ = worker_watch

    await watch.once(ny(10, 0))

    with session_scope(engine) as session:
        state = watchdog.worker_state(session, ny(10, 1), STALE)
    assert (state.status, state.last_beat, state.started_at) == ("ok", ny(10, 0), ny(9, 0))


@pytest.mark.anyio
async def test_the_worker_alerts_when_the_dashboard_stops_answering(server, worker_watch):
    watch, outbox = worker_watch

    assert (await watch.once(ny(10, 0)))["api_ok"]
    server.api_up = False
    for minute in (1, 5):
        assert not (await watch.once(ny(10, minute)))["api_ok"]
    assert outbox.sent == []  # 4 minutes: maybe a restart, not yet an outage
    await watch.once(ny(10, 6))
    assert outbox.sent == [
        "ALERTA · El dashboard no responde desde las 10:01 NY · 09:01 Monterrey (sin conexión: "
        "ConnectError). El vigilante sigue funcionando y las alertas siguen llegando por aquí. "
        "Revisa el servidor (docs/despliegue.md, «Si algo se cae»)."
    ]
    await watch.once(ny(10, 7))
    assert len(outbox.sent) == 1
    server.api_up = True
    await watch.once(ny(10, 10))
    assert outbox.sent[-1] == "El dashboard volvió a responder (estuvo caído 9 min)."
    await watch.once(ny(10, 11))
    assert len(outbox.sent) == 2


@pytest.mark.anyio
async def test_a_short_restart_of_the_dashboard_is_not_an_outage(server, worker_watch):
    watch, outbox = worker_watch
    server.api_up = False
    await watch.once(ny(10, 0))
    server.api_up = True
    await watch.once(ny(10, 2))

    assert outbox.sent == []


@pytest.mark.anyio
async def test_the_outside_monitor_hears_from_the_worker_while_everything_answers(
    server, worker_watch
):
    watch, _ = worker_watch

    def pings() -> int:
        return sum(url.startswith("https://hc-ping.example/") for url in server.calls)

    assert (await watch.once(ny(10, 0)))["pinged"]
    assert not (await watch.once(ny(10, 1)))["pinged"]  # every five minutes
    assert (await watch.once(ny(10, 5)))["pinged"]
    server.api_up = False
    assert not (await watch.once(ny(10, 10)))["pinged"]  # the monitor notices the silence
    assert pings() == 2


@pytest.mark.anyio
async def test_the_monitor_address_never_reaches_the_log(engine, server):
    import io

    from core.logging import configure_logging

    address = "https://hc-ping.example/0b4d-secreto"
    stream = io.StringIO()
    configure_logging("INFO", secret_values=[address], stream=stream)
    watch = watchdog.ServerWatch(
        engine, CONFIG, Outbox(), ping_url=address,
        transport=httpx.MockTransport(server.handler),
    )  # fmt: skip
    try:
        assert (await watch.once(ny(10, 0)))["pinged"]
    finally:
        await watch.aclose()

    written = stream.getvalue()
    assert "HTTP Request: GET" in written  # the HTTP library logged the request...
    assert "0b4d-secreto" not in written  # ...without the address


def test_the_monitor_address_is_kept_like_a_key(monkeypatch):
    monkeypatch.setenv("HEALTHCHECK_PING_URL", "https://hc-ping.example/0b4d-secreto")
    settings.reset_caches()

    secrets = settings.get_secrets()

    assert "https://hc-ping.example/0b4d-secreto" in secrets.secret_values()  # scrubbed from logs
    assert "0b4d" not in repr(secrets)
    assert "HEALTHCHECK_PING_URL=" in (settings.repo_root() / ".env.example").read_text()


def test_the_worker_runs_the_watch_every_minute_from_the_start(engine):
    from engine.service import Service
    from scheduler import BEAT_EVERY_S, build_scheduler
    from tests.test_live import ScriptedFeed

    service = Service(engine, CONFIG, feed=ScriptedFeed())
    watch = watchdog.ServerWatch(engine, CONFIG, Outbox())
    scheduler = build_scheduler(service, CONFIG, watch)

    job = scheduler.get_job("watchdog")
    assert job is not None and job.trigger.interval == timedelta(seconds=BEAT_EVERY_S)
    assert {j.id for j in scheduler.get_jobs()} == {
        "run_due", "watch_once", "telegram_once", "watchdog",
    }  # fmt: skip


# --- the dashboard and /api/health ---------------------------------------------------------------


def test_a_silent_worker_puts_the_dashboard_in_precaution(engine, db_url, monkeypatch):
    with logged_in_client(monkeypatch, db_url, keys=True) as client:
        status = client.get("/api/dashboard").json()["status"]
        assert status["worker"]["status"] == "unknown"  # only the API is running
        assert status["state"] != "PRECAUCION"

        watchdog.beat(engine, started_at=clock.now(), now=clock.now() - timedelta(minutes=10))
        status = client.get("/api/dashboard").json()["status"]
        assert status["state"] == "PRECAUCION"
        assert status["text"].startswith("Precaución: El worker no da señales desde las ")
        assert "sin él no hay vigilante de stops" in status["text"]
        assert status["action"].startswith("Vigila tus stops en el bróker")

        watchdog.beat(engine, started_at=clock.now(), now=clock.now())
        status = client.get("/api/dashboard").json()["status"]
        assert status["worker"]["status"] == "ok"
        assert status["state"] != "PRECAUCION"


def test_health_reports_the_worker_and_fails_in_strict_mode_without_it(engine, db_url, monkeypatch):
    with logged_in_client(monkeypatch, db_url) as client:
        assert client.get("/api/health").json()["worker"]["status"] == "unknown"
        assert client.get("/api/health?strict=1").status_code == 503

        watchdog.beat(engine, started_at=clock.now(), now=clock.now())
        response = client.get("/api/health?strict=1")
        assert response.status_code == 200 and response.json()["worker"]["status"] == "ok"

        watchdog.beat(engine, started_at=clock.now(), now=clock.now() - timedelta(minutes=10))
        assert client.get("/api/health").status_code == 200  # Docker's check: the API is up
        response = client.get("/api/health?strict=1")
        assert response.status_code == 503 and response.json()["worker"]["status"] == "stale"


def test_the_deployed_api_watches_the_worker_and_alerts_by_telegram(engine, db_url, monkeypatch):
    outbox = Outbox()

    async def close() -> None:
        return None

    monkeypatch.setattr(watchdog, "telegram_sender", lambda config, secrets: (outbox, close))
    monkeypatch.setenv("VERTICE_WATCHDOG", "1")
    watchdog.beat(engine, started_at=clock.now(), now=clock.now() - timedelta(minutes=10))

    with logged_in_client(monkeypatch, db_url):
        deadline = wallclock.monotonic() + 5
        while not outbox.sent and wallclock.monotonic() < deadline:
            wallclock.sleep(0.05)

    assert len(outbox.sent) == 1 and outbox.sent[0].startswith("ALERTA · El worker no da señales")


def test_in_development_the_api_does_not_watch_the_worker(monkeypatch):
    monkeypatch.delenv("VERTICE_WATCHDOG", raising=False)
    monkeypatch.delenv("VERTICE_API_URL", raising=False)
    assert not watchdog.api_watch_enabled() and watchdog.api_url() is None

    monkeypatch.setenv("VERTICE_WATCHDOG", "1")
    monkeypatch.setenv("VERTICE_API_URL", "http://backend:8000")
    assert watchdog.api_watch_enabled() and watchdog.api_url() == "http://backend:8000"
