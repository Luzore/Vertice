"""What happened after each idea, measured on the daily bars.

Every idea with levels (entry zone, stop, targets) gets an outcome once the market
has decided it:

* **target**: the price reached the first target before the stop;
* **stop**: the price reached the stop first (on a day that touched both, the stop is
  taken as first, the conservative reading);
* **expired**: neither within the idea's horizon;
* **open**: not decided yet;
* **not_filled**: the price never came back to the entry zone on the plan's day.

The entry is the real one for an idea the user bought, the virtual one for a
shadow, and the theoretical fill of a limit order on the plan's day for the rest.
That is what lets the system learn from the ideas nobody followed too, such as a
"NO HOY" that would have reached +2R (a missed opportunity).

The result in R follows the exit rules of the system (principle 6); for a
position already closed it is the real net result.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from core import clock
from core.settings import AppConfig
from db import models
from engine import exits
from engine.account import fills_of, is_voided, net_result

TARGET, STOP, EXPIRED, OPEN, NOT_FILLED = "target", "stop", "expired", "open", "not_filled"
RESOLVED = frozenset({TARGET, STOP, EXPIRED})
DEFAULT_HORIZON_DAYS = 10


@dataclass(frozen=True)
class Outcome:
    status: str
    # True when the first target came before the stop; None while open or not filled.
    hit: bool | None
    # Result in R after costs, following the exit rules (None until the trade is over).
    net_r: float | None
    # Best price reached after the entry, in R of the initial risk.
    best_r: float | None
    entry_day: date | None
    # Day the first target or the stop was reached, or the horizon ran out.
    resolved_day: date | None


def evaluate(
    *,
    entry_price: float,
    entry_day: date,
    stop: float,
    targets: Sequence[float],
    horizon_days: int,
    bars: Sequence[exits.Bar],
    config: AppConfig,
    atr: float | None = None,
) -> Outcome:
    """Follow one entry through the daily bars from its entry day on."""
    risk = entry_price - stop
    if risk <= 0 or not targets:
        return Outcome(NOT_FILLED, None, None, None, None, None)
    path = [bar for bar in bars if bar.day >= entry_day]
    position = exits.ShadowPosition(
        ticker="",
        setup=None,
        sector_etf=None,
        entry_day=entry_day,
        entry_price=entry_price,
        shares=100.0,
        stop=stop,
        targets=(targets[0], targets[1] if len(targets) > 1 else targets[0] + risk),
        atr=atr or risk,
        horizon_days=horizon_days,
    )
    exits.open_position(position, config.costs)
    status, hit, resolved = OPEN, None, None
    highest = entry_price
    days_held = 0
    for bar in path:
        first_day = bar.day == entry_day
        if not first_day:
            days_held += 1
            highest = max(highest, bar.high)
        if status == OPEN:
            if bar.low <= stop:  # on the entry day, only the stop counts
                status, hit, resolved = STOP, False, bar.day
            elif not first_day and bar.high >= targets[0]:
                status, hit, resolved = TARGET, True, bar.day
            elif days_held >= horizon_days:
                status, hit, resolved = EXPIRED, False, bar.day
        if position.is_open:
            exits.apply_bar(
                position, bar, config.exits, config.costs, entry_day=first_day,
                fractional_shares=True,
            )  # fmt: skip
        if status != OPEN and not position.is_open:
            break
    net_r = position.net_r if not position.is_open else None
    best_r = (highest - entry_price) / risk
    return Outcome(status, hit, net_r, round(best_r, 4), entry_day, resolved)


def _bars_by_ticker(
    session: Session, tickers: Iterable[str], since: date, until: date
) -> dict[str, list]:
    """Daily bars from ``since`` to ``until``: never a bar after the clock's day, so a
    simulated day (replay, tests) does not see its own future."""
    rows = session.execute(
        select(
            models.BarDaily.ticker,
            models.BarDaily.session_date,
            models.BarDaily.open,
            models.BarDaily.high,
            models.BarDaily.low,
            models.BarDaily.close,
        )
        .where(
            models.BarDaily.ticker.in_(sorted(set(tickers))),
            models.BarDaily.session_date >= since,
            models.BarDaily.session_date <= until,
        )
        .order_by(models.BarDaily.session_date)
    )
    bars: dict[str, list[exits.Bar]] = defaultdict(list)
    for ticker, day, o, h, low, c in rows:
        bars[ticker].append(exits.Bar(day, float(o), float(h), float(low), float(c)))
    return bars


def _positions_by_idea(session: Session, idea_ids: Iterable[int]) -> dict[int, models.Position]:
    """The position that carried each idea: the real one if the user bought it, else
    the shadow. Cancelled ones do not count."""
    chosen: dict[int, models.Position] = {}
    for position in session.scalars(
        select(models.Position).where(models.Position.idea_id.in_(list(idea_ids)))
    ):
        if is_voided(position):
            continue
        current = chosen.get(position.idea_id)
        if current is None or (current.is_shadow and not position.is_shadow):
            chosen[position.idea_id] = position
    return chosen


def update_outcomes(session: Session, config: AppConfig) -> dict[str, int]:
    """Work out the outcome of every idea not decided yet. Returns how many ideas
    ended in each status this time."""
    pending = list(
        session.scalars(
            select(models.Idea).where(
                models.Idea.stop.is_not(None),
                models.Idea.entry_max.is_not(None),
                models.Idea.targets.is_not(None),
                # Not decided yet, or decided but its trade still running (no final R).
                (models.Idea.outcome.is_(None))
                | (models.Idea.outcome == OPEN)
                | ((models.Idea.outcome != NOT_FILLED) & models.Idea.outcome_r.is_(None)),
            )
        )
    )
    if not pending:
        return {}
    today = clock.market_date(clock.now())
    bars = _bars_by_ticker(
        session, (i.ticker for i in pending), min(i.plan_date for i in pending), today
    )
    positions = _positions_by_idea(session, (i.id for i in pending))
    fills = fills_of(session, (p.id for p in positions.values()))
    counts: dict[str, int] = defaultdict(int)
    for idea in pending:
        own = bars.get(idea.ticker, [])
        position = positions.get(idea.id)
        if position is not None:
            entry_price, entry_day = position.avg_price, clock.market_date(position.opened_at)
            stop = position.avg_price - position.initial_r
        else:
            plan_bar = next((bar for bar in own if bar.day == idea.plan_date), None)
            if plan_bar is None:
                if idea.plan_date < today and any(bar.day > idea.plan_date for bar in own):
                    idea.outcome = NOT_FILLED  # no bar on the plan's day: no trade
                    counts[NOT_FILLED] += 1
                continue
            entry_price, _ = exits.theoretical_entry(idea.entry_max, idea.stop, plan_bar)
            if entry_price is None:
                idea.outcome, idea.outcome_day = NOT_FILLED, idea.plan_date
                counts[NOT_FILLED] += 1
                continue
            entry_day, stop = idea.plan_date, idea.stop
        outcome = evaluate(
            entry_price=entry_price,
            entry_day=entry_day,
            stop=stop,
            targets=list(idea.targets),
            horizon_days=idea.horizon_days or DEFAULT_HORIZON_DAYS,
            bars=own,
            config=config,
            atr=(idea.details or {}).get("atr"),
        )
        if position is not None and position.state == "CLOSED":
            own_fills = fills.get(position.id, [])
            bought = sum(f.qty for f in own_fills if f.side == "buy")
            if bought > 0:  # the real result of a closed position wins
                outcome = Outcome(
                    outcome.status if outcome.status != OPEN else EXPIRED,
                    outcome.hit if outcome.hit is not None else False,
                    net_result(own_fills) / (position.initial_r * bought),
                    outcome.best_r,
                    outcome.entry_day,
                    outcome.resolved_day or clock.market_date(position.closed_at),
                )
        idea.outcome, idea.outcome_hit = outcome.status, outcome.hit
        idea.outcome_r = round(outcome.net_r, 4) if outcome.net_r is not None else None
        idea.outcome_best_r = outcome.best_r
        idea.outcome_day = outcome.resolved_day
        counts[outcome.status] += 1
    return dict(counts)


def missed_opportunities(session: Session, *, since: date, min_r: float = 2.0) -> list[dict]:
    """ "NO HOY" ideas whose price went on to reach +2R: what the rules left out."""
    rows = session.scalars(
        select(models.Idea)
        .where(
            models.Idea.verdict == "NO_HOY",
            models.Idea.plan_date >= since,
            models.Idea.outcome_best_r >= min_r,
        )
        .order_by(models.Idea.outcome_best_r.desc())
    )
    return [
        {
            "idea_id": idea.id,
            "plan_date": idea.plan_date.isoformat(),
            "ticker": idea.ticker,
            "setup": idea.setup,
            "best_r": round(idea.outcome_best_r, 2),
            "reason": idea.reason,
        }
        for idea in rows
    ]


def as_mapping(outcome: Outcome) -> Mapping[str, object]:
    return {
        "status": outcome.status,
        "hit": outcome.hit,
        "net_r": outcome.net_r,
        "best_r": outcome.best_r,
    }
