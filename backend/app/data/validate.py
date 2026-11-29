import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DailyCandle, Instrument

GAP_PCT = 0.25  # a one-day move beyond this may be an unadjusted split


def validate_all(db: Session) -> list[tuple[str, str, str]]:
    """Returns (symbol, code, detail) for each problem found."""
    ref = db.scalars(
        select(DailyCandle.date)
        .join(Instrument, Instrument.id == DailyCandle.instrument_id)
        .where(Instrument.symbol == "NIFTY50")
        .order_by(DailyCandle.date)
    ).all()
    if not ref:
        raise RuntimeError("No Nifty 50 data found. Run the backfill first.")
    ref_set, ref_last = set(ref), ref[-1]

    issues = []
    stocks = db.scalars(
        select(Instrument).where(Instrument.kind == "stock", Instrument.active.is_(True))
    ).all()

    for inst in sorted(stocks, key=lambda i: i.symbol):
        rows = db.execute(
            select(
                DailyCandle.date, DailyCandle.open, DailyCandle.high,
                DailyCandle.low, DailyCandle.close, DailyCandle.volume,
            )
            .where(DailyCandle.instrument_id == inst.id)
            .order_by(DailyCandle.date)
        ).all()
        s = inst.symbol
        if not rows:
            issues.append((s, "NO_DATA", "no candles stored"))
            continue

        df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"])

        if len(df) < 1000:
            issues.append((s, "SHORT_HISTORY", f"{len(df)} candles (about 1480 expected for 6 years)"))
        if df["date"].iloc[-1] < ref_last:
            issues.append((s, "STALE", f"last candle {df['date'].iloc[-1]}, market last {ref_last}"))

        if (df[["open", "high", "low", "close"]] <= 0).any().any():
            issues.append((s, "BAD_PRICE", "zero or negative price"))

        eps = 1e-6
        bad = (
            (df["high"] < df[["open", "close", "low"]].max(axis=1) - eps)
            | (df["low"] > df[["open", "close", "high"]].min(axis=1) + eps)
        )
        if bad.any():
            issues.append((s, "BAD_OHLC", f"{int(bad.sum())} candles with inconsistent high/low"))

        mine = set(df["date"])
        window = [d for d in ref_set if df["date"].iloc[0] <= d <= df["date"].iloc[-1]]
        missing = sorted(d for d in window if d not in mine)
        if len(missing) > 5:
            issues.append((s, "MISSING_DAYS", f"{len(missing)} market days missing, e.g. {missing[0]}"))

        ret = df["close"].pct_change().abs()
        jumps = df.loc[ret > GAP_PCT, "date"].tolist()
        if jumps:
            shown = ", ".join(str(d) for d in jumps[:3])
            issues.append((s, "BIG_GAP", f"{len(jumps)} move(s) over {int(GAP_PCT*100)}%: {shown}"))

        zero_vol = (df["volume"] == 0).mean()
        if zero_vol > 0.05:
            issues.append((s, "ZERO_VOLUME", f"{zero_vol:.0%} of days have zero volume"))

    return issues