"""How well the AI's probabilities match what happened (ROADMAP section 13).

* **Brier score**: the mean of (p - outcome)^2 over the ideas that became a real or
  shadow position and were decided. Lower is better; always saying 0.5 gives 0.25.
* **Reliability**: in each band of p (0.3-0.4, 0.4-0.5...), the share that really
  reached the first target before the stop.
* **Calibration**: before 50 results the risk engine uses a shrunk probability,
  p_cal = 0.5 + 0.5 x (p - 0.5); from 50 on, an isotonic fit of what happened, trained
  again every week. The calibrated probability is the one that sizes and filters.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from core import clock
from db import models
from learning.outcomes import RESOLVED

MIN_FOR_ISOTONIC = 50
RETRAIN_EVERY = timedelta(days=7)
# An isotonic fit can say 0 or 1; the risk engine never gets that certainty.
FLOOR, CEILING = 0.05, 0.95
MODEL_KEY = "calibration/model"
BANDS = (0.0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0)


@dataclass(frozen=True)
class Sample:
    probability: float
    hit: bool


def samples(session: Session) -> list[Sample]:
    """Decided ideas that carried a probability from the AI and were followed, for
    real or as a shadow."""
    rows = session.execute(
        select(models.Idea.prob_raw, models.Idea.outcome_hit).where(
            models.Idea.prob_raw.is_not(None),
            models.Idea.outcome.in_(sorted(RESOLVED)),
            models.Idea.state.in_(("BOUGHT", "SHADOW")),
        )
    )
    return [Sample(float(p), bool(hit)) for p, hit in rows if hit is not None]


def brier(points: Sequence[Sample]) -> float | None:
    if not points:
        return None
    return sum((s.probability - (1.0 if s.hit else 0.0)) ** 2 for s in points) / len(points)


def reliability(points: Sequence[Sample]) -> list[dict]:
    """One row per band of p that has results: how many, what was predicted on
    average and what share really hit."""
    rows = []
    for low, high in zip(BANDS, BANDS[1:], strict=False):
        band = [
            s
            for s in points
            if low <= s.probability < high or (high == 1.0 and s.probability == 1.0)
        ]
        if not band:
            continue
        rows.append(
            {
                "band": f"{low:.1f}–{high:.1f}",
                "count": len(band),
                "predicted": round(sum(s.probability for s in band) / len(band), 3),
                "observed": round(sum(1 for s in band if s.hit) / len(band), 3),
            }
        )
    return rows


def shrink(probability: float) -> float:
    return 0.5 + 0.5 * (probability - 0.5)


def isotonic(points: Sequence[Sample]) -> list[tuple[float, float]]:
    """Pool-adjacent-violators: a non-decreasing step function of p. Returns the
    blocks as (mean p, fitted value), ordered by p."""
    ordered = sorted(points, key=lambda s: s.probability)
    blocks: list[list[float]] = []  # [sum of p, sum of outcomes, count]
    for sample in ordered:
        blocks.append([sample.probability, 1.0 if sample.hit else 0.0, 1.0])
        while len(blocks) > 1 and blocks[-2][1] / blocks[-2][2] > blocks[-1][1] / blocks[-1][2]:
            last = blocks.pop()
            for index in range(3):
                blocks[-1][index] += last[index]
    return [(p_sum / n, y_sum / n) for p_sum, y_sum, n in blocks]


def _interpolate(steps: Sequence[tuple[float, float]], probability: float) -> float:
    if probability <= steps[0][0]:
        value = steps[0][1]
    elif probability >= steps[-1][0]:
        value = steps[-1][1]
    else:
        value = steps[-1][1]
        for (x0, y0), (x1, y1) in zip(steps, steps[1:], strict=False):
            if x0 <= probability <= x1:
                value = y0 if x1 == x0 else y0 + (y1 - y0) * (probability - x0) / (x1 - x0)
                break
    return min(CEILING, max(FLOOR, value))


@dataclass(frozen=True)
class Model:
    method: str  # "shrink" or "isotonic"
    samples: int
    trained_at: datetime
    steps: tuple[tuple[float, float], ...] = ()

    def __call__(self, probability: float) -> float:
        if self.method == "isotonic" and self.steps:
            return _interpolate(self.steps, probability)
        return shrink(probability)


def load(session: Session) -> Model:
    row = session.get(models.SystemStatus, MODEL_KEY)
    if row is None or not row.message:
        return Model("shrink", 0, clock.now())
    data = json.loads(row.message)
    return Model(
        data["method"],
        data["samples"],
        datetime.fromisoformat(data["trained_at"]),
        tuple((float(x), float(y)) for x, y in data.get("steps", [])),
    )


def train(session: Session, *, force: bool = False) -> Model:
    """Fit the calibration again when it is due: the first time there are 50 results,
    and then once a week."""
    current = load(session)
    points = samples(session)
    now = clock.now()
    due = (
        force
        or session.get(models.SystemStatus, MODEL_KEY) is None
        or (len(points) >= MIN_FOR_ISOTONIC and current.method != "isotonic")
        or (current.method == "isotonic" and now - current.trained_at >= RETRAIN_EVERY)
        or (current.method == "shrink" and len(points) != current.samples)
    )
    if not due:
        return current
    if len(points) >= MIN_FOR_ISOTONIC:
        model = Model("isotonic", len(points), now, tuple(isotonic(points)))
    else:
        model = Model("shrink", len(points), now)
    row = session.get(models.SystemStatus, MODEL_KEY)
    if row is None:
        row = models.SystemStatus(component=MODEL_KEY, status="ok", updated_at=now)
        session.add(row)
    row.message = json.dumps(
        {
            "method": model.method,
            "samples": model.samples,
            "trained_at": model.trained_at.isoformat(),
            "steps": [list(step) for step in model.steps],
        }
    )
    row.updated_at = now
    return model


def calibrator(session: Session) -> Callable[[float], float]:
    """The function the plan uses to turn the AI's probability into the calibrated one."""
    return load(session)
