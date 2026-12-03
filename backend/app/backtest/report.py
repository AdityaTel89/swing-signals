import numpy as np
import pandas as pd


def compute_metrics(trades: pd.DataFrame) -> dict:
    """Every headline number for a set of trades. Needs the columns net, r_net, r_gross,
    fees, slippage, holding_days, exit_reason, entry_date and exit_date."""
    n = len(trades)
    if n == 0:
        return {"trades": 0}

    r = trades["r_net"]
    wins = trades[trades["net"] > 0]
    losses = trades[trades["net"] <= 0]
    avg_win = float(wins["r_net"].mean()) if len(wins) else 0.0
    avg_loss = float(losses["r_net"].mean()) if len(losses) else 0.0
    loss_sum = abs(float(losses["net"].sum()))
    exp = float(r.mean())
    exp_gross = float(trades["r_gross"].mean())
    se = float(r.std(ddof=1) / np.sqrt(n)) if n > 1 else float("nan")

    # Drawdown in R: trades in exit order, cumulative R, the peak includes the starting zero
    ordered = trades.sort_values(["exit_date", "entry_date"])
    cum = ordered["r_net"].cumsum().to_numpy()
    peak = np.maximum.accumulate(np.r_[0.0, cum])[1:]
    max_dd_r = float((cum - peak).min())

    hold = trades["holding_days"]
    by_year = {
        int(y): {
            "trades": int(len(g)),
            "win_rate": float((g["net"] > 0).mean()),
            "expectancy_r": float(g["r_net"].mean()),
        }
        for y, g in trades.groupby(trades["entry_date"].dt.year)
    }
    spread = avg_win - avg_loss
    return {
        "trades": n,
        "win_rate": len(wins) / n,
        "avg_win_r": avg_win,
        "avg_loss_r": avg_loss,
        "breakeven_win_rate": (-avg_loss / spread) if spread > 0 else float("nan"),
        "expectancy_net_r": exp,
        "expectancy_gross_r": exp_gross,
        "cost_drag_r": exp_gross - exp,
        "expectancy_se": se,
        "expectancy_low": exp - 1.96 * se,
        "expectancy_high": exp + 1.96 * se,
        "profit_factor": (float(wins["net"].sum()) / loss_sum) if loss_sum > 0 else float("inf"),
        "total_net": float(trades["net"].sum()),
        "fees": float(trades["fees"].sum()),
        "slippage": float(trades["slippage"].sum()),
        "max_drawdown_r": max_dd_r,
        "hold_mean": float(hold.mean()),
        "hold_median": float(hold.median()),
        "hold_p90": float(hold.quantile(0.9)),
        "hold_max": int(hold.max()),
        "hold_over_60": int((hold > 60).sum()),
        "exit_reasons": trades["exit_reason"].value_counts().to_dict(),
        "by_year": by_year,
    }


def print_metrics(m: dict, title: str, skipped=None) -> None:
    print(f"Backtest: {title}")
    if skipped is not None:
        print(f"Signals skipped: {dict(skipped) if skipped else 'none'}")
    if m["trades"] == 0:
        print("No trades.")
        return
    pf = m["profit_factor"]
    print(f"Trades: {m['trades']}")
    print(
        f"Win rate: {m['win_rate']:.1%} (break-even at these win/loss sizes: {m['breakeven_win_rate']:.1%})   "
        f"average win {m['avg_win_r']:+.2f}R   average loss {m['avg_loss_r']:+.2f}R"
    )
    print(
        f"Expectancy per trade: {m['expectancy_net_r']:+.3f}R after costs, "
        f"{m['expectancy_gross_r']:+.3f}R before costs   (cost drag {m['cost_drag_r']:.3f}R)"
    )
    print(
        f"  rough 95% range for the after-cost figure: {m['expectancy_low']:+.3f}R to {m['expectancy_high']:+.3f}R "
        "(trades are correlated, so the true range is wider)"
    )
    print(f"Profit factor: {'n/a (no losses)' if pf == float('inf') else f'{pf:.2f}'}")
    print(f"Max drawdown: {m['max_drawdown_r']:.1f}R (trades in exit order, in R; not a portfolio drawdown)")
    print(
        f"Holding time (trading days): mean {m['hold_mean']:.1f}, median {m['hold_median']:.0f}, "
        f"90th percentile {m['hold_p90']:.0f}, longest {m['hold_max']}, over 60 days: {m['hold_over_60']}"
    )
    print(f"Costs: fees Rs {m['fees']:,.0f} + slippage Rs {m['slippage']:,.0f}")
    print("\nExit reasons:")
    for k, v in m["exit_reasons"].items():
        print(f"  {k:<12}{v}")
    print("\nBy entry year:")
    print(f"  {'year':<6}{'trades':>7}{'win_rate':>10}{'expectancy_R':>14}")
    for y, d in sorted(m["by_year"].items()):
        print(f"  {y:<6}{d['trades']:>7}{d['win_rate']:>10.1%}{d['expectancy_r']:>+14.3f}")