from collections import Counter
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..signals.params import Params
from ..signals.sizing import size_position
from .costs import Costs, buy_fill, round_trip


@dataclass(frozen=True)
class Budget:
    capital: float
    risk_pct: float = 1.0
    max_position_pct: float = 50.0


# Large notional capital (Rs 1 crore): judges the strategy itself, apart from affordability.
UNCONSTRAINED = Budget(capital=10_000_000.0)


def _walk(o, h, l, c, j, stop, target, max_hold=None):
    """From the entry candle j onward: returns (exit index, exit price, reason).
    max_hold is an optional time stop: exit at the close max_hold trading days after entry."""
    n = len(o)
    for k in range(j, n):
        if k > j:  # a gap at the open of a later day fills at the open
            if o[k] <= stop:
                return k, o[k], "stop_gap"
            if o[k] >= target:
                return k, o[k], "target_gap"
        if l[k] <= stop:  # if both are hit in one candle, assume the worse outcome
            return k, stop, ("stop_both" if h[k] >= target else "stop")
        if h[k] >= target:
            return k, target, "target"
        if max_hold is not None and k - j >= max_hold:
            return k, c[k], "time_stop"
    return n - 1, c[n - 1], "end_of_data"


def simulate_stock(symbol, df, plan, p: Params, costs: Costs, budget: Budget, start=None, end=None,
                   max_hold=None):
    """Turn the signal days of one stock into trades. Only signals dated between
    `start` and `end` are used; a trade may exit after `end`."""
    o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    entry_ref = plan["entry"].to_numpy(dtype=float)
    stops = plan["stop"].to_numpy(dtype=float)
    targets = plan["target"].to_numpy(dtype=float)
    mask = plan["signal"].to_numpy(dtype=bool)
    if start is not None:
        mask = mask & (df.index >= start)
    if end is not None:
        mask = mask & (df.index <= end)

    dates, n = df.index, len(df)
    trades, skipped = [], Counter()
    last_exit = -1

    for i in np.flatnonzero(mask):
        j = i + 1  # entry is the next candle's open
        if j >= n:
            skipped["no_next_candle"] += 1
            continue
        if j <= last_exit:
            skipped["position_open"] += 1
            continue

        stop, target = stops[i], targets[i]
        max_buy = entry_ref[i] + p.max_chase_risk_frac * (entry_ref[i] - stop)
        open_j = o[j]
        if open_j <= stop:
            skipped["open_below_stop"] += 1
            continue
        if open_j > max_buy:
            skipped["gap_above_max_buy"] += 1
            continue

        fill = buy_fill(open_j, costs)
        sz = size_position(fill, stop, budget.capital, budget.risk_pct, budget.max_position_pct)
        if sz.quantity < 1:
            skipped["unaffordable"] += 1
            continue

        k, exit_price, reason = _walk(o, h, l, c, j, stop, target, max_hold)
        qty = sz.quantity
        rt = round_trip(open_j, exit_price, qty, costs)
        risk_amount = qty * (fill - stop)
        trades.append(
            {
                "symbol": symbol,
                "signal_date": dates[i],
                "entry_date": dates[j],
                "entry_open": float(open_j),
                "entry_fill": float(fill),
                "stop": float(stop),
                "target": float(target),
                "qty": qty,
                "position_value": qty * float(fill),
                "risk_amount": risk_amount,
                "exit_date": dates[k],
                "exit_price": float(exit_price),
                "exit_reason": reason,
                "holding_days": int(k - j),
                "gross": rt["gross"],
                "slippage": rt["slippage"],
                "fees": rt["fees"],
                "net": rt["net"],
                "r_gross": rt["gross"] / risk_amount,
                "r_net": rt["net"] / risk_amount,
            }
        )
        last_exit = k

    return trades, skipped