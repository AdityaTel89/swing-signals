import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Instrument
from .indicators import add_indicators
from .loader import load_candles
from .params import Params
from .setups import find_signals


def run_pullback_stats(db: Session, p: Params = Params(), years: int = 5) -> None:
    index_df = add_indicators(load_candles(db, "NIFTY50"))
    start = index_df.index[-1] - pd.DateOffset(years=years)
    window_days = int((index_df.index >= start).sum())

    stocks = db.scalars(
        select(Instrument).where(Instrument.kind == "stock", Instrument.active.is_(True))
    ).all()

    dates, per_stock = [], {}
    for inst in stocks:
        df = add_indicators(load_candles(db, inst.symbol))
        if df.empty:
            continue
        _, plan = find_signals(df, index_df, p)
        hits = plan.index[plan["signal"] & (plan.index >= start)]
        if len(hits):
            per_stock[inst.symbol] = len(hits)
            dates.extend(hits)

    if not dates:
        print("No signals found with these rules.")
        return

    s = pd.Series(dates)
    per_day = s.value_counts()
    print(f"Window: last {years} years ({window_days} trading days)")
    print(f"Total signals: {len(s)}  |  average per trading day: {len(s) / window_days:.2f}")
    print(f"Days with at least one signal: {len(per_day)}  |  busiest day: {per_day.max()}")
    print("\nSignals by year:")
    print(s.dt.year.value_counts().sort_index().to_string())
    top = sorted(per_stock.items(), key=lambda kv: -kv[1])[:10]
    print("\nMost frequent stocks:", ", ".join(f"{k} ({v})" for k, v in top))