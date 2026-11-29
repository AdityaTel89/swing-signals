import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Instrument
from .filters import market_ok
from .indicators import add_indicators
from .loader import load_candles
from .params import Params
from .setups import find_signals

BASE = [
    "enough_history", "no_recent_shock", "liquid", "above_sma50", "above_sma200",
    "sma50_rising", "sma200_rising", "higher_high", "higher_low", "market_ok",
]
SETUP = [
    "pullback_depth", "touched_ema20", "rsi_in_zone",
    "volume_dried_up", "bullish_trigger", "stop_distance_ok", "reward_risk_ok",
]


def run_diagnose(db: Session, p: Params = Params(), years: int = 5) -> None:
    index_df = add_indicators(load_candles(db, "NIFTY50"))
    start = index_df.index[-1] - pd.DateOffset(years=years)

    mk = market_ok(index_df, p, index_df.index)
    mk = mk[mk.index >= start]
    print("Market filter ON, % of trading days by year:")
    print((mk.groupby(mk.index.year).mean() * 100).round(0).astype(int).to_string())

    stocks = db.scalars(
        select(Instrument).where(Instrument.kind == "stock", Instrument.active.is_(True))
    ).all()

    total = base_days = 0
    individual = {c: 0 for c in BASE}
    steps = {c: 0 for c in SETUP}
    for inst in stocks:
        df = add_indicators(load_candles(db, inst.symbol))
        if df.empty:
            continue
        checks, _ = find_signals(df, index_df, p)
        checks = checks[checks.index >= start]
        total += len(checks)
        for c in BASE:
            individual[c] += int(checks[c].sum())
        alive = checks[BASE].all(axis=1)
        base_days += int(alive.sum())
        for c in SETUP:
            alive = alive & checks[c]
            steps[c] += int(alive.sum())

    print(f"\nStock-days examined: {total:,}")
    print("\nEach trend/eligibility/market check on its own (% of stock-days passing):")
    for c in BASE:
        print(f"  {c:<18}{individual[c] / total * 100:5.1f}%")
    print(f"\nPassing ALL of those: {base_days:,} stock-days ({base_days / total * 100:.1f}%)")
    print("\nThen adding the pullback rules one at a time (stock-days left):")
    for c in SETUP:
        print(f"  + {c:<18}{steps[c]:>8,}")