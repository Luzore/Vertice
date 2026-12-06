"""The nightly review and the weekly summary (ROADMAP sections 13 and 16).

Each trading day after the close:

1. the outcome of every idea not decided yet, from the daily bars;
2. the calibration of the AI's probabilities and the day's Brier score;
3. up to three new hypotheses from the AI, about what the day showed;
4. the evaluation of every lesson under test: the code counts, the database decides.

On Saturdays the weekly summary: the week against SPY, the trades, the calibration
retrained and what the system learned.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from core import clock
from core.settings import AppConfig
from db import models
from db.session import session_scope
from engine import metrics, states
from engine.ai_client import TASK_LESSONS
from engine.ai_gateway import AIGateway
from learning import calibration, gate, lessons, outcomes

STATS_WINDOW_DAYS = 90
MISSED_WINDOW_DAYS = 7


@dataclass
class NightlyReport:
    day: date
    outcomes: dict[str, int] = field(default_factory=dict)
    brier: float | None = None
    samples: int = 0
    calibration: str = "shrink"
    proposed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    ai_note: str = ""
    review: lessons.Review | None = None
    missed: list[dict] = field(default_factory=list)

    def text(self) -> str:
        lines = [f"Revisión nocturna del {self.day.isoformat()}"]
        decided = sum(self.outcomes.get(s, 0) for s in outcomes.RESOLVED)
        if decided:
            labels = (
                (outcomes.TARGET, "al objetivo"),
                (outcomes.STOP, "al stop"),
                (outcomes.EXPIRED, "sin llegar"),
            )
            parts = [f"{self.outcomes[s]} {label}" for s, label in labels if self.outcomes.get(s)]
            lines.append(f"Ideas decididas hoy: {', '.join(parts)}.")
        if self.brier is not None:
            lines.append(
                f"Calibración de la IA: Brier {self.brier:.3f} con {self.samples} resultados "
                "(menor es mejor; 0.25 es decir siempre 50%)."
            )
        else:
            lines.append("Calibración: todavía no hay resultados con probabilidad de la IA.")
        if self.proposed:
            listed = ", ".join(self.proposed)
            lines.append(f"Hipótesis nuevas (no influyen hasta confirmarse): {listed}.")
        if self.ai_note:
            lines.append(f"Sin hipótesis de la IA: {self.ai_note}.")
        if self.review is not None:
            if self.review.activated:
                lines.append(f"Lecciones que entran en vigor: {', '.join(self.review.activated)}.")
            if self.review.retired:
                lines.append(f"Lecciones retiradas: {', '.join(self.review.retired)}.")
            if self.review.refuted:
                lines.append(f"Hipótesis refutadas: {', '.join(self.review.refuted)}.")
        if self.missed:
            listed = ", ".join(f"{m['ticker']} (+{m['best_r']:.1f}R)" for m in self.missed[:5])
            lines.append(f"Oportunidades perdidas (NO HOY que llegaron a +2R): {listed}.")
        return "\n".join(lines)


def _json(data: Any) -> str:
    return "```json\n" + json.dumps(data, ensure_ascii=False, indent=1, default=str) + "\n```"


def day_summary(session: Session, day: date) -> str:
    """What the lesson writer reads: the day's results, recent statistics, the
    missed opportunities, the errors and the lessons that already exist."""
    trades = [t for t in metrics.closed_trades(session) if clock.market_date(t.closed_at) == day]
    decided = list(
        session.scalars(
            select(models.Idea).where(
                models.Idea.outcome_day == day, models.Idea.outcome.in_(sorted(outcomes.RESOLVED))
            )
        )
    )
    runs = {
        run.id: run.regime
        for run in session.scalars(
            select(models.Run).where(models.Run.id.in_({i.run_id for i in decided} or {-1}))
        )
    }
    since = day - timedelta(days=STATS_WINDOW_DAYS)
    recent = list(
        session.scalars(
            select(models.Idea).where(
                models.Idea.plan_date >= since,
                models.Idea.setup.is_not(None),
                models.Idea.outcome.in_(sorted(outcomes.RESOLVED)),
            )
        )
    )
    recent_runs = {
        run.id: run.regime
        for run in session.scalars(
            select(models.Run).where(models.Run.id.in_({i.run_id for i in recent} or {-1}))
        )
    }
    groups: dict[tuple[str, str], list[models.Idea]] = defaultdict(list)
    for idea in recent:
        groups[(idea.setup, recent_runs.get(idea.run_id) or "?")].append(idea)
    stats = [
        {
            "setup": setup,
            "regimen": regime,
            "casos": len(group),
            "pct_objetivo_antes_que_stop": round(
                100 * sum(1 for i in group if i.outcome == outcomes.TARGET) / len(group), 1
            ),
            "r_promedio": round(
                sum(i.outcome_r for i in group if i.outcome_r is not None)
                / max(1, sum(1 for i in group if i.outcome_r is not None)),
                2,
            ),
        }
        for (setup, regime), group in sorted(groups.items())
    ]
    start = clock.market_time(day, time(0, 0))
    errors = [row.message for row in states.open_incidents(session)]
    errors += [
        f"falló {row.component.removeprefix('job/')}"
        for row in session.scalars(
            select(models.SystemStatus).where(
                models.SystemStatus.component.startswith("job/"),
                models.SystemStatus.status == "error",
                models.SystemStatus.updated_at >= start,
            )
        )
    ]
    existing = [
        {
            "id": lesson.id,
            "estado": lesson.status,
            "enunciado": lesson.statement,
            "ambito": lesson.scope,
            "prueba": lesson.test,
        }
        for lesson in session.scalars(select(models.Lesson).order_by(models.Lesson.id))
    ]
    text = [
        f"# Resumen del día · {day.isoformat()}",
        "",
        "## Operaciones cerradas hoy (reales y sombras)",
        _json(
            [
                {
                    "ticker": t.ticker,
                    "tipo": "sombra" if t.is_shadow else "real",
                    "setup": t.setup,
                    "regimen": t.regime,
                    "r": round(t.r_multiple, 2),
                    "motivo": t.reason,
                }
                for t in trades
            ]
        ),  # fmt: skip
        "",
        "## Ideas que se decidieron hoy",
        _json(
            [
                {
                    "ticker": i.ticker,
                    "veredicto": i.verdict,
                    "setup": i.setup,
                    "regimen": runs.get(i.run_id),
                    "resultado": i.outcome,
                    "r": i.outcome_r,
                    "mejor_r": i.outcome_best_r,
                    "probabilidad_ia": i.prob_raw,
                    "motivo": i.reason,
                }
                for i in decided
            ]
        ),  # fmt: skip
        "",
        f"## Estadísticas de los últimos {STATS_WINDOW_DAYS} días por setup y régimen",
        _json(stats),
        "",
        "## Oportunidades perdidas (NO HOY que llegaron a +2R)",
        _json(
            outcomes.missed_opportunities(session, since=day - timedelta(days=MISSED_WINDOW_DAYS))
        ),
        "",
        "## Errores del día",
        _json(errors),
        "",
        "## Lecciones e hipótesis que ya existen (no las repitas)",
        _json(existing),
    ]
    return "\n".join(text) + "\n"


def run_nightly(
    engine: Engine, config: AppConfig, *, gateway: AIGateway | None = None, day: date | None = None
) -> NightlyReport:
    day = day or clock.market_date(clock.now())
    report = NightlyReport(day)
    with states.guarded_session(engine) as session:
        report.outcomes = outcomes.update_outcomes(session, config)
        session.flush()
        model = calibration.train(session)
        points = calibration.samples(session)
        report.brier, report.samples, report.calibration = (
            calibration.brier(points), len(points), model.method,
        )  # fmt: skip
        row = session.get(models.MetricsDaily, day) or models.MetricsDaily(day=day)
        row.brier = report.brier
        session.add(row)
        summary = day_summary(session, day)
    if gateway is not None:
        result = gateway.call(
            TASK_LESSONS, summary, fingerprint=hashlib.sha256(summary.encode()).hexdigest()
        )
        if result.ok:
            with states.guarded_session(engine) as session:
                report.proposed, report.skipped = lessons.register(
                    session, config, result.output.get("hipotesis", [])
                )
        else:
            report.ai_note = result.note
    with states.guarded_session(engine) as session:
        report.review = lessons.evaluate(session, config)
        report.missed = outcomes.missed_opportunities(
            session, since=day - timedelta(days=MISSED_WINDOW_DAYS)
        )
    return report


def weekly_summary(engine: Engine, config: AppConfig, *, day: date | None = None) -> str:
    """The week in a few lines: capital against SPY, trades, calibration and lessons.
    The calibration is trained again here, once a week."""
    day = day or clock.market_date(clock.now())
    monday = day - timedelta(days=day.weekday())
    with states.guarded_session(engine) as session:
        model = calibration.train(session, force=True)
        points = calibration.samples(session)
        rows = list(session.scalars(select(models.MetricsDaily).order_by(models.MetricsDaily.day)))
        before = [r for r in rows if r.day < monday and r.equity_real]
        during = [r for r in rows if monday <= r.day <= day and r.equity_real]
        week_trades = [
            t for t in metrics.closed_trades(session)
            if monday <= clock.market_date(t.closed_at) <= day
        ]  # fmt: skip
        active = session.scalars(
            select(models.Lesson).where(models.Lesson.status == "active")
        ).all()
        testing = session.scalars(
            select(models.Lesson).where(models.Lesson.status == "hypothesis")
        ).all()
        brake = session.get(models.SystemStatus, "brake/week")
    lines = [f"Resumen semanal · semana del {monday.isoformat()} al {day.isoformat()}"]
    if before and during:
        start, end = before[-1], during[-1]
        mine = (end.equity_real / start.equity_real - 1) * 100
        lines.append(f"Tu cuenta: {mine:+.2f}%.")
        if start.spy_close and end.spy_close:
            spy = (end.spy_close / start.spy_close - 1) * 100
            lines.append(f"SPY: {spy:+.2f}% · diferencia {mine - spy:+.2f} puntos.")
    else:
        lines.append("Todavía no hay cierres suficientes para comparar la semana con SPY.")
    real = [t for t in week_trades if not t.is_shadow]
    shadow = [t for t in week_trades if t.is_shadow]
    for label, group in (("Operaciones reales", real), ("Sombras", shadow)):
        if group:
            stats = metrics.trade_stats(group)
            lines.append(
                f"{label}: {stats.count} cerradas, {stats.wins} ganadoras, promedio "
                f"{stats.expectancy_r:+.2f}R."
            )
    brier = calibration.brier(points)
    method = "isotónica" if model.method == "isotonic" else "p encogida hacia 50%"
    lines.append(
        f"Calibración re-entrenada ({method}, {len(points)} resultados)"
        + (f", Brier {brier:.3f}." if brier is not None else ".")
    )
    lines.append(f"Lecciones en vigor: {len(active)} · hipótesis a prueba: {len(testing)}.")
    if brake is not None and brake.status == "ACTIVO":
        lines.append(
            "El freno semanal está activo: con este resumen leído, puedes reactivar las compras "
            "desde el dashboard."
        )
    with session_scope(engine) as session:
        lines.append(gate.evaluate(session, day).summary_line() + " Detalle en Rendimiento.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    from core import settings
    from core.logging import configure_logging
    from db.session import make_engine
    from engine import runtime_config
    from engine.ai_analyst import build_gateway, runs_dir
    from engine.ai_client import SimulatedAI
    from engine.ai_gateway import MemoryLedger

    parser = argparse.ArgumentParser(
        prog="python -m learning.nightly",
        description="Revisión nocturna (resultados, calibración y lecciones) o resumen semanal.",
    )
    parser.add_argument("run", choices=("nightly", "weekly"), nargs="?", default="nightly")
    parser.add_argument(
        "--ai",
        choices=("none", "simulated", "real"),
        default="real",
        help="quién propone hipótesis (por defecto, la IA real; gasta una consulta)",
    )
    parser.add_argument(
        "--date", type=date.fromisoformat, default=None, metavar="AAAA-MM-DD",
        help="día de la revisión (por defecto, hoy)",
    )  # fmt: skip
    args = parser.parse_args(argv)
    configure_logging(
        "WARNING", secret_values=settings.get_secrets().secret_values(), stream=sys.stderr
    )
    engine = make_engine()
    config = runtime_config.current(engine)
    if args.run == "weekly":
        print(weekly_summary(engine, config, day=args.date))
        return 0
    gateway = None
    if args.ai == "simulated":
        gateway = build_gateway(config, client=SimulatedAI(), ledger=MemoryLedger())
    elif args.ai == "real" and config.ai.enabled:
        gateway = build_gateway(config, engine=engine, dossier_dir=runs_dir() / "dossiers")
    print(run_nightly(engine, config, gateway=gateway, day=args.date).text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
