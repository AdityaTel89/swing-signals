from collections import Counter

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Instrument
from ..signals.indicators import add_indicators
from ..signals.loader import load_candles
from ..signals.params import Params
from ..signals.setups import find_signals
from .costs import Costs
from .simulator import Budget, simulate_stock


def run_backtest(
    db: Session, p: Params, costs: Costs, budget: Budget, years: int = 5
) -> tuple[pd.DataFrame, Counter]:
    """Signals from the last `years` years; earlier data only warms up the indicators."""
    index_df = add_indicators(load_candles(db, "NIFTY50"))
    start = index_df.index[-1] - pd.DateOffset(years=years)

    stocks = db.scalars(
        select(Instrument)
        .where(Instrument.kind == "stock", Instrument.active.is_(True))
        .order_by(Instrument.symbol)
    ).all()

    all_trades: list[dict] = []
    skipped: Counter = Counter()
    for inst in stocks:
        df = add_indicators(load_candles(db, inst.symbol))
        if df.empty:
            continue
        _, plan = find_signals(df, index_df, p)
        trades, sk = simulate_stock(inst.symbol, df, plan, p, costs, budget, start=start)
        all_trades.extend(trades)
        skipped.update(sk)
    return pd.DataFrame(all_trades), skipped


def print_summary(trades: pd.DataFrame, skipped: Counter, label: str) -> None:
    print(f"Backtest: {label}")
    print(f"Signals skipped: {dict(skipped) if skipped else 'none'}")
    if trades.empty:
        print("No trades.")
        return

    n = len(trades)
    wins = trades[trades["net"] > 0]
    losses = trades[trades["net"] <= 0]
    loss_sum = abs(losses["net"].sum())
    profit_factor = wins["net"].sum() / loss_sum if loss_sum > 0 else float("inf")
    avg_win = wins["r_net"].mean() if len(wins) else 0.0
    avg_loss = losses["r_net"].mean() if len(losses) else 0.0

    print(f"Trades: {n}")
    print(f"Win rate: {len(wins) / n:.1%}   average win {avg_win:+.2f}R   average loss {avg_loss:+.2f}R")
    print(
        f"Expectancy per trade: {trades['r_net'].mean():+.3f}R after costs, "
        f"{trades['r_gross'].mean():+.3f}R before costs"
    )
    print(f"Profit factor: {profit_factor:.2f}")
    print(
        f"Sum of trade P&L at Rs 1 crore notional sizing: Rs {trades['net'].sum():,.0f} "
        "(not a portfolio return)"
    )
    print(f"Costs: fees Rs {trades['fees'].sum():,.0f} + slippage Rs {trades['slippage'].sum():,.0f}")
    print(
        f"Average holding: {trades['holding_days'].mean():.1f} trading days "
        f"(longest {int(trades['holding_days'].max())})"
    )
    print("\nExit reasons:")
    print(trades["exit_reason"].value_counts().to_string())

    g = trades.groupby(trades["entry_date"].dt.year)
    by_year = pd.DataFrame(
        {
            "trades": g.size(),
            "win_rate": g["net"].apply(lambda s: (s > 0).mean()).round(3),
            "expectancy_R": g["r_net"].mean().round(3),
        }
    )
    print("\nBy entry year:")
    print(by_year.to_string())