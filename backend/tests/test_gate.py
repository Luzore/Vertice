"""The gate to use real money after the paper period (ROADMAP section 17, phase 9)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from core import clock, settings
from db import models
from db.session import session_scope
from engine import metrics, plan_store
from learning import calibration, gate
from learning.calibration import Sample
from tests.conftest import SHIPPED_CONFIG, logged_in_client
from tests.test_screener_plan import DAY, candidate, plan_for

CONFIG = settings.load_config(SHIPPED_CONFIG)
START = DAY  # the first plan: 2026-11-10
TODAY = START + timedelta(days=35)


def trade(r: float, *, shadow: bool = True, n: int = 0) -> metrics.ClosedTrade:
    moment = datetime(2026, 11, 12, 20, 0, tzinfo=UTC)
    return metrics.ClosedTrade(
        position_id=n, idea_id=n, ticker=f"T{n:02d}", is_shadow=shadow, setup="RUPTURA",
        regime="ALCISTA", opened_at=moment, closed_at=moment, shares=10, entry=50.0,
        exit_avg=50.0 + r, net_usd=10 * r, r_multiple=r, costs_r=0.05, reason="objetivo",
    )  # fmt: skip


def results(count: int, mean: float) -> list[metrics.ClosedTrade]:
    """``count`` trades that alternate +1.5R and -1R around ``mean``."""
    spread = [1.5, -1.0]
    base = [spread[i % 2] for i in range(count)]
    shift = mean - sum(base) / count
    return [trade(r + shift, shadow=i % 5 != 0, n=i) for i, r in enumerate(base)]


def samples(brier_target: float, count: int = 60) -> list[Sample]:
    """Ideas whose Brier is exactly ``brier_target`` (all said p, all missed)."""
    p = brier_target**0.5
    return [Sample(p, False) for _ in range(count)]


@pytest.fixture
def paper(engine, monkeypatch):
    """Five weeks of paper: a first plan, a system curve that beats SPY with a small
    fall, 60 closed ideas at +0.20R and an AI with a Brier of 0.20. Each test spoils
    one thing."""
    with session_scope(engine) as session:
        plan_store.save_plan(session, plan_for([candidate("BUY", 85.0)]))
    state = {"trades": results(60, 0.20), "samples": samples(0.20)}
    monkeypatch.setattr(metrics, "closed_trades", lambda session: state["trades"])
    monkeypatch.setattr(calibration, "samples", lambda session: state["samples"])
    curve(engine, system=[5000, 5100, 4900, 5300], spy=[600, 603, 597, 606])
    return state


def curve(engine, *, system: list[float], spy: list[float | None], real=None) -> None:
    days = [START + timedelta(days=7 * n) for n in range(len(system))]
    real = real or [5000.0] * len(system)
    with session_scope(engine) as session:
        session.query(models.MetricsDaily).delete()
        for day, s, p, r in zip(days, system, spy, real, strict=True):
            session.add(models.MetricsDaily(day=day, equity_real=r, equity_system=s, spy_close=p))


def incident(engine, *, at: datetime, open_: bool, name: str = "incident/idea/1") -> None:
    with session_scope(engine) as session:
        session.add(
            models.SystemStatus(
                component=name, status="PRECAUCION" if open_ else "resuelto",
                message="transición inválida", updated_at=at,
            )
        )  # fmt: skip


def evaluate(engine, today: date = TODAY) -> gate.Gate:
    with session_scope(engine) as session:
        return gate.evaluate(session, today)


def criterion(result: gate.Gate, key: str) -> gate.Criterion:
    return next(c for c in result.criteria if c.key == key)


# --- the whole gate ----------------------------------------------------------------------------


def test_without_any_plan_the_gate_is_closed_and_says_why(engine):
    result = evaluate(engine)

    assert not result.passed and result.met == 0 and len(result.criteria) == 7
    assert {c.value for c in result.criteria} == {"todavía no hay ningún Plan del día"}
    assert result.summary_line() == "Puerta para dinero real: cerrada (0 de 7 criterios)."
    assert result.verdict == (
        "Todavía no: se cumplen 0 de 7 criterios. Falta: periodo en papel, ideas cerradas "
        "(reales + sombras), expectativa después de costos, caída máxima, Brier de la IA, "
        "sin incidentes de estado sin resolver, reporte honesto contra SPY. Sigue en papel."
    )


def test_the_gate_opens_only_when_every_criterion_holds(engine, paper):
    result = evaluate(engine)

    assert result.passed, result.text()
    assert result.start == START
    values = {c.key: c.value for c in result.criteria}
    assert values == {
        "period": "35 días, 25 de mercado (desde el 2026-11-10)",
        "closed": "60 (12 reales, 48 sombras)",
        "expectancy": "+0.20R",
        "drawdown": "3.92% (sistema 3.92%, cuenta real 0.00%)",
        "brier": "0.200 en 60 ideas",
        "incidents": "35 días sin incidentes (desde el 2026-11-10)",
        "spy": "sistema +6.00% · SPY +1.00%",
    }
    assert result.verdict == (
        "La puerta está abierta: se cumplen los 7 criterios. Si decides usar dinero real, "
        "empieza con un capital pequeño."
    )


@pytest.mark.parametrize(
    ("key", "spoil"),
    [
        ("period", lambda engine, state: {"today": START + timedelta(days=27)}),
        ("closed", lambda engine, state: state.update(trades=results(49, 0.20))),
        ("expectancy", lambda engine, state: state.update(trades=results(60, 0.09))),
        ("drawdown", lambda engine, state: curve(engine, system=[5000, 5000, 4500, 5300],
                                                 spy=[600, 603, 597, 606])),
        ("drawdown", lambda engine, state: curve(engine, system=[5000, 5100, 5200, 5300],
                                                 spy=[600, 603, 597, 606],
                                                 real=[5000, 5000, 4400, 4500])),
        ("brier", lambda engine, state: state.update(samples=samples(0.25))),  # always 50%
        ("brier", lambda engine, state: state.update(samples=[])),
        ("incidents", lambda engine, state: incident(
            engine, at=datetime(2026, 12, 2, 15, tzinfo=UTC), open_=False)),
        ("incidents", lambda engine, state: incident(
            engine, at=datetime(2026, 11, 11, 15, tzinfo=UTC), open_=True)),
        ("spy", lambda engine, state: curve(engine, system=[5000, 5100, 4900, 5300],
                                            spy=[None, None, None, None])),
    ],
)  # fmt: skip
def test_one_criterion_missing_keeps_the_gate_closed(engine, paper, key, spoil):
    changed = spoil(engine, paper)
    today = changed["today"] if isinstance(changed, dict) else TODAY

    result = evaluate(engine, today)

    assert not result.passed
    assert [c.key for c in result.criteria if not c.passed] == [key]
    assert result.verdict.startswith("Todavía no: se cumplen 6 de 7 criterios. Falta: ")
    assert result.verdict.endswith("Sigue en papel.")


def test_the_thresholds_are_the_roadmaps_and_not_settings():
    assert (gate.PAPER_DAYS, gate.MIN_CLOSED, gate.MIN_EXPECTANCY_R) == (28, 50, 0.10)
    assert (gate.MAX_DRAWDOWN_PCT, gate.MAX_BRIER, gate.CLEAN_DAYS) == (10.0, 0.24, 14)
    assert "gate" not in CONFIG.model_dump() and "gate" not in CONFIG.ops.model_dump()


def test_an_incident_resolved_more_than_two_weeks_ago_does_not_count(engine, paper):
    incident(engine, at=datetime(2026, 11, 20, 15, tzinfo=UTC), open_=False)

    result = evaluate(engine)

    assert criterion(result, "incidents").passed
    assert criterion(result, "incidents").value == "25 días sin incidentes (desde el 2026-11-20)"


# --- the honest report -------------------------------------------------------------------------


def test_the_report_says_when_spy_did_better_and_when_it_may_be_luck(engine, paper):
    curve(engine, system=[5000, 5050, 4990, 5050], spy=[600, 610, 615, 624])
    paper["trades"] = [trade(r, n=i) for i, r in enumerate([2.0, -1.0] * 30)]  # +0.50R, wide

    result = evaluate(engine)

    assert criterion(result, "spy").passed  # the report exists; it does not have to win
    assert criterion(result, "spy").note == (
        "SPY rindió más en el mismo periodo: el sistema todavía no demuestra ventaja."
    )
    assert result.report[:3] == [
        "Periodo: del 2026-11-10 al 2026-12-15.",
        "El sistema (reales + sombras) rindió +1.00%; SPY, +4.00% en los mismos días "
        "(-3.00 puntos).",
        "Comprar SPY y no hacer nada habría rendido más. Con estos números el sistema no tiene "
        "ventaja demostrada.",
    ]
    assert "60 ideas cerradas (0 reales): acierto 50%, expectativa +0.50R después de costos." in (
        result.report
    )
    # 1.96 x 1.5126 / sqrt(60) = 0.383: from +0.12R to +0.88R.
    assert (
        "Con 60 operaciones el margen es grande: la expectativa real podría estar entre +0.12R "
        "y +0.88R." in result.report
    )


def test_a_mean_whose_interval_reaches_zero_is_called_possible_luck(engine, paper):
    paper["trades"] = results(60, 0.15)

    result = evaluate(engine)

    low, high = gate.expectancy_interval([t.r_multiple for t in paper["trades"]])
    assert low < 0 < high
    assert (
        "Ese rango incluye cero o menos: no se puede descartar que el resultado sea suerte."
        in result.report
    )
    assert criterion(result, "expectancy").note.startswith("Intervalo aproximado de 95%: ")


def test_the_report_text_lists_every_criterion(engine, paper):
    text = evaluate(engine).text()

    assert text.startswith("Puerta para usar dinero real (todas deben cumplirse)")
    assert "[SÍ] Ideas cerradas (reales + sombras): 60 (12 reales, 48 sombras) (necesita ≥ 50)" in (
        text
    )
    assert "Reporte honesto contra SPY" in text
    assert "$" not in text  # nothing that gives away the size of the account


# --- where it shows up -------------------------------------------------------------------------


def test_the_gate_through_the_api(engine, db_url, monkeypatch):
    with logged_in_client(monkeypatch, db_url) as client:
        body = client.get("/api/gate").json()
        client.post("/api/logout")
        assert client.get("/api/gate").status_code == 401

    assert body["open"] is False and body["total"] == 7 and body["start"] is None
    assert [c["key"] for c in body["criteria"]] == [
        "period", "closed", "expectancy", "drawdown", "brier", "incidents", "spy",
    ]  # fmt: skip


def test_the_gate_from_the_command_line(engine, db_url, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", db_url)

    with clock.simulated(datetime(2026, 12, 6, 17, tzinfo=UTC)):
        assert gate.main() == 0

    out = capsys.readouterr().out
    assert out.startswith("Puerta para usar dinero real (todas deben cumplirse)")
    assert "Todavía no: se cumplen 0 de 7 criterios." in out
