import numpy as np
import pandas as pd

from app.backtest.costs import Costs, round_trip
from app.backtest.portfolio import (Portfolio, candidates_for_stock, equity_curve,
                                    simulate_portfolio)
from app.backtest.simulator import UNCONSTRAINED, simulate_stock
from app.signals.params import Params

P, COSTS = Params(), Costs()
FLAT = (100, 100, 100, 100)


def build(candles, signals):
    dates = pd.bdate_range("2024-01-01", periods=len(candles))
    df = pd.DataFrame(candles, columns=["open", "high", "low", "close"], index=dates)
    df["volume"] = 1000
    plan = pd.DataFrame({"entry": 100.0, "stop": 95.0, "target": 110.0, "rr": 2.0}, index=dates)
    plan["signal"] = False
    for i in signals:
        plan.iloc[i, plan.columns.get_loc("signal")] = True
    return df, plan


def close_to(a, b, tol=1e-6):
    assert abs(a - b) < tol, f"{a} != {b}"


# A. Overlapping signals on one stock: simulate_stock keeps one, candidates keep both
candles = [FLAT, (100, 101, 99, 100), (100, 102, 99, 101), (100, 102, 99, 101),
           (100, 101, 94, 95), (100, 111, 99, 110)]
df, plan = build(candles, [0, 2])
trades, _ = simulate_stock("T", df, plan, P, COSTS, UNCONSTRAINED)
cands, sk = candidates_for_stock("T", df, plan, P)
assert len(trades) == 1 and len(cands) == 2, (len(trades), len(cands))
assert cands[0]["exit_reason"] == "stop" and cands[1]["exit_reason"] == "stop"

# B. Skip reasons in the candidate builder
df, plan = build([FLAT, (102, 103, 101, 102), FLAT], [0])
cands, sk = candidates_for_stock("T", df, plan, P)
assert cands == [] and sk["gap_above_max_buy"] == 1
df, plan = build([FLAT, (94, 95, 93, 94), FLAT], [0])
cands, sk = candidates_for_stock("T", df, plan, P)
assert cands == [] and sk["open_below_stop"] == 1
df, plan = build([FLAT, FLAT], [1])
cands, sk = candidates_for_stock("T", df, plan, P)
assert cands == [] and sk["no_next_candle"] == 1

# C. Factor is taken at the entry date and defaults to 1.0
df, plan = build([FLAT, (100, 101, 99, 100), (100, 111, 99, 110)], [0])
fac = pd.Series([1.0, 5.0, 5.0], index=df.index)
c1, _ = candidates_for_stock("T", df, plan, P, fac)
c0, _ = candidates_for_stock("T", df, plan, P)
assert c1[0]["factor"] == 5.0 and c0[0]["factor"] == 1.0

# D. start filter drops earlier signals
df, plan = build([FLAT, (100, 101, 99, 100), (100, 111, 99, 110)], [0])
c, _ = candidates_for_stock("T", df, plan, P, start=df.index[1])
assert c == []

# E. With ample capital, portfolio trade == simulate_stock trade (same exit, same net, same R)
df, plan = build([FLAT, (100.5, 103, 99, 102), (103, 111, 102, 110)], [0])
st, _ = simulate_stock("T", df, plan, P, COSTS, UNCONSTRAINED)
cands, _ = candidates_for_stock("T", df, plan, P)
pt, _ = simulate_portfolio(cands, Portfolio(capital=10_000_000.0, max_positions=5), COSTS)
assert len(st) == len(pt) == 1
for k in ("exit_date", "exit_reason", "qty", "net", "r_net", "r_gross", "fees", "slippage"):
    a, b = st[0][k], pt[0][k]
    if isinstance(a, (int, float)):
        close_to(a, b, 1e-6)
    else:
        assert a == b, (k, a, b)

# F. Equity curve: flat before entry, marked to market while open, capital + net after exit
df, plan = build([FLAT, (100, 101, 99, 100), (100, 105, 99, 104), (104, 111, 103, 110), FLAT, FLAT], [0])
cands, _ = candidates_for_stock("T", df, plan, P)
pf = Portfolio(capital=100_000.0, max_positions=2)
trades, _ = simulate_portfolio(cands, pf, COSTS)
t = trades[0]
eq = equity_curve(trades, {"T": df["close"]}, df.index, pf.capital)
assert eq.iloc[0] == pf.capital
assert eq.iloc[1] < pf.capital  # entry fill 100.05 vs close 100: slightly negative
close_to(eq.iloc[2], pf.capital + t["qty"] * (104 - t["entry_fill"]))
close_to(eq.iloc[3], pf.capital + t["net"])
close_to(eq.iloc[5], pf.capital + t["net"])

# G. Random candidates: position limits, no same-stock overlap, risk and cap respected
rng = np.random.default_rng(1)
days = pd.bdate_range("2024-01-01", periods=200)
cs = []
for n in range(300):
    e = int(rng.integers(1, 180)); x = min(199, e + int(rng.integers(0, 25)))
    price = float(rng.uniform(50, 800)); stop = price * float(rng.uniform(0.93, 0.98))
    cs.append({"symbol": f"S{int(rng.integers(0, 40))}", "signal_date": days[e - 1], "entry_date": days[e],
               "exit_date": days[x], "open": price, "stop": stop, "target": price * 1.1,
               "exit_price": float(rng.choice([stop, price * 1.1])), "exit_reason": "x",
               "holding_days": x - e, "factor": 1.0})
for cap, mp in [(10_000, 2), (50_000, 3), (1_000_000, 5)]:
    for seed in range(5):
        tr, sk = simulate_portfolio(cs, Portfolio(capital=cap, max_positions=mp), COSTS, seed)
        ev = sorted(tr, key=lambda t: t["entry_date"])
        for i, a in enumerate(ev):
            live = [b for b in ev[:i] if b["exit_date"] >= a["entry_date"]]
            assert len(live) < mp, "too many open positions"
            assert all(b["symbol"] != a["symbol"] for b in live), "same stock held twice"
        eq = equity_curve(tr, {s: pd.Series(100.0, index=days) for s in {t["symbol"] for t in tr}}, days, cap)
        close_to(eq.iloc[-1], cap + sum(t["net"] for t in tr), 1e-6)
        assert all(t["risk_amount"] <= t["target_risk"] + 1e-6 for t in tr)
        # position cap is 50% of equity at entry; target_risk is 1% of that equity
        assert all(t["position_value"] <= 50 * t["target_risk"] + 1e-6 for t in tr)

print("All extra portfolio checks passed.")