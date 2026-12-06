"""The gate to use real money (ROADMAP section 17, phase 9).

After at least four weeks following the ideas without real money, every one of these
must hold before risking a dollar:

* ≥ 50 closed ideas between real ones and shadows;
* expectancy ≥ +0.10R after costs;
* maximum drawdown < 10% (the worse of the real account and the system);
* Brier < 0.24 (the probability the AI gave);
* two weeks without unresolved state incidents;
* an honest report against SPY.

Even then: start with a small capital. The thresholds live here and not in
``config.yaml`` on purpose: they are not settings to relax when the numbers disappoint.

    python -m learning.gate      # the checklist and the report, in Spanish
"""

from __future__ import annotations

import math
import statistics
import sys
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core import clock, market_calendar
from db import models
from engine import metrics, states
from learning import calibration

PAPER_DAYS = 28  # four weeks
MIN_CLOSED = 50
MIN_EXPECTANCY_R = 0.10
MAX_DRAWDOWN_PCT = 10.0
MAX_BRIER = 0.24
CLEAN_DAYS = 14  # two weeks
ALWAYS_50 = 0.25  # the Brier of saying 50% every time


@dataclass(frozen=True)
class Criterion:
    key: str
    label: str
    needed: str
    value: str
    passed: bool
    note: str = ""

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "needed": self.needed,
            "value": self.value,
            "passed": self.passed,
            "note": self.note,
        }


def _in_sentence(label: str) -> str:
    """A label inside a sentence: "Caída máxima" -> "caída máxima". Names and acronyms
    keep their capitals ("Brier de la IA", "contra SPY")."""
    if label.split(" ", 1)[0] in {"Brier"}:
        return label
    return label[:1].lower() + label[1:]


@dataclass(frozen=True)
class Gate:
    as_of: date
    start: date | None
    criteria: list[Criterion]
    report: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.criteria)

    @property
    def met(self) -> int:
        return sum(c.passed for c in self.criteria)

    @property
    def verdict(self) -> str:
        total = len(self.criteria)
        if self.passed:
            return (
                f"La puerta está abierta: se cumplen los {total} criterios. Si decides usar "
                "dinero real, empieza con un capital pequeño."
            )
        missing = ", ".join(_in_sentence(c.label) for c in self.criteria if not c.passed)
        return (
            f"Todavía no: se cumplen {self.met} de {total} criterios. Falta: {missing}. "
            "Sigue en papel."
        )

    def summary_line(self) -> str:
        state = "abierta" if self.passed else "cerrada"
        return f"Puerta para dinero real: {state} ({self.met} de {len(self.criteria)} criterios)."

    def as_dict(self) -> dict:
        return {
            "as_of": self.as_of.isoformat(),
            "start": self.start.isoformat() if self.start else None,
            "open": self.passed,
            "met": self.met,
            "total": len(self.criteria),
            "verdict": self.verdict,
            "criteria": [c.as_dict() for c in self.criteria],
            "report": self.report,
        }

    def text(self) -> str:
        lines = ["Puerta para usar dinero real (todas deben cumplirse)"]
        for c in self.criteria:
            mark = "SÍ" if c.passed else "NO"
            lines.append(f"[{mark}] {c.label}: {c.value} (necesita {c.needed})")
            if c.note:
                lines.append(f"      {c.note}")
        lines += ["", self.verdict, "", "Reporte honesto contra SPY", *self.report]
        return "\n".join(lines)


# --- the pieces ----------------------------------------------------------------------------------


def paper_start(session: Session) -> date | None:
    """The paper period starts with the first Plan del día in the database."""
    return session.scalar(select(func.min(models.Idea.plan_date)))


@dataclass(frozen=True)
class Curves:
    first: date | None
    last: date | None
    real_pct: float | None
    system_pct: float | None
    spy_pct: float | None
    real_drawdown: float | None
    system_drawdown: float | None


def curves(session: Session, start: date, end: date) -> Curves:
    """Returns and drawdowns of the real account, the system and SPY over the period."""
    rows = list(
        session.scalars(
            select(models.MetricsDaily)
            .where(models.MetricsDaily.day >= start, models.MetricsDaily.day <= end)
            .order_by(models.MetricsDaily.day)
        )
    )

    def line(name: str) -> list[float]:
        return [v for v in (getattr(r, name) for r in rows) if v is not None and v > 0]

    def change(values: list[float]) -> float | None:
        return (values[-1] / values[0] - 1) * 100 if len(values) >= 2 else None

    def fall(values: list[float]) -> float | None:
        return metrics.max_drawdown_pct(values) if values else None

    real, system, spy = line("equity_real"), line("equity_system"), line("spy_close")
    return Curves(
        first=rows[0].day if rows else None,
        last=rows[-1].day if rows else None,
        real_pct=change(real),
        system_pct=change(system),
        spy_pct=change(spy),
        real_drawdown=fall(real),
        system_drawdown=fall(system),
    )


def expectancy_interval(results: list[float]) -> tuple[float, float] | None:
    """An approximate 95% interval of the mean R: the honest size of the uncertainty."""
    if len(results) < 2:
        return None
    mean = statistics.fmean(results)
    margin = 1.96 * statistics.stdev(results) / math.sqrt(len(results))
    return mean - margin, mean + margin


def clean_since(session: Session, start: date) -> tuple[int, date]:
    """Open incidents now, and since when there has been none (open or resolved)."""
    rows = session.scalars(
        select(models.SystemStatus).where(
            models.SystemStatus.component.startswith(states.INCIDENT_PREFIX)
        )
    ).all()
    still_open = sum(row.status == states.CAUTION for row in rows)
    last = max((clock.market_date(row.updated_at) for row in rows), default=None)
    return still_open, max(start, last) if last is not None else start


def _pct(value: float | None) -> str:
    return f"{value:+.2f}%" if value is not None else "sin datos"


# --- the gate ------------------------------------------------------------------------------------


def evaluate(session: Session, today: date | None = None) -> Gate:
    today = today or clock.market_date(clock.now())
    start = paper_start(session)
    if start is None:
        nothing = "todavía no hay ningún Plan del día"
        labels = [
            ("period", "Periodo en papel", "≥ 4 semanas"),
            ("closed", "Ideas cerradas (reales + sombras)", f"≥ {MIN_CLOSED}"),
            ("expectancy", "Expectativa después de costos", f"≥ +{MIN_EXPECTANCY_R:.2f}R"),
            ("drawdown", "Caída máxima", f"< {MAX_DRAWDOWN_PCT:.0f}%"),
            ("brier", "Brier de la IA", f"< {MAX_BRIER:.2f}"),
            ("incidents", "Sin incidentes de estado sin resolver", "2 semanas"),
            ("spy", "Reporte honesto contra SPY", "con datos del periodo"),
        ]
        return Gate(
            today,
            None,
            [Criterion(key, label, needed, nothing, False) for key, label, needed in labels],
            ["Sin datos todavía: el periodo en papel empieza con el primer Plan del día."],
        )

    criteria: list[Criterion] = []
    days = (today - start).days
    sessions = market_calendar.count_trading_days(start, today) if today >= start else 0
    criteria.append(
        Criterion(
            "period", "Periodo en papel", "≥ 4 semanas",
            f"{days} días, {sessions} de mercado (desde el {start.isoformat()})",
            days >= PAPER_DAYS,
        )
    )  # fmt: skip

    trades = metrics.closed_trades(session)
    real = [t for t in trades if not t.is_shadow]
    stats = metrics.trade_stats(trades)
    criteria.append(
        Criterion(
            "closed", "Ideas cerradas (reales + sombras)", f"≥ {MIN_CLOSED}",
            f"{stats.count} ({len(real)} reales, {stats.count - len(real)} sombras)",
            stats.count >= MIN_CLOSED,
        )
    )  # fmt: skip

    results = [t.r_multiple for t in trades]
    interval = expectancy_interval(results)
    expectancy = stats.expectancy_r
    criteria.append(
        Criterion(
            "expectancy",
            "Expectativa después de costos",
            f"≥ +{MIN_EXPECTANCY_R:.2f}R",
            f"{expectancy:+.2f}R" if expectancy is not None else "sin operaciones cerradas",
            expectancy is not None and expectancy >= MIN_EXPECTANCY_R,
            (
                f"Intervalo aproximado de 95%: {interval[0]:+.2f}R a {interval[1]:+.2f}R."
                if interval is not None
                else ""
            ),
        )
    )

    seen = curves(session, start, today)
    falls = [v for v in (seen.real_drawdown, seen.system_drawdown) if v is not None]
    worst = max(falls) if falls else None
    criteria.append(
        Criterion(
            "drawdown",
            "Caída máxima",
            f"< {MAX_DRAWDOWN_PCT:.0f}%",
            (
                f"{worst:.2f}% (sistema {seen.system_drawdown or 0:.2f}%, "
                f"cuenta real {seen.real_drawdown or 0:.2f}%)"
                if worst is not None
                else "sin cierres registrados"
            ),
            worst is not None and worst < MAX_DRAWDOWN_PCT,
            "Se toma la peor entre tu cuenta real y el sistema (reales + sombras).",
        )
    )

    points = calibration.samples(session)
    brier = calibration.brier(points)
    criteria.append(
        Criterion(
            "brier",
            "Brier de la IA",
            f"< {MAX_BRIER:.2f}",
            f"{brier:.3f} en {len(points)} ideas"
            if brier is not None
            else "sin ideas con resultado",
            brier is not None and brier < MAX_BRIER,
            f"Decir siempre 50% da {ALWAYS_50:.3f}; más bajo es mejor.",
        )
    )

    still_open, since = clean_since(session, start)
    clean_days = (today - since).days
    criteria.append(
        Criterion(
            "incidents",
            "Sin incidentes de estado sin resolver",
            "2 semanas",
            (
                f"{still_open} sin resolver"
                if still_open
                else f"{clean_days} días sin incidentes (desde el {since.isoformat()})"
            ),
            still_open == 0 and clean_days >= CLEAN_DAYS,
        )
    )

    report = honest_report(start, today, seen, stats, interval, brier, len(points), len(real))
    ready = seen.system_pct is not None and seen.spy_pct is not None
    behind = ready and seen.system_pct < seen.spy_pct
    criteria.append(
        Criterion(
            "spy",
            "Reporte honesto contra SPY",
            "con datos del periodo",
            (
                f"sistema {_pct(seen.system_pct)} · SPY {_pct(seen.spy_pct)}"
                if ready
                else "faltan cierres con SPY"
            ),
            ready,
            (
                "SPY rindió más en el mismo periodo: el sistema todavía no demuestra ventaja."
                if behind
                else ""
            ),
        )
    )
    return Gate(today, start, criteria, report)


def honest_report(
    start: date,
    today: date,
    seen: Curves,
    stats: metrics.TradeStats,
    interval: tuple[float, float] | None,
    brier: float | None,
    brier_count: int,
    real_count: int,
) -> list[str]:
    """What the numbers say and what they do not, in plain words."""
    lines = [f"Periodo: del {start.isoformat()} al {today.isoformat()}."]
    if seen.system_pct is not None and seen.spy_pct is not None:
        gap = seen.system_pct - seen.spy_pct
        lines.append(
            f"El sistema (reales + sombras) rindió {_pct(seen.system_pct)}; SPY, "
            f"{_pct(seen.spy_pct)} en los mismos días ({gap:+.2f} puntos)."
        )
        if gap < 0:
            lines.append(
                "Comprar SPY y no hacer nada habría rendido más. Con estos números el sistema no "
                "tiene ventaja demostrada."
            )
        if seen.real_pct is not None:
            lines.append(f"Tu cuenta real: {_pct(seen.real_pct)}.")
    else:
        lines.append("Todavía no hay cierres suficientes para comparar con SPY.")
    if stats.count:
        lines.append(
            f"{stats.count} ideas cerradas ({real_count} reales): acierto "
            f"{stats.win_rate_pct:.0f}%, expectativa {stats.expectancy_r:+.2f}R después de costos."
        )
        if interval is not None:
            lines.append(
                f"Con {stats.count} operaciones el margen es grande: la expectativa real podría "
                f"estar entre {interval[0]:+.2f}R y {interval[1]:+.2f}R."
            )
            if interval[0] <= 0:
                lines.append(
                    "Ese rango incluye cero o menos: no se puede descartar que el resultado sea "
                    "suerte."
                )
    if brier is not None:
        better = "mejor" if brier < ALWAYS_50 else "peor"
        lines.append(
            f"Brier de la IA: {brier:.3f} en {brier_count} ideas ({better} que decir siempre "
            f"50%: {ALWAYS_50:.3f})."
        )
    lines.append(
        "Las sombras se miden con barras diarias: si un día tocó el stop y el objetivo, cuenta "
        "el stop. Un periodo corto no dice cómo se porta el sistema en otro régimen de mercado."
    )
    return lines


def main(argv: list[str] | None = None) -> int:
    from core import settings
    from core.logging import configure_logging
    from db.session import make_engine, session_scope

    configure_logging(
        "WARNING", secret_values=settings.get_secrets().secret_values(), stream=sys.stderr
    )
    engine = make_engine()
    with session_scope(engine) as session:
        print(evaluate(session).text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
