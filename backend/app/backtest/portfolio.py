"""Step 4.3: small-capital portfolio simulation.

Pipeline:
  1. candidates_for_stock(): one candidate trade per signal, NO overlap rule and NO sizing.
     (simulate_stock drops signals while a stock is already held; here the portfolio
     decides what is skipped, so a skipped signal never blocks a later one.)
  2. simulate_portfolio(): walks entry days in order, applies max positions, one position
     per stock, cash, whole shares, risk sizing at the as-traded fill price.
  3. equity_curve(): marks open positions to the daily close for a real drawdown.

A slot frees only if exit_date < entry_date (a stop/target is known from that day's
high/low, but entries happen at that day's open).

`factor` = as-traded price / stored (adjusted) price, per date. None means 1.0, which
OVERSTATES affordability for older trades until real factors are plugged in.
"""
from collections import Counter
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Instrument
from ..signals.indicators import add_indicators
from ..signals.loader import load_candles
from ..signals.params import Params
from ..signals.setups import find_signals
from ..signals.sizing import size_position
from .costs import Costs, buy_fill, charges, round_trip, sell_fill
from .simulator import _walk


@dataclass(frozen=True)
class Portfolio:
    capital: float = 10_000.0
    risk_pct: float = 1.0
    max_position_pct: float = 50.0
    max_positions: int = 2


# ----------------------------------------------------------------- candidates
def candidates_for_stock(symbol, df, plan, p: Params, factor=None, start=None, end=None):
    o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    entry_ref = plan["entry"].to_numpy(dtype=float)
    stops = plan["stop"].to_numpy(dtype=float)
    targets = plan["target"].to_numpy(dtype=float)
    mask = plan["signal"].to_numpy(dtype=bool)
    if start is not None:
        mask = mask & (df.index >= start)
    if end is not None:
        mask = mask & (df.index <= end)
    fac = factor.reindex(df.index).ffill().bfill().to_numpy(dtype=float) if factor is not None else None

    dates, n = df.index, len(df)
    out, skipped = [], Counter()
    for i in np.flatnonzero(mask):
        j = i + 1
        if j >= n:
            skipped["no_next_candle"] += 1
            continue
        stop, target = stops[i], targets[i]
        max_buy = entry_ref[i] + p.max_chase_risk_frac * (entry_ref[i] - stop)
        if o[j] <= stop:
            skipped["open_below_stop"] += 1
            continue
        if o[j] > max_buy:
            skipped["gap_above_max_buy"] += 1
            continue
        k, exit_price, reason = _walk(o, h, l, c, j, stop, target)
        out.append(
            {
                "symbol": symbol, "signal_date": dates[i], "entry_date": dates[j],
                "exit_date": dates[k], "open": float(o[j]), "stop": float(stop),
                "target": float(target), "exit_price": float(exit_price),
                "exit_reason": reason, "holding_days": int(k - j),
                "factor": float(fac[j]) if fac is not None else 1.0,
            }
        )
    return out, skipped


def load_candidates(db: Session, p: Params, years: int = 5, factors: dict | None = None):
    index_df = add_indicators(load_candles(db, "NIFTY50"))
    start = index_df.index[-1] - pd.DateOffset(years=years)
    stocks = db.scalars(
        select(Instrument)
        .where(Instrument.kind == "stock", Instrument.active.is_(True))
        .order_by(Instrument.symbol)
    ).all()
    cands, skipped, closes = [], Counter(), {}
    for inst in stocks:
        df = add_indicators(load_candles(db, inst.symbol))
        if df.empty:
            continue
        _, plan = find_signals(df, index_df, p)
        fac = factors.get(inst.symbol) if factors else None
        cs, sk = candidates_for_stock(inst.symbol, df, plan, p, fac, start=start)
        cands.extend(cs)
        skipped.update(sk)
        closes[inst.symbol] = df["close"]
    return cands, skipped, closes, index_df, start


# ------------------------------------------------------------------ portfolio
def simulate_portfolio(cands: list[dict], pf: Portfolio, costs: Costs, seed: int = 0):
    """Ties on the same entry day are broken randomly (there is no score until step 6)."""
    rng = np.random.default_rng(seed)
    by_day: dict = {}
    for c in cands:
        by_day.setdefault(c["entry_date"], []).append(c)

    cash = float(pf.capital)
    open_pos: list[dict] = []
    taken: list[dict] = []
    skipped: Counter = Counter()

    for day in sorted(by_day):
        still = []
        for pos in open_pos:
            if pos["exit_date"] < day:      # strict: same-day exits do not free a slot
                cash += pos["proceeds"]
            else:
                still.append(pos)
        open_pos = still

        day_c = by_day[day]
        for idx in rng.permutation(len(day_c)):
            c = day_c[idx]
            if any(pos["symbol"] == c["symbol"] for pos in open_pos):
                skipped["position_open"] += 1
                continue
            if len(open_pos) >= pf.max_positions:
                skipped["max_positions"] += 1
                continue

            f = c["factor"]
            open_px, stop, exit_px = c["open"] * f, c["stop"] * f, c["exit_price"] * f
            fill = buy_fill(open_px, costs)
            equity = cash + sum(pos["cost"] for pos in open_pos)
            sz = size_position(fill, stop, equity, pf.risk_pct, pf.max_position_pct)
            qty = int(sz.quantity)
            if qty < 1:
                skipped["unaffordable"] += 1
                continue
            qty = min(qty, int(cash // fill))
            while qty >= 1 and qty * fill + charges(qty * fill, "buy", costs) > cash:
                qty -= 1
            if qty < 1:
                skipped["insufficient_cash"] += 1
                continue

            cost = qty * fill + charges(qty * fill, "buy", costs)
            sell_val = qty * sell_fill(exit_px, costs)
            proceeds = sell_val - charges(sell_val, "sell", costs)
            rt = round_trip(open_px, exit_px, qty, costs)
            risk_amount = qty * (fill - stop)
            target_risk = equity * pf.risk_pct / 100
            cash -= cost
            pos = {
                "symbol": c["symbol"], "exit_date": c["exit_date"],
                "cost": cost, "proceeds": proceeds,
            }
            open_pos.append(pos)
            taken.append(
                {
                    "symbol": c["symbol"], "signal_date": c["signal_date"],
                    "entry_date": c["entry_date"], "entry_fill": fill, "stop": stop,
                    "factor": f, "qty": qty, "position_value": qty * fill,
                    "risk_amount": risk_amount, "target_risk": target_risk,
                    "exit_date": c["exit_date"], "exit_price": exit_px,
                    "exit_reason": c["exit_reason"], "holding_days": c["holding_days"],
                    "gross": rt["gross"], "slippage": rt["slippage"], "fees": rt["fees"],
                    "net": rt["net"], "r_net": rt["net"] / risk_amount,
                    "r_gross": rt["gross"] / risk_amount,
                }
            )
    return taken, skipped


def equity_curve(trades: list[dict], closes: dict, dates: pd.DatetimeIndex, capital: float):
    """Realised P&L after each exit, plus unrealised P&L (before costs) while open."""
    eq = pd.Series(float(capital), index=dates)
    for t in trades:
        seg = closes[t["symbol"]].loc[t["entry_date"] : t["exit_date"]]
        if len(seg) > 1:
            unreal = t["qty"] * (seg.iloc[:-1] * t["factor"] - t["entry_fill"])
            idx = unreal.index.intersection(eq.index)
            eq.loc[idx] += unreal.loc[idx]
        eq.loc[t["exit_date"] :] += t["net"]
    return eq


# --------------------------------------------------------------------- report
def _summarize(trades, eq, pf, skipped, costs):
    n = len(trades)
    d = pd.DataFrame(trades)
    final = float(eq.iloc[-1])
    dd = float((eq / eq.cummax() - 1).min())
    return {
        "return_pct": (final / pf.capital - 1) * 100,
        "max_dd_pct": dd * 100,
        "trades": n,
        "exp_r": float(d["r_net"].mean()) if n else 0.0,
        "exp_r_gross": float(d["r_gross"].mean()) if n else 0.0,
        "fees": float(d["fees"].sum()) if n else 0.0,
        "dp": n * costs.dp_charge_sell,
        "slip": float(d["slippage"].sum()) if n else 0.0,
        "undersized": float((d["risk_amount"] < 0.8 * d["target_risk"]).mean()) if n else 0.0,
        "avg_risk": float(d["risk_amount"].mean()) if n else 0.0,
        "skipped": skipped,
    }


def _band(vals, fmt):
    lo, med, hi = np.percentile(vals, [5, 50, 95])
    return f"{fmt.format(med)}   (5th-95th: {fmt.format(lo)} to {fmt.format(hi)})"


def run_portfolio_report(db, p, costs, capitals, risk_pct, max_positions, runs, years, out_dir=None, factors=None):
    cands, cand_skipped, closes, index_df, start = load_candidates(db, p, years, factors)
    dates = index_df.index[index_df.index >= start]
    bench = index_df["close"].loc[start:]
    bh = (bench.iloc[-1] / bench.iloc[0] - 1) * 100

    print(f"Target rule: {p.target_mode}   slippage {costs.slippage_pct}% per side")
    print(f"Candidates (one per signal, no portfolio limits): {len(cands)}")
    print(f"Dropped at entry: {dict(cand_skipped)}")
    print(f"Nifty 50 price index over the same dates: {bh:+.1f}% (no dividends)")
    if factors is None:
        print("WARNING: no as-traded price factors. Affordability is OVERSTATED for older trades.")

    for cap in capitals:
        pf = Portfolio(cap, risk_pct, 50.0, max_positions)
        res, first = [], None
        for seed in range(runs):
            trades, sk = simulate_portfolio(cands, pf, costs, seed)
            eq = equity_curve(trades, closes, dates, cap)
            res.append(_summarize(trades, eq, pf, sk, costs))
            if seed == 0:
                first = trades
        g = lambda k: [r[k] for r in res]
        print(f"\n=== Capital Rs {cap:,.0f} | risk {risk_pct}% (Rs {cap * risk_pct / 100:,.0f}) "
              f"| max {max_positions} positions | {runs} random tie-break runs ===")
        print("Final return:      ", _band(g("return_pct"), "{:+.1f}%"))
        print("Max drawdown:      ", _band(g("max_dd_pct"), "{:.1f}%"))
        print("Trades taken:      ", _band(g("trades"), "{:.0f}"))
        print("Expectancy (net):  ", _band(g("exp_r"), "{:+.3f}R"), "| gross median", f"{np.median(g('exp_r_gross')):+.3f}R")
        print("Avg risk per trade:", _band(g("avg_risk"), "Rs {:.0f}"))
        print("Undersized trades: ", _band([x * 100 for x in g("undersized")], "{:.0f}%"), "(risk < 80% of target: cap or whole-share rounding)")
        print("Fees / DP / slip:  ", f"Rs {np.median(g('fees')):,.0f} / Rs {np.median(g('dp')):,.0f} / Rs {np.median(g('slip')):,.0f} (medians; fees include DP)")
        print(f"Share of runs ending below start: {np.mean([r['return_pct'] < 0 for r in res]):.0%}")
        keys = sorted({k for r in res for k in r["skipped"]})
        print("Skipped (median):  ", {k: int(np.median([r["skipped"].get(k, 0) for r in res])) for k in keys})
        if out_dir is not None and first:
            out_dir.mkdir(exist_ok=True)
            path = out_dir / f"portfolio_{p.target_mode}_{int(cap)}.csv"
            pd.DataFrame(first).to_csv(path, index=False)
            print(f"Seed-0 trades written to {path}")