"""Lessons: falsifiable hypotheses the system tests against its own results
(ROADMAP section 13).

1. **Propose**: each night the AI may suggest up to three hypotheses about the day.
2. **Register**: the code drops duplicates and stores the rest as hypotheses.
3. **Evaluate**: the code, never the AI, counts the ideas that fall in each lesson's
   scope and how many times its test held. Confidence is the lower bound of the
   Wilson interval at 95% of that share: with 20 cases it takes 17 to reach 0.60.
4. **Activate**: only with enough cases, enough of them after the lesson was
   proposed, and enough confidence. The database enforces it with a CHECK
   (principle 9): the code below can only ask.
5. **Retire**: when the last 20 cases fall below 0.50, unless the user pinned it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core import clock
from core.settings import AppConfig
from db import models
from learning.outcomes import RESOLVED

Z_95 = 1.959964
RECENT_CASES = 20
STATUSES_TESTED = ("hypothesis", "active")
EFFECT_TYPES = ("dossier_text", "screener_weight", "control")
MAX_DELTA = 5.0


class LessonError(ValueError):
    """A change to a lesson that cannot be applied."""


def wilson_lower(holds: int, total: int, z: float = Z_95) -> float:
    if total <= 0:
        return 0.0
    p = holds / total
    denominator = 1 + z * z / total
    centre = p + z * z / (2 * total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return max(0.0, (centre - margin) / denominator)


def wilson_upper(holds: int, total: int, z: float = Z_95) -> float:
    if total <= 0:
        return 1.0
    p = holds / total
    denominator = 1 + z * z / total
    centre = p + z * z / (2 * total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return min(1.0, (centre + margin) / denominator)


def scope_matches(
    scope: Mapping[str, Any], *, setup: str | None, regime: str | None, sector: str | None
) -> bool:
    """A lesson applies when every part of its scope matches; an empty scope is everything."""
    if "setup" in scope and scope["setup"] != setup:
        return False
    if "regime" in scope and scope["regime"] != regime:
        return False
    return "sector_etf" not in scope or scope["sector_etf"] == sector


def test_holds(test: Mapping[str, Any], idea: models.Idea) -> bool | None:
    """Whether the lesson's test held for an idea already decided; None when the
    idea cannot tell (its final R is still unknown)."""
    metric = test.get("metric")
    if metric == "hit_stop_before_target":
        value = idea.outcome == "stop"
    elif metric == "hit_target_before_stop":
        value = idea.outcome == "target"
    elif metric == "net_r_positive":
        if idea.outcome_r is None:
            return None
        value = idea.outcome_r > 0
    elif metric == "net_r_below_minus_half":
        if idea.outcome_r is None:
            return None
        value = idea.outcome_r < -0.5
    else:
        return None
    return value if test.get("holds_if", "== true") == "== true" else not value


@dataclass(frozen=True)
class Case:
    idea_id: int
    plan_date: date
    holds: bool
    forward: bool


def _regimes(session: Session, run_ids: set[int]) -> dict[int, str | None]:
    return {
        run.id: run.regime
        for run in session.scalars(select(models.Run).where(models.Run.id.in_(run_ids)))
    }


def cases_for(
    lesson: models.Lesson, ideas: Sequence[models.Idea], regimes: Mapping[int, str | None]
) -> list[Case]:
    """The ideas in the lesson's scope, one per ticker while a previous one of the
    same ticker is still being followed (the same idea repeated day after day
    would count several times)."""
    proposed = clock.market_date(lesson.proposed_at)
    busy_until: dict[str, date] = {}
    cases = []
    for idea in ideas:
        sector = (idea.details or {}).get("sector_etf")
        if not scope_matches(
            lesson.scope or {}, setup=idea.setup, regime=regimes.get(idea.run_id), sector=sector
        ):
            continue
        if idea.ticker in busy_until and idea.plan_date <= busy_until[idea.ticker]:
            continue
        holds = test_holds(lesson.test or {}, idea)
        if holds is None:
            continue
        busy_until[idea.ticker] = idea.outcome_day or idea.plan_date
        cases.append(Case(idea.id, idea.plan_date, holds, idea.plan_date > proposed))
    return cases


def _decided_ideas(session: Session) -> list[models.Idea]:
    return list(
        session.scalars(
            select(models.Idea)
            .where(models.Idea.setup.is_not(None), models.Idea.outcome.in_(sorted(RESOLVED)))
            .order_by(models.Idea.plan_date, models.Idea.id)
        )
    )


def required_cases(lesson: models.Lesson, config: AppConfig) -> int:
    return max(config.learning.min_cases, int((lesson.test or {}).get("min_cases") or 0))


def _meets_minimum(total: int, forward: int, confidence: float, config: AppConfig) -> bool:
    """The evidence a lesson in force needs (the database's CHECK says the same)."""
    learning = config.learning
    return (
        total >= learning.min_cases
        and forward >= learning.min_forward_cases
        and confidence >= learning.min_confidence
    )


@dataclass(frozen=True)
class Review:
    """What the nightly evaluation changed."""

    evaluated: int
    activated: tuple[str, ...]
    retired: tuple[str, ...]
    refuted: tuple[str, ...]


def evaluate(session: Session, config: AppConfig) -> Review:
    """Count the cases of every lesson under test, then activate, retire or refute."""
    now = clock.now()
    learning = config.learning
    ideas = _decided_ideas(session)
    regimes = _regimes(session, {idea.run_id for idea in ideas})
    lessons = list(
        session.scalars(
            select(models.Lesson)
            .where(models.Lesson.status.in_(STATUSES_TESTED))
            .order_by(models.Lesson.id)
        )
    )
    recent: dict[str, float] = {}
    held: dict[str, int] = {}
    retired, refuted = [], []
    for lesson in lessons:
        cases = cases_for(lesson, ideas, regimes)
        existing = {
            case.idea_id: case
            for case in session.scalars(
                select(models.LessonCase).where(models.LessonCase.lesson_id == lesson.id)
            )
        }
        for case in cases:
            row = existing.get(case.idea_id)
            if row is None:
                session.add(
                    models.LessonCase(
                        lesson_id=lesson.id,
                        idea_id=case.idea_id,
                        holds=case.holds,
                        is_forward=case.forward,
                        evaluated_at=now,
                    )
                )
            elif row.holds != case.holds or row.is_forward != case.forward:
                row.holds, row.is_forward, row.evaluated_at = case.holds, case.forward, now
        holds = sum(1 for case in cases if case.holds)
        held[lesson.id] = holds
        total, forward = len(cases), sum(1 for case in cases if case.forward)
        confidence = round(wilson_lower(holds, total), 4)
        if lesson.status == "active" and not _meets_minimum(total, forward, confidence, config):
            # The database would refuse the new counts on a lesson in force: it stops
            # influencing first, pinned or not.
            lesson.status, lesson.closed_at = "retired", now
            lesson.note = (
                f"retirada: ya no cumple el mínimo para estar en vigor ({total} casos, "
                f"{forward} posteriores, confianza {confidence:.2f})"
                + (" aunque estaba fijada" if lesson.pinned else "")
            )
            lesson.pinned = False
            retired.append(lesson.id)
        lesson.cases_total, lesson.cases_forward, lesson.confidence = total, forward, confidence
        session.flush()
        last = cases[-RECENT_CASES:]
        recent[lesson.id] = (
            wilson_lower(sum(1 for c in last if c.holds), len(last)) if last else 0.0
        )

    for lesson in lessons:
        if lesson.status == "active" and not lesson.pinned:
            enough = lesson.cases_total >= RECENT_CASES
            if enough and recent[lesson.id] < learning.retire_below:
                lesson.status, lesson.closed_at = "retired", now
                lesson.note = (
                    f"retirada: en sus últimos {RECENT_CASES} casos la confianza bajó a "
                    f"{recent[lesson.id]:.2f} (mínimo {learning.retire_below:.2f})"
                )
                retired.append(lesson.id)
        elif (
            lesson.status == "hypothesis"
            and lesson.id not in retired
            and lesson.cases_total >= required_cases(lesson, config)
            and wilson_upper(held[lesson.id], lesson.cases_total) < 0.5
        ):
            lesson.status, lesson.closed_at = "refuted", now
            lesson.note = (
                f"refutada: con {lesson.cases_total} casos, la prueba se cumple en menos de la "
                "mitad con 95% de confianza"
            )
            refuted.append(lesson.id)
    session.flush()

    active = sum(1 for lesson in lessons if lesson.status == "active")
    ready = sorted(
        (
            lesson
            for lesson in lessons
            if lesson.status == "hypothesis"
            and lesson.cases_total >= required_cases(lesson, config)
            and _meets_minimum(lesson.cases_total, lesson.cases_forward, lesson.confidence, config)
        ),
        key=lambda lesson: -lesson.confidence,
    )
    activated = []
    for lesson in ready[: max(0, learning.max_active_lessons - active)]:
        lesson.status, lesson.activated_at = "active", now
        lesson.note = (
            f"en vigor: {lesson.cases_total} casos ({lesson.cases_forward} posteriores) y "
            f"confianza {lesson.confidence:.2f}"
        )
        activated.append(lesson.id)
    session.flush()  # the database's CHECK has the last word here
    return Review(len(lessons), tuple(activated), tuple(retired), tuple(refuted))


# --- proposing ---------------------------------------------------------------------------------


def _next_id(session: Session) -> str:
    numbers = [
        int(identifier[2:])
        for identifier in session.scalars(select(models.Lesson.id))
        if identifier.startswith("L-") and identifier[2:].isdigit()
    ]
    return f"L-{(max(numbers) + 1) if numbers else 1:03d}"


def _valid_effect(effect: Mapping[str, Any]) -> bool:
    kind = effect.get("type")
    if kind not in EFFECT_TYPES:
        return False
    if kind == "screener_weight":
        delta = effect.get("delta")
        return (
            effect.get("component") is not None
            and isinstance(delta, int | float)
            and abs(delta) <= MAX_DELTA
            and delta != 0
        )
    if kind == "control":
        return effect.get("control_kind") in ("R", "B")
    return True


def register(
    session: Session, config: AppConfig, hypotheses: Sequence[Mapping[str, Any]]
) -> tuple[list[str], list[str]]:
    """Store the AI's hypotheses that are new and well formed, at most the daily limit.
    Returns the ids stored and why the rest were not."""
    start = clock.market_time(clock.market_date(clock.now()), time(0, 0))
    proposed_today = (
        session.scalar(
            select(func.count())
            .select_from(models.Lesson)
            .where(models.Lesson.proposed_at >= start)
        )
        or 0
    )
    room = max(0, config.learning.max_new_per_day - proposed_today)
    existing = list(session.scalars(select(models.Lesson)))
    stored, skipped = [], []
    for hypothesis in hypotheses:
        scope = {key: value for key, value in (hypothesis.get("scope") or {}).items() if value}
        test = dict(hypothesis.get("test") or {})
        effect = dict(hypothesis.get("effect") or {})
        statement = str(hypothesis.get("statement", "")).strip()
        if not statement or not _valid_effect(effect):
            skipped.append(f"«{statement[:60]}»: efecto no válido")
            continue
        duplicate = any(
            (lesson.scope or {}) == scope
            and (lesson.test or {}).get("metric") == test.get("metric")
            and (lesson.test or {}).get("holds_if") == test.get("holds_if")
            for lesson in existing
        )
        if duplicate:
            skipped.append(
                f"«{statement[:60]}»: ya existe una con el mismo ámbito y la misma prueba"
            )
            continue
        if room <= 0:
            skipped.append(
                f"«{statement[:60]}»: ya hay {config.learning.max_new_per_day} hipótesis nuevas hoy"
            )
            continue
        test["min_cases"] = max(config.learning.min_cases, int(hypothesis.get("min_cases") or 0))
        lesson = models.Lesson(
            id=_next_id(session),
            kind=hypothesis.get("kind", "pattern"),
            statement=statement,
            scope=scope,
            test=test,
            effect=effect,
            status="hypothesis",
            proposed_at=clock.now(),
        )
        session.add(lesson)
        session.flush()
        existing.append(lesson)
        stored.append(lesson.id)
        room -= 1
    return stored, skipped


# --- by hand -----------------------------------------------------------------------------------


def retire(session: Session, lesson_id: str, note: str = "") -> models.Lesson:
    lesson = session.get(models.Lesson, lesson_id)
    if lesson is None:
        raise LessonError(f"no existe la lección {lesson_id}")
    if lesson.status not in STATUSES_TESTED:
        raise LessonError(f"la lección {lesson_id} ya no está a prueba ni en vigor")
    lesson.status, lesson.closed_at, lesson.pinned = "retired", clock.now(), False
    lesson.note = "retirada por ti" + (f": {note}" if note else "")
    session.add(
        models.StateTransition(
            entity="lesson", entity_id=lesson_id, from_state="active", to_state="retired",
            at=clock.now(), actor="user", reason=lesson.note,
        )
    )  # fmt: skip
    return lesson


def pin(session: Session, lesson_id: str, pinned: bool) -> models.Lesson:
    """A pinned lesson in force is not retired automatically. Pinning cannot make a
    hypothesis active: only the evidence does."""
    lesson = session.get(models.Lesson, lesson_id)
    if lesson is None:
        raise LessonError(f"no existe la lección {lesson_id}")
    if pinned and lesson.status != "active":
        raise LessonError("solo se puede fijar una lección en vigor")
    lesson.pinned = pinned
    session.add(
        models.StateTransition(
            entity="lesson", entity_id=lesson_id, from_state=lesson.status, to_state=lesson.status,
            at=clock.now(), actor="user", reason="fijada por ti" if pinned else "ya no está fijada",
        )
    )  # fmt: skip
    return lesson
