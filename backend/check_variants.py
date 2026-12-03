import pandas as pd

from app.backtest.costs import Costs
from app.backtest.simulator import UNCONSTRAINED, simulate_stock
from app.backtest.validation import default_variants, period_bounds
from app.signals.params import Params

P, COSTS = Params(), Costs()
FLAT = (100, 100, 100, 100)  # open, high, low, close


def build(candles, signals):
    """Every signal has entry 100, stop 95, target 110, so max_buy is 101.25."""
    dates = pd.bdate_range("2024-01-01", periods=len(candles))
    df = pd.DataFrame(candles, columns=["open", "high", "low", "close"], index=dates)
    plan = pd.DataFrame({"entry": 100.0, "stop": 95.0, "target": 110.0, "rr": 2.0}, index=dates)
    plan["signal"] = False
    for i in signals:
        plan.iloc[i, plan.columns.get_loc("signal")] = True
    return df, plan


def run(candles, signals, **kw):
    df, plan = build(candles, signals)
    trades, skipped = simulate_stock("TEST", df, plan, P, COSTS, UNCONSTRAINED, **kw)
    return df, trades, skipped


quiet = [FLAT, (100, 101, 99, 100), (100, 102, 99, 101), (100, 102, 99, 103), (100, 102, 99, 104), (100, 102, 99, 105)]

# 1. No time stop: the trade is still open at the end of the data
df, t, s = run(quiet, [0])
assert t[0]["exit_reason"] == "end_of_data" and t[0]["holding_days"] == 4

# 2. Time stop of 2 days: exit at the close of the second day after entry
df, t, s = run(quiet, [0], max_hold=2)
assert t[0]["exit_reason"] == "time_stop" and t[0]["exit_price"] == 103
assert t[0]["holding_days"] == 2 and t[0]["exit_date"] == df.index[3]

# 3. A stop or target reached before the time stop still wins
df, t, s = run([FLAT, (100, 101, 99, 100), (100, 111, 99, 110), (100, 102, 99, 103)], [0], max_hold=5)
assert t[0]["exit_reason"] == "target" and t[0]["holding_days"] == 1
df, t, s = run([FLAT, (100, 101, 99, 100), (100, 101, 94, 95), (100, 102, 99, 103)], [0], max_hold=5)
assert t[0]["exit_reason"] == "stop"

# 4. On the time-stop day itself, a stop or target hit that day takes priority over the time exit
df, t, s = run([FLAT, (100, 101, 99, 100), (100, 102, 99, 101), (100, 112, 99, 105)], [0], max_hold=2)
assert t[0]["exit_reason"] == "target" and t[0]["exit_price"] == 110

# 5. A time stop frees the stock for a later signal (one position per stock)
candles = [FLAT, (100, 101, 99, 100), (100, 102, 99, 101), (100, 102, 99, 103), (100, 102, 99, 104), (100, 111, 99, 110)]
df, t, s = run(candles, [0, 3], max_hold=2)
assert [x["exit_reason"] for x in t] == ["time_stop", "target"], [x["exit_reason"] for x in t]
assert t[1]["entry_date"] == df.index[4]

# 6. Variants: names are unique, the target rules differ, time stops are set
names = [v.name for v in default_variants()]
assert len(names) == len(set(names)) == 7
v = {x.name: x for x in default_variants()}
assert v["swing_high"].params.target_mode == "swing_high"
assert v["fixed_r_2.5"].params.target_r == 2.5 and v["fixed_r_3.0"].params.target_r == 3.0
assert v["fixed_r_2.0_hold40"].max_hold == 40 and v["fixed_r_2.0"].max_hold is None
# every fixed_r variant keeps reward:risk at or above the minimum of 2
assert all(x.params.target_r >= x.params.min_rr for x in v.values() if x.params.target_mode == "fixed_r")

# 7. Period bounds
start = pd.Timestamp("2021-12-01")
assert period_bounds("is", start) == (start, pd.Timestamp("2024-12-31"))
assert period_bounds("oos", start) == (pd.Timestamp("2025-01-01"), None)

print("All variant checks passed.")