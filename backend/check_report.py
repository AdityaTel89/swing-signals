import math

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.backtest.report import compute_metrics, print_metrics
from app.backtest.store import list_runs, load_run, save_run
from app.db import Base


def close_to(a, b, tol=1e-9):
    assert abs(a - b) < tol, f"{a} != {b}"


def make():
    d = pd.to_datetime
    rows = [
        # entry, exit, net, r_net, r_gross, hold, reason
        ("2023-01-02", "2023-01-10", 200.0, 2.0, 2.1, 5, "target"),
        ("2023-02-01", "2023-02-03", -100.0, -1.0, -0.9, 2, "stop"),
        ("2024-03-01", "2024-03-05", -100.0, -1.0, -0.9, 3, "stop"),
        ("2024-04-01", "2024-06-20", 200.0, 2.0, 2.1, 80, "target"),
    ]
    return pd.DataFrame(
        {
            "symbol": ["A", "B", "C", "D"],
            "signal_date": d([r[0] for r in rows]) - pd.Timedelta(days=1),
            "entry_date": d([r[0] for r in rows]),
            "exit_date": d([r[1] for r in rows]),
            "exit_reason": [r[6] for r in rows],
            "qty": [10, 10, 10, 10],
            "entry_fill": [100.0] * 4, "stop": [95.0] * 4, "exit_price": [110.0, 95.0, 95.0, 110.0],
            "holding_days": [r[5] for r in rows],
            "risk_amount": [100.0] * 4,
            "gross": [210.0, -90.0, -90.0, 210.0], "slippage": [5.0] * 4, "fees": [5.0] * 4,
            "net": [r[2] for r in rows], "r_net": [r[3] for r in rows], "r_gross": [r[4] for r in rows],
        }
    )


t = make()
m = compute_metrics(t)

assert m["trades"] == 4
close_to(m["win_rate"], 0.5)
close_to(m["avg_win_r"], 2.0)
close_to(m["avg_loss_r"], -1.0)
close_to(m["breakeven_win_rate"], 1 / 3)             # 1 / (2 + 1)
close_to(m["expectancy_net_r"], 0.5)
close_to(m["expectancy_gross_r"], 0.6)
close_to(m["cost_drag_r"], 0.1)
close_to(m["profit_factor"], 2.0)                     # 400 / 200
close_to(m["total_net"], 200.0)
close_to(m["fees"], 20.0)
# exit order R: +2, -1, -1, +2 -> cumulative 2, 1, 0, 2 -> peak 2 -> deepest drawdown -2
close_to(m["max_drawdown_r"], -2.0)
# standard error: sd of [2,-1,-1,2] is sqrt(3), so SE is sqrt(3)/2
close_to(m["expectancy_se"], math.sqrt(3) / 2)
close_to(m["expectancy_low"], 0.5 - 1.96 * math.sqrt(3) / 2)
assert m["hold_max"] == 80 and m["hold_over_60"] == 1
close_to(m["hold_median"], 4.0)
assert m["exit_reasons"] == {"target": 2, "stop": 2}
assert m["by_year"][2023]["trades"] == 2 and abs(m["by_year"][2023]["expectancy_r"] - 0.5) < 1e-9
assert m["by_year"][2024]["trades"] == 2

# a run with no losing trade has no profit-factor denominator, and does not crash
only_wins = t[t["net"] > 0].copy()
mw = compute_metrics(only_wins)
assert mw["profit_factor"] == float("inf") and mw["avg_loss_r"] == 0.0

# an empty run is handled
assert compute_metrics(t.iloc[0:0])["trades"] == 0
print_metrics(m, "test run", {"gap_above_max_buy": 1})
print_metrics(compute_metrics(t.iloc[0:0]), "empty")

# Save and load round trip in an in-memory database, including a non-finite number in the summary
engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
with Session(engine) as db:
    summary = dict(m, odd=float("nan"))
    run_id = save_run(db, "unconstrained", "test", "fixed_r", {"p": {"a": 1}}, 5,
                      pd.Timestamp("2026-11-27").date(), summary, t)
    run_id2 = save_run(db, "unconstrained", "test2", "swing_high", {}, 5,
                       pd.Timestamp("2026-11-27").date(), compute_metrics(only_wins), only_wins)
    assert [r.id for r in list_runs(db)] == [run_id2, run_id]
    run, back = load_run(db, run_id)
    assert run.trade_count == 4 and len(back) == 4 and run.target_mode == "fixed_r"
    m2 = compute_metrics(back)
    for k in ("win_rate", "expectancy_net_r", "profit_factor", "max_drawdown_r", "expectancy_se"):
        close_to(m[k], m2[k], 1e-9)
    assert load_run(db, 999) == (None, None)

print("All report checks passed.")