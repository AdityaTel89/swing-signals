import pandas as pd

from app.backtest.costs import Costs
from app.backtest.portfolio import Portfolio, simulate_portfolio

COSTS = Costs()
D = pd.bdate_range("2024-01-01", periods=20)


def cand(sym, entry, exit_, open_=100.0, stop=95.0, exit_price=110.0):
    return {
        "symbol": sym, "signal_date": D[entry - 1], "entry_date": D[entry], "exit_date": D[exit_],
        "open": open_, "stop": stop, "target": exit_price, "exit_price": exit_price,
        "exit_reason": "target", "holding_days": exit_ - entry, "factor": 1.0,
    }


def run(cands, **kw):
    return simulate_portfolio(cands, Portfolio(**kw), COSTS, seed=0)


# 1. Three signals on one day, two slots: two taken, one skipped
t, s = run([cand("A", 1, 5), cand("B", 1, 5), cand("C", 1, 5)], max_positions=2)
assert len(t) == 2 and s["max_positions"] == 1

# 2. A slot does NOT free on its exit day; it frees the next day
t, s = run([cand("A", 1, 3), cand("B", 3, 6), cand("C", 4, 6)], max_positions=1)
assert [x["symbol"] for x in t] == ["A", "C"] and s["max_positions"] == 1

# 3. Same stock cannot be held twice
t, s = run([cand("A", 1, 8), cand("A", 3, 9)], max_positions=2)
assert len(t) == 1 and s["position_open"] == 1

# 4. Price too high for the risk budget: zero shares, counted as unaffordable
t, s = run([cand("MRF", 1, 5, open_=6000.0, stop=5900.0, exit_price=6200.0)])
assert t == [] and s["unaffordable"] == 1

# 5. Cash runs out: two big positions, then a third that sizes fine but cannot be paid for
t, s = run(
    [cand("A", 1, 9), cand("B", 1, 9), cand("C", 2, 9, open_=300.0, stop=285.0, exit_price=330.0)],
    risk_pct=5.0, max_positions=3,
)
assert len(t) == 2 and s["insufficient_cash"] == 1

# 6. Whole shares, and actual risk never exceeds the target risk
t, s = run([cand("A", 1, 5)])
assert isinstance(t[0]["qty"], int) and t[0]["risk_amount"] <= t[0]["target_risk"] + 1e-6
assert t[0]["position_value"] <= 5_000 + 1e-6

# 7. As-traded factor: a 5x split later means the old price was 5x higher, so fewer shares
a = cand("A", 1, 5); b = dict(a, factor=5.0)
qa = run([a])[0][0]["qty"]; qb = run([b])[0][0]["qty"]
assert qb < qa

print("All portfolio checks passed.")