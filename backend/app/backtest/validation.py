from collections import Counter
from dataclasses import dataclass, replace

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Instrument
from ..signals.indicators import add_indicators
from ..signals.loader import load_candles
from ..signals.params import Params
from ..signals.setups import find_signals
from .costs import Costs
from .report import compute_metrics
from .simulator import UNCONSTRAINED, Budget, simulate_stock

IN_SAMPLE_END = "2024-12-31"        # in-sample: from the start of the window to here
OUT_OF_SAMPLE_START = "2025-01-01"  # out-of-sample: from here to the latest data


@dataclass(frozen=True)
class Variant:
    name: str
    params: Params
    max_hold: int | None = None   # time stop in trading days, None = no time stop


def default_variants() -> list[Variant]:
    base = Params(target_mode="fixed_r")
    return [
        Variant("swing_high", Params(target_mode="swing_high")),
        Variant("fixed_r_2.0", base),
        Variant("fixed_r_2.5", replace(base, target_r=2.5)),
        Variant("fixed_r_3.0", replace(base, target_r=3.0)),
        Variant("fixed_r_2.0_hold20", base, 20),
        Variant("fixed_r_2.0_hold40", base, 40),
        Variant("fixed_r_2.0_hold60", base, 60),
    ]


def period_bounds(period: str, data_start: pd.Timestamp):
    if period == "is":
        return data_start, pd.Timestamp(IN_SAMPLE_END)
    if period == "oos":
        return pd.Timestamp(OUT_OF_SAMPLE_START), None
    raise ValueError("period must be 'is' or 'oos'")


def run_variants(db: Session, variants: list[Variant], period: str, costs: Costs,
                 budget: Budget = UNCONSTRAINED, years: int = 5):
    """Trades for every variant in one period. Indicators are computed once per stock."""
    index_df = add_indicators(load_candles(db, "NIFTY50"))
    data_start = index_df.index[-1] - pd.DateOffset(years=years)
    start, end = period_bounds(period, data_start)

    stocks = db.scalars(
        select(Instrument)
        .where(Instrument.kind == "stock", Instrument.active.is_(True))
        .order_by(Instrument.symbol)
    ).all()

    trades: dict[str, list] = {v.name: [] for v in variants}
    skipped: dict[str, Counter] = {v.name: Counter() for v in variants}
    for inst in stocks:
        df = add_indicators(load_candles(db, inst.symbol))
        if df.empty:
            continue
        for v in variants:
            _, plan = find_signals(df, index_df, v.params)
            t, sk = simulate_stock(inst.symbol, df, plan, v.params, costs, budget,
                                   start=start, end=end, max_hold=v.max_hold)
            trades[v.name].extend(t)
            skipped[v.name].update(sk)
    return {k: pd.DataFrame(v) for k, v in trades.items()}, skipped, (start, end)


def print_variant_table(results: dict, variants: list[Variant], period: str, bounds) -> None:
    start, end = bounds
    label = "IN-SAMPLE" if period == "is" else "OUT-OF-SAMPLE"
    print(f"{label}: signals from {start.date()} to {end.date() if end is not None else 'the latest data'}\n")
    head = (f"{'variant':<20}{'trades':>7}{'win%':>7}{'net R/trade':>14}{'gross R':>9}"
            f"{'PF':>6}{'maxDD(R)':>10}{'hold':>6}")
    print(head)
    print("-" * len(head))
    for v in variants:
        m = compute_metrics(results[v.name])
        if m["trades"] == 0:
            print(f"{v.name:<20}{0:>7}")
            continue
        pf = m["profit_factor"]
        net = f"{m['expectancy_net_r']:+.3f}+-{m['expectancy_se']:.3f}"
        print(f"{v.name:<20}{m['trades']:>7}{m['win_rate'] * 100:>6.1f}%{net:>14}"
              f"{m['expectancy_gross_r']:>+9.3f}{('inf' if pf == float('inf') else f'{pf:.2f}'):>6}"
              f"{m['max_drawdown_r']:>10.1f}{m['hold_mean']:>6.1f}")
    print("\nnet R/trade is shown as value +- one standard error. Trades overlap in time, so the real "
          "uncertainty is larger.")