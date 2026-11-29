import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DailyCandle, Instrument

COLUMNS = ["date", "open", "high", "low", "close", "volume"]


def load_candles(db: Session, symbol: str, drop_zero_volume: bool = True) -> pd.DataFrame:
    """Daily candles as a DataFrame indexed by date. Stock candles with zero
    volume are bad placeholders and are dropped (indexes always have zero volume)."""
    inst = db.scalar(select(Instrument).where(Instrument.symbol == symbol))
    if inst is None:
        raise ValueError(f"Unknown symbol {symbol}")

    rows = db.execute(
        select(
            DailyCandle.date, DailyCandle.open, DailyCandle.high,
            DailyCandle.low, DailyCandle.close, DailyCandle.volume,
        )
        .where(DailyCandle.instrument_id == inst.id)
        .order_by(DailyCandle.date)
    ).all()

    df = pd.DataFrame(rows, columns=COLUMNS)
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date")
    if drop_zero_volume and inst.kind == "stock":
        df = df[df["volume"] > 0]
    return df