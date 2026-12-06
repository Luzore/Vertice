"""Learning and metrics (ROADMAP section 13): outcomes of the ideas, calibration of the
AI, the lifecycle of the lessons and the nightly review."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from core import clock, market_calendar, settings
from db import models
from db.session import session_scope
from engine import daily, exits, metrics, plan_store
from engine.ai_analyst import Analyst, simulated_analyst
from engine.ai_client import TASK_ANALYST, TASK_LESSONS, SimulatedAI
from engine.dossier import LessonNote, extract_json_blocks
from engine.recommender import build_plan
from learning import calibration, lessons, nightly, outcomes
from learning.calibration import Sample
from tests.conftest import SHIPPED_CONFIG
from tests.test_ai_analyst import gateway
from tests.test_screener_plan import AS_OF, DAY, candidate, plan_for, state_and_indicators

CONFIG = settings.load_config(SHIPPED_CONFIG)


def bar(day: date, o: float, h: float, low: float, c: float) -> exits.Bar:
    return exits.Bar(day, o, h, low, c)


def sessions(start: date, count: int) -> list[date]:
    """``count`` trading days from ``start`` (included when it is one)."""
    first = (
        start if market_calendar.is_trading_day(start) else market_calendar.next_trading_day(start)
    )
    return [first] + [market_calendar.add_trading_days(first, n) for n in range(1, count)]


# --- Wilson ------------------------------------------------------------------------------------


def test_confidence_is_the_wilson_lower_bound_and_20_cases_need_17_hits():
    assert lessons.wilson_lower(17, 20) == pytest.approx(0.6396, abs=1e-4)
    assert lessons.wilson_lower(16, 20) == pytest.approx(0.5840, abs=1e-4)
    assert lessons.wilson_lower(17, 20) >= 0.60 > lessons.wilson_lower(16, 20)
    assert lessons.wilson_lower(0, 0) == 0.0
    assert lessons.wilson_upper(3, 20) < 0.5 < lessons.wilson_upper(6, 20)


# --- outcomes ----------------------------------------------------------------------------------


D = sessions(date(2026, 11, 2), 12)


def follow(
    *bars: exits.Bar, entry: float = 50.0, stop: float = 48.0, targets=(54.0, 56.0), horizon=10
):
    return outcomes.evaluate(
        entry_price=entry, entry_day=D[0], stop=stop, targets=list(targets), horizon_days=horizon,
        bars=list(bars), config=CONFIG, atr=1.0,
    )  # fmt: skip


def test_outcome_target_before_stop():
    outcome = follow(bar(D[0], 50, 50.5, 49.5, 50.2), bar(D[1], 50.2, 52, 49.8, 51.5),
                     bar(D[2], 51.5, 54.2, 51, 54))  # fmt: skip

    assert (outcome.status, outcome.hit, outcome.resolved_day) == ("target", True, D[2])
    assert outcome.best_r == pytest.approx((54.2 - 50) / 2)


def test_outcome_stop_first_and_a_day_that_touched_both_counts_as_stop():
    plain = follow(bar(D[0], 50, 50.5, 49.5, 50), bar(D[1], 49.8, 50, 47.9, 48.1))
    both = follow(bar(D[0], 50, 50.5, 49.5, 50), bar(D[1], 50, 54.5, 47.5, 52))

    assert (plain.status, plain.hit) == ("stop", False)
    assert plain.net_r < -1  # the stop plus costs
    assert (both.status, both.hit, both.resolved_day) == ("stop", False, D[1])


def test_on_the_entry_day_only_the_stop_counts():
    target_on_entry_day = follow(bar(D[0], 50, 55, 49.5, 50))
    stop_on_entry_day = follow(bar(D[0], 50, 50.5, 47.5, 48))

    assert target_on_entry_day.status == "open"
    assert stop_on_entry_day.status == "stop"


def test_outcome_expires_after_the_horizon_and_stays_open_before():
    flat = [bar(day, 50, 50.6, 49.6, 50.1) for day in D[:4]]

    assert follow(*flat[:3], horizon=3).status == "open"
    expired = follow(*flat, horizon=3)
    assert (expired.status, expired.hit, expired.resolved_day) == ("expired", False, D[3])


def test_outcome_result_in_r_follows_the_exit_rules():
    # Target 1 at 54 (+2R) sells half and moves the stop to the entry; target 2 at 56 sells
    # the rest (+3R): +2.5R before costs.
    outcome = follow(bar(D[0], 50, 50.5, 49.5, 50), bar(D[1], 50, 54.5, 49.8, 54),
                     bar(D[2], 54, 56.5, 53.5, 56))  # fmt: skip

    # By hand, 100 shares and a risk of $2 a share: each fill costs 0.25% of commission plus
    # 16% VAT on it plus 0.05% of slippage, i.e. 0.34% of its value.
    costs = 0.0034 * (100 * 50 + 50 * 54 + 50 * 56)
    by_hand = (50 * (54 - 50) + 50 * (56 - 50) - costs) / (100 * 2)
    assert by_hand == pytest.approx(2.3215)
    assert (outcome.status, outcome.resolved_day) == ("target", D[1])
    assert outcome.net_r == pytest.approx(by_hand)


@pytest.fixture
def saved(engine) -> dict[str, int]:
    """A plan of 2026-11-10 saved: BUY and TWO to buy, NEAR watched, two rejected."""
    mixed = [candidate("BUY", 85.0), candidate("TWO", 83.0), candidate("NEAR", 65.0),
             candidate("LOW", 40.0), candidate("LOW2", 39.0)]  # fmt: skip
    with session_scope(engine) as session:
        plan_store.save_plan(session, plan_for(mixed))
    with session_scope(engine) as session:
        return {idea.ticker: idea.id for idea in plan_store.todays_ideas(session, DAY)}


def add_bars(engine, ticker: str, rows: list[tuple[date, float, float, float, float]]) -> None:
    with session_scope(engine) as session:
        session.add_all(
            models.BarDaily(ticker=ticker, session_date=day, open=o, high=h, low=low, close=c,
                            volume=1e6, source="test", updated_at=datetime(2026, 11, 1, tzinfo=UTC))
            for day, o, h, low, c in rows
        )  # fmt: skip


def test_outcomes_of_saved_ideas_from_the_bars(engine, saved):
    after = sessions(DAY, 4)
    # BUY fills at the open of 50.10 and reaches the first target (53.40) two days later.
    add_bars(engine, "BUY", [(after[0], 50.1, 50.6, 49.9, 50.4), (after[1], 50.4, 52, 50, 51.8),
                             (after[2], 51.8, 53.6, 51.5, 53.5)])  # fmt: skip
    # TWO never comes back to its zone: no trade.
    add_bars(engine, "TWO", [(after[0], 51.5, 52.5, 50.6, 52)])
    # NEAR (watched) fills and falls to its stop the next day.
    add_bars(engine, "NEAR", [(after[0], 50, 50.4, 49.8, 50.1), (after[1], 49.9, 50, 48.1, 48.2)])

    with (
        clock.simulated(clock.market_time(after[3], time(17, 0))),
        session_scope(engine) as session,
    ):
        counts = outcomes.update_outcomes(session, CONFIG)

    with session_scope(engine) as session:
        ideas = {i.ticker: i for i in plan_store.todays_ideas(session, DAY)}
        assert (ideas["BUY"].outcome, ideas["BUY"].outcome_hit, ideas["BUY"].outcome_day) == (
            "target", True, after[2],
        )  # fmt: skip
        assert ideas["BUY"].outcome_best_r == pytest.approx((53.6 - 50.1) / (50.1 - 48.3), abs=1e-3)
        assert ideas["TWO"].outcome == "not_filled"
        assert (ideas["NEAR"].outcome, ideas["NEAR"].outcome_hit) == ("stop", False)
        assert ideas["NEAR"].outcome_r < -1
    assert counts == {"target": 1, "not_filled": 1, "stop": 1}


def test_outcomes_never_use_a_bar_after_the_clocks_day(engine, saved):
    after = sessions(DAY, 3)
    # The target is reached on the third day; on the second day nobody can know it yet.
    add_bars(engine, "BUY", [(after[0], 50.1, 50.6, 49.9, 50.4), (after[1], 50.4, 52, 50, 51.8),
                             (after[2], 51.8, 53.6, 51.5, 53.5)])  # fmt: skip

    with (
        clock.simulated(clock.market_time(after[1], time(17, 0))),
        session_scope(engine) as session,
    ):
        outcomes.update_outcomes(session, CONFIG)
        assert session.get(models.Idea, saved["BUY"]).outcome == "open"
    with (
        clock.simulated(clock.market_time(after[2], time(17, 0))),
        session_scope(engine) as session,
    ):
        outcomes.update_outcomes(session, CONFIG)
        assert session.get(models.Idea, saved["BUY"]).outcome == "target"


def test_missed_opportunities_are_rejected_ideas_that_reached_two_r(engine, saved):
    with session_scope(engine) as session:
        low = session.get(models.Idea, saved["LOW"])
        low.outcome, low.outcome_best_r, low.reason = "expired", 2.4, "puntaje 40"
        session.get(models.Idea, saved["LOW2"]).outcome_best_r = 1.2
    with session_scope(engine) as session:
        missed = outcomes.missed_opportunities(session, since=DAY)

    assert [(m["ticker"], m["best_r"], m["reason"]) for m in missed] == [("LOW", 2.4, "puntaje 40")]


# --- calibration: Brier and reliability against a calculation by hand -------------------------


def record(engine, saved, rows: dict[str, tuple[float, bool, str]]) -> None:
    """Set the AI's probability, the outcome and the state of saved ideas."""
    with session_scope(engine) as session:
        for ticker, (probability, hit, state) in rows.items():
            idea = session.get(models.Idea, saved[ticker])
            idea.prob_raw, idea.state = probability, state
            idea.outcome, idea.outcome_hit = ("target" if hit else "stop"), hit


def test_brier_matches_a_calculation_by_hand(engine, saved):
    record(engine, saved, {
        "BUY": (0.70, True, "BOUGHT"), "TWO": (0.60, False, "SHADOW"),
        "NEAR": (0.40, False, "SHADOW"), "LOW": (0.55, True, "BOUGHT"),
        "LOW2": (0.90, True, "EXPIRED"),  # neither bought nor shadowed: does not count
    })  # fmt: skip

    with session_scope(engine) as session:
        points = calibration.samples(session)

    by_hand = ((0.70 - 1) ** 2 + (0.60 - 0) ** 2 + (0.40 - 0) ** 2 + (0.55 - 1) ** 2) / 4
    assert by_hand == pytest.approx(0.203125)
    assert calibration.brier(points) == pytest.approx(by_hand)
    assert calibration.brier([Sample(0.5, True), Sample(0.5, False)]) == 0.25  # always 50%


def test_reliability_by_band_matches_a_calculation_by_hand():
    points = [Sample(0.35, False), Sample(0.38, True), Sample(0.42, False), Sample(0.45, True),
              Sample(0.48, True), Sample(0.72, True)]  # fmt: skip

    assert calibration.reliability(points) == [
        {"band": "0.3–0.4", "count": 2, "predicted": 0.365, "observed": 0.5},
        {"band": "0.4–0.5", "count": 3, "predicted": 0.45, "observed": 0.667},
        {"band": "0.7–0.8", "count": 1, "predicted": 0.72, "observed": 1.0},
    ]


def test_before_fifty_results_the_probability_is_shrunk_towards_one_half(engine, saved):
    record(engine, saved, {"BUY": (0.70, True, "BOUGHT")})
    with session_scope(engine) as session:
        model = calibration.train(session)

    assert (model.method, model.samples) == ("shrink", 1)
    assert model(0.70) == pytest.approx(0.60)  # 0.5 + 0.5 x (0.70 - 0.5)
    assert model(0.30) == pytest.approx(0.40)


def test_isotonic_fit_by_hand():
    points = [Sample(0.3, False), Sample(0.4, True), Sample(0.5, False), Sample(0.6, True),
              Sample(0.7, True)]  # fmt: skip

    # 0.3 -> 0; 0.4 and 0.5 are pooled (1 then 0 would go down) -> 0.5 at p 0.45; 0.6, 0.7 -> 1.
    assert calibration.isotonic(points) == [(0.3, 0.0), (0.45, 0.5), (0.6, 1.0), (0.7, 1.0)]
    model = calibration.Model("isotonic", 5, clock.now(), tuple(calibration.isotonic(points)))
    assert model(0.45) == 0.5
    assert model(0.2) == calibration.FLOOR and model(0.9) == calibration.CEILING
    assert model(0.525) == pytest.approx(0.75)


def test_from_fifty_results_the_calibration_is_isotonic_and_retrained_weekly(engine, _fixed_now):
    for block, day in enumerate(sessions(date(2026, 10, 1), 3)):  # 20 ideas a day
        plan = plan_for([candidate(f"T{block}{i:02d}", 90 - i) for i in range(20)])
        plan = replace(plan, plan_date=day, as_of=clock.market_time(day, time(9, 0)))
        with session_scope(engine) as session:
            plan_store.save_plan(session, plan)
    with session_scope(engine) as session:
        for index, idea in enumerate(session.scalars(select(models.Idea))):
            idea.prob_raw, idea.state = 0.4 + (index % 5) * 0.05, "SHADOW"
            idea.outcome_hit = index % 5 >= 2
            idea.outcome = "target" if idea.outcome_hit else "stop"
    with session_scope(engine) as session:
        first = calibration.train(session)
    assert (first.method, first.samples) == ("isotonic", 60)
    assert first(0.40) == calibration.FLOOR and first(0.60) == calibration.CEILING

    _fixed_now.advance(timedelta(days=3))
    with session_scope(engine) as session:
        assert calibration.train(session).trained_at == first.trained_at  # not due yet
    _fixed_now.advance(timedelta(days=4))
    with session_scope(engine) as session:
        assert calibration.train(session).trained_at > first.trained_at  # a week later


@pytest.fixture
def _fixed_now():
    with clock.simulated(AS_OF) as simulated:
        yield simulated


def test_the_plan_sizes_with_the_calibrated_probability(engine):
    state, indicators = state_and_indicators([candidate("BUY", 85.0)])
    ai = SimulatedAI(mutate=lambda output, request: {
        **output,
        "decisiones": [{**d, "prob_objetivo_antes_que_stop": 0.70} for d in output["decisiones"]],
    })  # fmt: skip
    with session_scope(engine) as session:
        model = calibration.train(session)

    plan = build_plan(
        state, indicators, replace_portfolio(), CONFIG, candidates=[candidate("BUY", 85.0)],
        analyst=Analyst(gateway(ai)), calibrate=model,
    )  # fmt: skip

    (idea,) = plan.ideas
    assert (idea.ai.probability, idea.probability) == (0.70, pytest.approx(0.60))


def replace_portfolio():
    from engine.portfolio import Portfolio

    return Portfolio(cash=5000.0)


# --- the capital curve against SPY, by hand ----------------------------------------------------


def test_capital_curve_against_spy_matches_a_calculation_by_hand(engine):
    days = sessions(date(2026, 11, 2), 4)
    with session_scope(engine) as session:
        for day, real, system, spy in zip(days, [5000, 5100, 4950, 5200], [5000, 5050, 5025, 5300],
                                          [600, 606, 594, 612], strict=True):  # fmt: skip
            session.add(
                models.MetricsDaily(day=day, equity_real=real, equity_system=system, spy_close=spy)
            )
    with session_scope(engine) as session:
        series = metrics.equity_series(session)
        from engine import overview

        performance = overview.performance(session)

    assert [p["real"] for p in series] == [100.0, 102.0, 99.0, 104.0]
    assert [p["spy"] for p in series] == [100.0, 101.0, 99.0, 102.0]
    assert [p["system"] for p in series] == [100.0, 101.0, 100.5, 106.0]
    assert performance["return_pct"] == {"real": 4.0, "system": 6.0, "spy": 2.0}
    # Largest fall: from 102 to 99, i.e. 150 / 5,100 = 2.94%.
    assert performance["max_drawdown_pct"] == pytest.approx(2.94, abs=0.01)


# --- lessons: the three tests the roadmap requires ---------------------------------------------


def lesson_row(identifier: str, status: str = "hypothesis", *, scope=None, effect=None, test=None,
               total: int = 0, forward: int = 0, confidence: float = 0.0, proposed=AS_OF) -> models.Lesson:  # fmt: skip
    return models.Lesson(
        id=identifier, kind="pattern", statement=f"hipótesis {identifier}",
        scope=scope if scope is not None else {"setup": "RUPTURA"},
        test=test or {"metric": "hit_target_before_stop", "holds_if": "== true", "min_cases": 20},
        effect=effect or {"type": "dossier_text"}, status=status, cases_total=total,
        cases_forward=forward, confidence=confidence, proposed_at=proposed,
    )  # fmt: skip


def test_required_1_an_active_lesson_with_19_cases_is_refused_by_the_database(engine):
    with (
        pytest.raises(IntegrityError, match="active_requires_evidence"),
        session_scope(engine) as session,
    ):
        session.add(lesson_row("L-001", "active", total=19, forward=19, confidence=0.95))

    with (
        pytest.raises(IntegrityError, match="active_requires_evidence"),
        session_scope(engine) as session,
    ):
        session.add(lesson_row("L-002", "active", total=40, forward=9, confidence=0.95))
    with (
        pytest.raises(IntegrityError, match="active_requires_evidence"),
        session_scope(engine) as session,
    ):
        session.add(lesson_row("L-003", "active", total=40, forward=20, confidence=0.59))
    with session_scope(engine) as session:
        session.add(lesson_row("L-004", "active", total=20, forward=10, confidence=0.60))
        assert session.scalars(select(models.Lesson.id)).all() == ["L-004"]


DAY_2 = date(2026, 11, 11)


def section(dossier: str, title: str) -> str:
    """The text of one numbered section of a dossier."""
    start = dossier.index(title)
    end = dossier.find("\n## ", start + len(title))
    return dossier[start : end if end != -1 else None]


def premarket(engine, ai: SimulatedAI, day: date):
    """The plan of ``day`` on the busy market, with the simulated AI recorded."""
    analyst = Analyst(gateway(ai))
    with clock.simulated(clock.market_time(day, time(9, 0))):
        daily.run_premarket(engine, CONFIG, analyst=analyst)
    call = next(c for c in reversed(ai.calls) if c.task == TASK_ANALYST)
    with session_scope(engine) as session:
        ideas = plan_store.todays_ideas(session, day)
        return call.dossier, {i.ticker: list(i.lessons_applied) for i in ideas}


def test_required_2_a_lesson_in_force_whose_scope_matches_is_in_the_dossier_and_in_the_decision(
    busy,
):
    with session_scope(busy) as session:
        session.add(
            lesson_row(
                "L-001", "active", scope={"setup": "RUPTURA"}, total=25, forward=12, confidence=0.7
            )
        )
        session.add(
            lesson_row(
                "L-002", "active", scope={"setup": "PULLBACK"}, total=25, forward=12, confidence=0.7
            )
        )
        session.add(lesson_row("L-003", "hypothesis", scope={}))  # a hypothesis never counts

    dossier, applied = premarket(busy, SimulatedAI(), DAY_2)

    assert "hipótesis L-001" in dossier
    assert "L-002" not in dossier and "L-003" not in dossier
    (in_force,) = extract_json_blocks(section(dossier, "## 4. Lecciones en vigor"))
    assert [lesson["id"] for lesson in in_force] == ["L-001"]
    blocks = [b for b in extract_json_blocks(dossier) if isinstance(b, dict) and "ticker" in b]
    assert blocks and all(b["lecciones_que_aplican"] == ["L-001"] for b in blocks)
    # Every breakout the AI analysed records the lesson among those applied.
    assert set(map(tuple, applied.values())) == {("L-001",)}


def test_required_3_a_retired_lesson_stops_appearing_the_next_day(busy):
    with session_scope(busy) as session:
        session.add(
            lesson_row(
                "L-001", "active", scope={"setup": "RUPTURA"}, total=25, forward=12, confidence=0.7
            )
        )
    ai = SimulatedAI()
    first, applied_first = premarket(busy, ai, DAY_2)
    assert "hipótesis L-001" in first and any(applied_first.values())

    with session_scope(busy) as session:  # retired that night
        lessons.retire(session, "L-001", "ya no se cumple")

    second, applied_second = premarket(busy, ai, market_calendar.next_trading_day(DAY_2))
    assert "L-001" not in second
    assert "No hay lecciones en vigor que apliquen hoy." in section(second, "## 4. Lecciones")
    assert not any(applied_second.values())
    with session_scope(busy) as session:
        lesson = session.get(models.Lesson, "L-001")
        assert (lesson.status, lesson.note) == ("retired", "retirada por ti: ya no se cumple")


# --- lessons: evaluation, activation and retirement --------------------------------------------


def decided_ideas(engine, results: list[bool], *, start: date, setup: str = "RUPTURA") -> None:
    """One decided idea per day for a different ticker each, in an ALCISTA plan."""
    for index, (day, hit) in enumerate(zip(sessions(start, len(results)), results, strict=True)):
        plan = plan_for([candidate(f"X{index:03d}", 85.0, setup=setup)])
        plan = replace(plan, plan_date=day, as_of=clock.market_time(day, time(9, 0)))
        with session_scope(engine) as session:
            plan_store.save_plan(session, plan)
            (idea,) = plan_store.todays_ideas(session, day)
            idea.outcome, idea.outcome_hit = ("target" if hit else "stop"), hit
            idea.outcome_r = 2.0 if hit else -1.1
            idea.outcome_day = day


def evaluate(engine):
    with (
        clock.simulated(clock.market_time(date(2026, 12, 31), time(17, 0))),
        session_scope(engine) as session,
    ):
        return lessons.evaluate(session, CONFIG)


def test_a_lesson_is_activated_with_twenty_cases_ten_after_it_and_enough_confidence(engine):
    proposed = clock.market_time(date(2026, 9, 1), time(17, 0))
    with session_scope(engine) as session:
        session.add(lesson_row("L-001", proposed=proposed))
    # 10 cases before the lesson and 10 after; 17 of 20 hold.
    decided_ideas(engine, [True] * 9 + [False], start=date(2026, 8, 17))
    decided_ideas(engine, [True] * 8 + [False, False], start=date(2026, 9, 2))

    review = evaluate(engine)

    assert review.activated == ("L-001",)
    with session_scope(engine) as session:
        lesson = session.get(models.Lesson, "L-001")
        assert (lesson.status, lesson.cases_total, lesson.cases_forward) == ("active", 20, 10)
        assert lesson.confidence == pytest.approx(0.6396, abs=1e-4)
        assert lesson.note == "en vigor: 20 casos (10 posteriores) y confianza 0.64"
        cases = session.scalars(
            select(models.LessonCase).where(models.LessonCase.lesson_id == "L-001")
        ).all()
        assert (
            len(cases) == 20
            and sum(c.holds for c in cases) == 17
            and sum(c.is_forward for c in cases) == 10
        )


@pytest.mark.parametrize(
    ("before", "after", "why"),
    [
        ([True] * 10, [True] * 9, "19 cases"),
        ([True] * 11, [True] * 9, "only 9 after the lesson"),
        ([True] * 8 + [False, False], [True] * 8 + [False, False], "16 of 20: confidence 0.58"),
    ],
)
def test_a_lesson_without_enough_evidence_stays_a_hypothesis(engine, before, after, why):
    with session_scope(engine) as session:
        session.add(lesson_row("L-001", proposed=clock.market_time(date(2026, 9, 1), time(17, 0))))
    decided_ideas(engine, before, start=date(2026, 8, 3))
    decided_ideas(engine, after, start=date(2026, 9, 2))

    assert evaluate(engine).activated == (), why
    with session_scope(engine) as session:
        assert session.get(models.Lesson, "L-001").status == "hypothesis"


def test_the_same_ticker_repeated_while_it_is_followed_counts_once(engine):
    with session_scope(engine) as session:
        session.add(
            lesson_row("L-001", scope={}, proposed=clock.market_time(date(2026, 9, 1), time(17, 0)))
        )
    for day in sessions(date(2026, 9, 2), 3):  # the same ticker proposed three days in a row
        plan = replace(plan_for([candidate("SAME", 85.0)]), plan_date=day,
                       as_of=clock.market_time(day, time(9, 0)))  # fmt: skip
        with session_scope(engine) as session:
            plan_store.save_plan(session, plan)
            (idea,) = plan_store.todays_ideas(session, day)
            idea.outcome, idea.outcome_hit = "target", True
            idea.outcome_day = market_calendar.add_trading_days(date(2026, 9, 2), 4)

    evaluate(engine)

    with session_scope(engine) as session:
        assert session.get(models.Lesson, "L-001").cases_total == 1


def test_an_active_lesson_is_retired_when_its_last_twenty_cases_fall_below_one_half(engine):
    proposed = clock.market_time(date(2026, 7, 1), time(17, 0))
    with session_scope(engine) as session:
        session.add(
            lesson_row("L-001", "active", total=20, forward=20, confidence=0.64, proposed=proposed)
        )
        session.add(lesson_row("L-002", "active", total=20, forward=20, confidence=0.64, proposed=proposed,
                               test={"metric": "hit_target_before_stop", "holds_if": "== true"}))  # fmt: skip
        session.get(models.Lesson, "L-002").pinned = True
    # 17 good cases, then the last 20 hold only 14 times.
    decided_ideas(engine, [True] * 17 + [True] * 14 + [False] * 6, start=date(2026, 7, 6))

    review = evaluate(engine)

    assert review.retired == ("L-001",)
    with session_scope(engine) as session:
        retired, pinned = session.get(models.Lesson, "L-001"), session.get(models.Lesson, "L-002")
        assert retired.status == "retired" and retired.note.startswith(
            "retirada: en sus últimos 20 casos la confianza bajó a 0.48"
        )
        assert pinned.status == "active"  # pinned by the user: it stays


def test_a_hypothesis_that_clearly_fails_is_refuted(engine):
    with session_scope(engine) as session:
        session.add(lesson_row("L-001", proposed=clock.market_time(date(2026, 8, 1), time(17, 0))))
    decided_ideas(engine, [True] * 3 + [False] * 17, start=date(2026, 8, 3))

    assert evaluate(engine).refuted == ("L-001",)
    with session_scope(engine) as session:
        assert session.get(models.Lesson, "L-001").status == "refuted"


def test_no_more_than_fifteen_lessons_in_force(engine):
    proposed = clock.market_time(date(2026, 9, 1), time(17, 0))
    with session_scope(engine) as session:
        for index in range(16):  # every one covers every idea; one more than the limit
            session.add(lesson_row(f"L-{index + 1:03d}", scope={}, proposed=proposed))
    decided_ideas(engine, [True] * 10, start=date(2026, 8, 17))
    decided_ideas(engine, [True] * 10, start=date(2026, 9, 2))

    review = evaluate(engine)

    assert len(review.activated) == 15
    with session_scope(engine) as session:
        waiting = session.scalars(
            select(models.Lesson.id).where(models.Lesson.status == "hypothesis")
        ).all()
        assert len(waiting) == 1
        lessons.retire(session, review.activated[0], "dejo espacio")
    # With room again, the one waiting comes in at the next evaluation.
    assert evaluate(engine).activated == tuple(waiting)


def test_a_lesson_in_force_that_loses_its_evidence_is_retired_even_if_pinned(engine):
    proposed = clock.market_time(date(2026, 9, 1), time(17, 0))
    with session_scope(engine) as session:
        for identifier in ("L-001", "L-002"):
            session.add(lesson_row(identifier, "active", scope={}, total=20, forward=10,
                                   confidence=0.64, proposed=proposed))  # fmt: skip
        session.get(models.Lesson, "L-002").pinned = True
    # Only 15 cases are left (an outcome corrected, a purchase annulled...): the database
    # would refuse to keep them in force with those numbers.
    decided_ideas(engine, [True] * 5, start=date(2026, 8, 17))
    decided_ideas(engine, [True] * 10, start=date(2026, 9, 2))

    review = evaluate(engine)

    assert review.retired == ("L-001", "L-002")
    with session_scope(engine) as session:
        first, pinned = session.get(models.Lesson, "L-001"), session.get(models.Lesson, "L-002")
        assert (first.status, first.cases_total, first.cases_forward) == ("retired", 15, 10)
        assert first.note == (
            "retirada: ya no cumple el mínimo para estar en vigor (15 casos, 10 posteriores, "
            "confianza 0.80)"
        )
        assert pinned.status == "retired" and pinned.pinned is False
        assert pinned.note.endswith("aunque estaba fijada")


# --- lessons: proposing ------------------------------------------------------------------------


def hypothesis(**changes) -> dict:
    return {
        "kind": "pattern",
        "statement": "Las rupturas en NEUTRAL terminan en stop",
        "scope": {"setup": "RUPTURA", "regime": "NEUTRAL"},
        "test": {"metric": "hit_stop_before_target", "holds_if": "== true"},
        "effect": {"type": "screener_weight", "component": "calidad_setup", "delta": -5},
        "min_cases": 20,
        **changes,
    }


def test_hypotheses_are_registered_without_duplicates_and_at_most_three_a_day(engine, _fixed_now):
    proposals = [
        hypothesis(),
        hypothesis(statement="lo mismo con otras palabras"),  # same scope and test
        hypothesis(scope={"setup": "PULLBACK"}),
        hypothesis(
            effect={"type": "screener_weight", "component": "volumen", "delta": 9}
        ),  # too big
        hypothesis(scope={"setup": "REBOTE"}, effect={"type": "control", "control_kind": "B"}),
        hypothesis(scope={"setup": "CATALIZADOR"}),  # a fourth new one today
    ]

    with session_scope(engine) as session:
        stored, skipped = lessons.register(session, CONFIG, proposals)

    assert stored == ["L-001", "L-002", "L-003"]
    assert len(skipped) == 3
    assert "ya existe una con el mismo ámbito y la misma prueba" in skipped[0]
    assert "efecto no válido" in skipped[1]
    assert "ya hay 3 hipótesis nuevas hoy" in skipped[2]
    with session_scope(engine) as session:
        rows = session.scalars(select(models.Lesson).order_by(models.Lesson.id)).all()
        assert {row.status for row in rows} == {"hypothesis"}
        assert rows[0].test == {
            "metric": "hit_stop_before_target",
            "holds_if": "== true",
            "min_cases": 20,
        }


def test_pinning_only_works_on_a_lesson_in_force(engine):
    with session_scope(engine) as session:
        session.add(lesson_row("L-001"))
        session.add(lesson_row("L-002", "active", total=20, forward=10, confidence=0.64))
    with (
        pytest.raises(lessons.LessonError, match="solo se puede fijar una lección en vigor"),
        session_scope(engine) as session,
    ):
        lessons.pin(session, "L-001", True)
    with session_scope(engine) as session:
        assert lessons.pin(session, "L-002", True).pinned is True


# --- lessons: their effects --------------------------------------------------------------------


def note(identifier: str, effect: dict, scope=None) -> LessonNote:
    return LessonNote(
        identifier,
        f"lección {identifier}",
        scope if scope is not None else {"setup": "RUPTURA"},
        effect,
    )


def test_a_control_lesson_reduces_or_blocks_only_what_it_covers():
    candidates = [candidate("BRK", 85.0), candidate("PUL", 84.0, setup="PULLBACK")]
    state, indicators = state_and_indicators(candidates)
    from engine.portfolio import Portfolio

    halve = build_plan(state, indicators, Portfolio(cash=5000.0), CONFIG, candidates=candidates,
                       lessons=[note("L-001", {"type": "control", "control_kind": "R"})])  # fmt: skip
    block = build_plan(state, indicators, Portfolio(cash=5000.0), CONFIG, candidates=candidates,
                       lessons=[note("L-002", {"type": "control", "control_kind": "B"})])  # fmt: skip
    normal = build_plan(state, indicators, Portfolio(cash=5000.0), CONFIG, candidates=candidates)

    by = {name: {i.ticker: i for i in plan.ideas} for name, plan in
          (("halve", halve), ("block", block), ("normal", normal))}  # fmt: skip
    assert by["halve"]["BRK"].size_multiplier == 0.5 and by["halve"]["PUL"].size_multiplier == 1.0
    assert by["halve"]["BRK"].shares < by["normal"]["BRK"].shares
    assert (
        by["halve"]["BRK"].lessons_applied == ("L-001",)
        and by["halve"]["PUL"].lessons_applied == ()
    )
    assert (by["block"]["BRK"].verdict, by["block"]["BRK"].reason) == (
        "NO_HOY", "L-002 Lección: lección L-002",
    )  # fmt: skip
    assert by["block"]["PUL"].verdict == "COMPRAR"


def test_a_weight_lesson_changes_the_score_of_what_it_covers():
    import pandas as pd

    from engine import screener
    from engine.indicators import IndicatorResult

    # A breakout: a 20-day high with twice the normal volume, in an uptrend.
    metrics_row = candidate(
        "BRK", 85.0, rvol_20d=2.0, prior_close_max_20d=49.0, gap_pct=0.2
    ).metrics
    result = IndicatorResult(AS_OF, pd.DataFrame([metrics_row], index=["BRK"]), {}, "ALCISTA", [])
    lesson = note("L-001", {"type": "screener_weight", "component": "calidad_setup", "delta": -5})
    state, _ = state_and_indicators([candidate("BRK", 85.0)])

    plain = screener.screen(result, CONFIG.screener)
    adjusted = screener.screen(
        result, CONFIG.screener, adjustments_for=daily.lesson_weights([lesson], state, "ALCISTA")
    )
    other = screener.screen(result, CONFIG.screener, adjustments_for=daily.lesson_weights(
        [note("L-002", lesson.effect, scope={"setup": "PULLBACK"})], state, "ALCISTA"))  # fmt: skip

    assert plain[0].setup == "RUPTURA"
    assert adjusted[0].score != plain[0].score
    assert adjusted[0].breakdown["calidad_setup"] < plain[0].breakdown["calidad_setup"]
    assert other[0].score == plain[0].score
    assert daily.lesson_weights([note("L-003", {"type": "dossier_text"})], state, "ALCISTA") is None


# --- the nightly review ------------------------------------------------------------------------


def writer(*proposals: dict) -> SimulatedAI:
    def mutate(output, request):
        if request.task == TASK_LESSONS:
            return {"hipotesis": list(proposals)}
        return output

    return SimulatedAI(mutate=mutate)


def test_nightly_review_on_the_busy_market(busy):
    days = sessions(date(2026, 11, 2), 8)
    ai = writer(hypothesis())
    for day in days:
        with clock.simulated(clock.market_time(day, time(9, 0))) as moment:
            daily.run_premarket(busy, CONFIG, analyst=simulated_analyst(CONFIG))
            moment.set(clock.market_time(day, time(16, 15)))
            daily.run_close(busy, CONFIG, day=day)
    with clock.simulated(clock.market_time(days[-1], time(17, 0))):
        report = nightly.run_nightly(busy, CONFIG, gateway=gateway(ai), day=days[-1])

    assert sum(report.outcomes.values()) > 0
    assert report.proposed == ["L-001"]
    (call,) = [c for c in ai.calls if c.task == TASK_LESSONS]
    assert call.model == "sonnet" and "# Resumen del día · 2026-11-11" in call.dossier
    assert "## Oportunidades perdidas (NO HOY que llegaron a +2R)" in call.dossier
    with session_scope(busy) as session:
        decided = session.scalars(select(models.Idea).where(models.Idea.outcome.is_not(None))).all()
        assert decided
        row = session.get(models.MetricsDaily, days[-1])
        assert row.brier == report.brier
        if report.brier is not None:
            assert report.brier == pytest.approx(calibration.brier(calibration.samples(session)))
        assert session.get(models.Lesson, "L-001").status == "hypothesis"
    text = report.text()
    assert text.startswith("Revisión nocturna del 2026-11-11")
    assert "Hipótesis nuevas (no influyen hasta confirmarse): L-001." in text


def test_nightly_review_without_ai_still_measures_and_evaluates(busy):
    day = date(2026, 11, 11)
    with clock.simulated(clock.market_time(day, time(17, 0))):
        report = nightly.run_nightly(
            busy, CONFIG, gateway=gateway(SimulatedAI(), daily_call_budget=0), day=day
        )

    assert report.proposed == [] and report.ai_note.startswith("SIN CUOTA IA")
    assert report.review is not None
    assert "Sin hipótesis de la IA: SIN CUOTA IA" in report.text()


def test_weekly_summary(busy):
    days = sessions(date(2026, 11, 2), 5)
    with session_scope(busy) as session:
        session.add(models.MetricsDaily(day=date(2026, 10, 30), equity_real=5000, spy_close=600))
        session.add(models.MetricsDaily(day=days[-1], equity_real=5100, spy_close=606))
    with clock.simulated(clock.market_time(date(2026, 11, 7), time(10, 0))):
        text = nightly.weekly_summary(busy, CONFIG)

    assert text.splitlines()[:3] == [
        "Resumen semanal · semana del 2026-11-02 al 2026-11-07",
        "Tu cuenta: +2.00%.",
        "SPY: +1.00% · diferencia +1.00 puntos.",
    ]
    assert "Calibración re-entrenada (p encogida hacia 50%, 0 resultados)." in text
    assert "Lecciones en vigor: 0 · hipótesis a prueba: 0." in text
    assert text.splitlines()[-1] == (
        "Puerta para dinero real: cerrada (0 de 7 criterios). Detalle en Rendimiento."
    )


# --- the scheduler -----------------------------------------------------------------------------


@pytest.mark.anyio
async def test_the_nightly_review_and_the_weekly_summary_run_once_at_their_time(busy):
    from engine.service import Service
    from notify.telegram import TelegramBot
    from tests.conftest import TEST_SECRETS
    from tests.test_live import ScriptedFeed
    from tests.test_telegram import FakeTelegram

    telegram = FakeTelegram()
    bot = TelegramBot(busy, CONFIG, telegram, TEST_SECRETS["telegram_chat_id"])
    service = Service(busy, CONFIG, feed=ScriptedFeed(), bot=bot)
    friday = date(2026, 11, 6)
    with clock.simulated(clock.market_time(friday, time(16, 59))) as moment:
        assert "nightly" not in await service.run_due()
        moment.set(clock.market_time(friday, time(17, 1)))
        assert "nightly" in await service.run_due()
        assert "nightly" not in await service.run_due()
        assert telegram.last.startswith("Revisión nocturna del 2026-11-06")
        moment.set(clock.market_time(date(2026, 11, 7), time(9, 59)))
        assert await service.run_due() == []
        moment.set(clock.market_time(date(2026, 11, 7), time(10, 0)))
        assert await service.run_due() == ["weekly"]
        assert telegram.last.startswith("Resumen semanal · semana del 2026-11-02")
        assert await service.run_due() == []  # once per Saturday
        moment.set(clock.market_time(date(2026, 11, 8), time(10, 0)))
        assert await service.run_due() == []  # not on Sunday


# --- the dashboard -----------------------------------------------------------------------------


def test_performance_and_lessons_through_the_api(engine, saved, db_url, monkeypatch):
    from tests.conftest import logged_in_client

    record(engine, saved, {"BUY": (0.70, True, "BOUGHT"), "TWO": (0.60, False, "SHADOW")})
    with session_scope(engine) as session:
        session.add(lesson_row("L-001", "active", total=20, forward=10, confidence=0.64))
        session.add(lesson_row("L-002"))

    with logged_in_client(monkeypatch, db_url, keys=True) as client:
        performance = client.get("/api/performance").json()
        assert performance["brier"] == pytest.approx(((0.7 - 1) ** 2 + 0.6**2) / 2)
        assert (
            performance["calibration_samples"] == 2
            and performance["calibration_method"] == "shrink"
        )
        assert [row["band"] for row in performance["reliability"]] == ["0.6–0.7", "0.7–0.8"]

        pinned = client.post("/api/lessons/L-001/pin", json={"pinned": True})
        assert pinned.json() == {"id": "L-001", "pinned": True}
        assert client.post("/api/lessons/L-002/pin", json={"pinned": True}).status_code == 422
        retired = client.post("/api/lessons/L-001/retire", json={"note": "no me convence"})
        assert retired.json() == {"id": "L-001", "status": "retired"}
        view = client.get("/api/dashboard").json()["lessons"]
        assert view["learned"] == [] and [l["id"] for l in view["learning"]] == ["L-002"]  # noqa: E741
        assert view["closed"][0]["note"] == "retirada por ti: no me convence"
        assert client.post("/api/lessons/L-001/retire").status_code == 422


def test_nightly_and_weekly_commands(busy, db_url, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", db_url)
    with clock.simulated(clock.market_time(date(2026, 11, 11), time(17, 0))):
        assert nightly.main(["nightly", "--ai", "simulated", "--date", "2026-11-11"]) == 0
        printed = capsys.readouterr().out
        assert printed.startswith("Revisión nocturna del 2026-11-11")
        assert nightly.main(["weekly"]) == 0
        assert capsys.readouterr().out.startswith("Resumen semanal · semana del 2026-11-09")
