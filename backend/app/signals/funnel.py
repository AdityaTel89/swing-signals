from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Instrument
from .filters import evaluate_latest, market
from .indicators import add_indicators
from .loader import load_candles
from .params import Params

STAGES = [
    ("fresh data", ["fresh"]),
    ("enough history", ["enough_history"]),
    ("no recent shock", ["no_recent_shock"]),
    ("liquid", ["liquid"]),
    (
        "uptrend",
        ["above_sma50", "above_sma200", "sma50_rising", "sma200_rising", "higher_high", "higher_low"],
    ),
]


def run_funnel(db: Session, p: Params = Params()) -> None:
    index_df = add_indicators(load_candles(db, "NIFTY50"))
    m = market(index_df, p).iloc[-1]
    print(f"Latest market date: {index_df.index[-1].date()}")
    print(f"Market filter: {'OK' if m.all() else 'NOT OK'}  {({k: bool(v) for k, v in m.items()})}\n")

    stocks = db.scalars(
        select(Instrument)
        .where(Instrument.kind == "stock", Instrument.active.is_(True))
        .order_by(Instrument.symbol)
    ).all()

    results = {}
    for inst in stocks:
        df = add_indicators(load_candles(db, inst.symbol))
        if not df.empty:
            results[inst.symbol] = evaluate_latest(df, index_df, p)

    remaining = list(results)
    print(f"Stocks with data: {len(remaining)}")
    for label, keys in STAGES:
        remaining = [s for s in remaining if all(results[s][k] for k in keys)]
        print(f"  after {label:<16}{len(remaining):>4}")
    print("\nPassing every filter today:", ", ".join(remaining) or "none")