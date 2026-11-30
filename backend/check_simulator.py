import pandas as pd

from app.backtest.costs import Costs, round_trip
from app.backtest.simulator import UNCONSTRAINED, simulate_stock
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


# 1. Target hit on day 2: exit at the target, P&L matches the cost model
df, t, s = run([FLAT, (100.5, 103, 99, 102), (103, 111, 102, 110)], [0])
assert len(t) == 1 and t[0]["exit_reason"] == "target" and t[0]["exit_price"] == 110
assert t[0]["entry_date"] == df.index[1] and t[0]["exit_date"] == df.index[2]
assert abs(t[0]["net"] - round_trip(100.5, 110, t[0]["qty"], COSTS)["net"]) < 1e-6
assert t[0]["r_net"] > 0
assert t[0]["risk_amount"] <= 100_000 + 1e-6 and t[0]["position_value"] <= 5_000_000 + 1e-6

# 2. Stop hit on the entry day
df, t, s = run([FLAT, (100, 101, 94, 95), (95, 96, 94, 95)], [0])
assert t[0]["exit_reason"] == "stop" and t[0]["exit_price"] == 95 and t[0]["holding_days"] == 0
assert t[0]["r_net"] < 0

# 3. Stop and target both inside one candle: the stop wins
df, t, s = run([FLAT, (100, 111, 94, 100)], [0])
assert t[0]["exit_reason"] == "stop_both" and t[0]["exit_price"] == 95

# 4. Gap down through the stop on a later day: fills at the open, worse than the stop
df, t, s = run([FLAT, (100, 101, 99, 100), (92, 93, 90, 91)], [0])
assert t[0]["exit_reason"] == "stop_gap" and t[0]["exit_price"] == 92

# 5. Gap up through the target: fills at the open
df, t, s = run([FLAT, (100, 101, 99, 100), (115, 118, 114, 116)], [0])
assert t[0]["exit_reason"] == "target_gap" and t[0]["exit_price"] == 115

# 6. Open above max_buy (101.25): no trade
df, t, s = run([FLAT, (102, 103, 101, 102), (102, 103, 101, 102)], [0])
assert t == [] and s["gap_above_max_buy"] == 1

# 7. Open at or below the stop: no trade
df, t, s = run([FLAT, (94, 95, 93, 94), (94, 95, 93, 94)], [0])
assert t == [] and s["open_below_stop"] == 1

# 8. Still open at the end of the data: closes at the last close
df, t, s = run([FLAT, (100, 101, 99, 100), (100, 102, 98, 101)], [0])
assert t[0]["exit_reason"] == "end_of_data" and t[0]["exit_price"] == 101
assert t[0]["exit_date"] == df.index[-1]

# 9. A signal on the last candle has no next candle to enter on
df, t, s = run([FLAT, FLAT], [1])
assert t == [] and s["no_next_candle"] == 1

# 10. One position per stock: signals on days 2 and 3 fall inside the open trade;
#     the signal on day 4 (the exit day) can enter on day 5
candles = [
    FLAT,
    (100, 101, 99, 100),   # 1: entry
    (100, 102, 99, 101),   # 2
    (100, 102, 99, 101),   # 3
    (100, 101, 94, 95),    # 4: stop hit
    (100, 111, 99, 110),   # 5: second trade enters and hits the target
]
df, t, s = run(candles, [0, 2, 3, 4])
assert len(t) == 2 and s["position_open"] == 2
assert t[0]["exit_reason"] == "stop" and t[1]["exit_reason"] == "target"
assert t[1]["entry_date"] == df.index[5]

# 11. Signals before `start` are ignored
df, plan = build([FLAT, (100, 101, 99, 100), (100, 111, 99, 110)], [0])
t, s = simulate_stock("TEST", df, plan, P, COSTS, UNCONSTRAINED, start=df.index[1])
assert t == [] and not s

print("All simulator checks passed.")