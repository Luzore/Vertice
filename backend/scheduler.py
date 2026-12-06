"""``python -m scheduler``: the process that keeps the system running through the day.

It runs three things on a timer, in New York time (ROADMAP section 16):

* every 30 seconds, the daily tasks that are due (collect, plan, publish, recheck,
  review before the close, close);
* every 10 seconds, one beat of the watcher (prices, exit rules, alerts);
* every 3 seconds, the answers the user gave in Telegram;
* every minute, the heartbeat that tells the API the worker is alive, the check that
  the API answers and the "still alive" for the outside monitor (``ops.watchdog``).

Nothing here keeps state of its own: stop it and start it again and it carries on
from what the database says.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import sys
from datetime import UTC, date, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import Engine

from collectors.alpaca import AlpacaCollector
from collectors.price_feed import AlpacaStream, FallbackFeed, PollingFeed
from collectors.registry import build_runtime
from core import clock, settings
from core.logging import configure_logging, get_logger
from core.settings import AppConfig
from db.session import make_engine
from engine.ai_analyst import build_gateway, live_analyst, runs_dir
from engine.ai_gateway import AIGateway
from engine.service import Service
from notify.messages import OutMessage
from notify.telegram import TelegramBot, TelegramClient
from ops.watchdog import Sender, ServerWatch, api_url, unsent

log = get_logger(__name__)

DUE_EVERY_S = 30
WATCH_EVERY_S = 10
TELEGRAM_EVERY_S = 3
BEAT_EVERY_S = 60


class DailyGateway:
    """One AI gateway per market day for the position reviews: its "rules only"
    switch, set after two failures, lasts for that day and no longer."""

    def __init__(self, config: AppConfig, engine: Engine) -> None:
        self._config, self._engine = config, engine
        self._day: date | None = None
        self._gateway: AIGateway | None = None

    def __call__(self) -> AIGateway | None:
        if not self._config.ai.enabled:
            return None
        today = clock.market_date(clock.now())
        if self._day != today:
            self._day = today
            self._gateway = build_gateway(
                self._config, engine=self._engine, dossier_dir=runs_dir() / "dossiers"
            )
        return self._gateway


def build_service(
    config: AppConfig, engine: Engine
) -> tuple[Service, AlpacaStream | None, list, ServerWatch]:
    """The service as it runs live, with whatever is configured in ``.env``."""
    secrets = settings.get_secrets()
    runtime = build_runtime(config, secrets, engine=engine)
    # Live prices are read every few seconds: they are not stored as raw snapshots.
    price_runtime = build_runtime(config, secrets)
    ready = secrets.source_status()
    stream = None
    if ready["alpaca"]:
        stream = AlpacaStream(
            secrets.alpaca_api_key.get_secret_value(), secrets.alpaca_api_secret.get_secret_value()
        )
    feed = FallbackFeed(stream, PollingFeed(AlpacaCollector(price_runtime)))
    bot = None
    send: Sender = unsent
    if config.notify.telegram and ready["telegram"]:
        client = TelegramClient(runtime)
        bot = TelegramBot(engine, config, client, client.chat_id)

        async def send(text: str) -> bool:
            return await client.send(OutMessage(text)) is not None

    service = Service(
        engine,
        config,
        feed=feed,
        bot=bot,
        runtime=runtime,
        analyst_factory=lambda: live_analyst(config, engine) if config.ai.enabled else None,
        gateway_factory=DailyGateway(config, engine),
    )
    ping = secrets.healthcheck_ping_url
    watch = ServerWatch(
        engine,
        config,
        send,
        api_url=api_url(),
        ping_url=ping.get_secret_value() if ping is not None else None,
    )
    return service, stream, [runtime, price_runtime], watch


def build_scheduler(
    service: Service, config: AppConfig, watch: ServerWatch | None = None
) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=config.system.timezone_market)
    jobs = [
        ("run_due", service.run_due, DUE_EVERY_S),
        ("watch_once", service.watch_once, WATCH_EVERY_S),
        ("telegram_once", service.telegram_once, TELEGRAM_EVERY_S),
    ]
    for name, job, seconds in jobs:
        # One at a time: a slow run is not piled upon, the missed beats are dropped.
        scheduler.add_job(job, "interval", seconds=seconds, max_instances=1, coalesce=True, id=name)
    if watch is not None:
        # The first heartbeat right away, not a minute after starting.
        scheduler.add_job(
            watch.once,
            "interval",
            seconds=BEAT_EVERY_S,
            max_instances=1,
            coalesce=True,
            id="watchdog",
            next_run_time=datetime.now(UTC),
        )
    return scheduler


async def serve() -> None:
    config = settings.get_config()
    configure_logging(secret_values=settings.get_secrets().secret_values())
    # The scheduler announces every run of every job; only its problems matter here.
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    engine = make_engine()
    service, stream, runtimes, watch = build_service(config, engine)
    scheduler = build_scheduler(service, config, watch)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(signum, stop.set)
    scheduler.start()
    stream_task = asyncio.create_task(stream.run()) if stream is not None else None
    log.info(
        "worker_started",
        telegram=service.bot is not None,
        price_stream=stream is not None,
        watching=service.watcher.watched_tickers(),
        watches_api=watch.api_url is not None,
        outside_monitor=watch.pings,
    )
    try:
        await stop.wait()
    finally:
        scheduler.shutdown(wait=False)
        if stream_task is not None:
            stream_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await stream_task
        for runtime in runtimes:
            await runtime.aclose()
        await watch.aclose()
        log.info("worker_stopped")


def main() -> int:
    asyncio.run(serve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
