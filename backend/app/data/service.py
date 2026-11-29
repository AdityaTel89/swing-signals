import csv
import time
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ..models import DailyCandle, Instrument
from .source_yahoo import fetch_daily

BACKFILL_YEARS = 6
REFETCH_TOLERANCE = 0.001  # 0.1%: a bigger change means Yahoo re-adjusted history
INDEXES = [("NIFTY50", "^NSEI", "Nifty 50")]


def load_instruments(db: Session, csv_path: Path) -> int:
    """Load Nifty 200 from the NSE CSV, plus the market index."""
    seen = set()
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
            symbol = row.get("Symbol")
            if not symbol:
                continue
            seen.add(symbol)
            inst = db.scalar(select(Instrument).where(Instrument.symbol == symbol))
            if inst is None:
                inst = Instrument(symbol=symbol, kind="stock")
                db.add(inst)
            inst.yf_symbol = f"{symbol}.NS"
            inst.name = row.get("Company Name", "")
            inst.sector = row.get("Industry", "")
            inst.active = True

    for inst in db.scalars(select(Instrument).where(Instrument.kind == "stock")):
        if inst.symbol not in seen:
            inst.active = False

    for symbol, yf_symbol, name in INDEXES:
        inst = db.scalar(select(Instrument).where(Instrument.symbol == symbol))
        if inst is None:
            db.add(Instrument(symbol=symbol, yf_symbol=yf_symbol, name=name, kind="index"))
    db.commit()
    return len(seen)


def _upsert(db: Session, inst: Instrument, df) -> int:
    rows = [
        dict(
            instrument_id=inst.id, date=r.date,
            open=float(r.open), high=float(r.high), low=float(r.low),
            close=float(r.close), volume=int(r.volume),
        )
        for r in df.itertuples(index=False)
    ]
    for i in range(0, len(rows), 500):
        stmt = insert(DailyCandle).values(rows[i : i + 500])
        stmt = stmt.on_conflict_do_update(
            index_elements=["instrument_id", "date"],
            set_={c: stmt.excluded[c] for c in ("open", "high", "low", "close", "volume")},
        )
        db.execute(stmt)
    db.commit()
    return len(rows)


def sync_instrument(db: Session, inst: Instrument) -> tuple[int, str]:
    """Returns (rows written, mode). Modes: backfill, updated, refetched, no data."""
    full_start = date.today() - timedelta(days=365 * BACKFILL_YEARS)

    last = db.execute(
        select(DailyCandle.date, DailyCandle.close)
        .where(DailyCandle.instrument_id == inst.id)
        .order_by(DailyCandle.date.desc())
        .limit(1)
    ).first()

    if last is None:
        df = fetch_daily(inst.yf_symbol, full_start)
        return (_upsert(db, inst, df), "backfill") if not df.empty else (0, "no data")

    last_date, last_close = last
    df = fetch_daily(inst.yf_symbol, last_date)  # re-fetch the last day too
    if df.empty:
        return 0, "no data"

    same_day = df[df["date"] == last_date]
    if not same_day.empty:
        new_close = float(same_day["close"].iloc[0])
        if abs(new_close / last_close - 1) > REFETCH_TOLERANCE:
            # Yahoo changed past prices (split, bonus, dividend): take everything again
            df = fetch_daily(inst.yf_symbol, full_start)
            return _upsert(db, inst, df), "REFETCHED: adjusted prices changed"

    return _upsert(db, inst, df), "updated"


def sync_all(db: Session, symbol: str | None = None, limit: int | None = None, pause: float = 1.0):
    q = select(Instrument).where(Instrument.active.is_(True))
    if symbol:
        q = q.where(Instrument.symbol == symbol)
    insts = sorted(db.scalars(q).all(), key=lambda i: (i.kind != "index", i.symbol))
    if limit:
        insts = insts[:limit]

    failed = []
    for n, inst in enumerate(insts, 1):
        try:
            added, mode = sync_instrument(db, inst)
            print(f"[{n}/{len(insts)}] {inst.symbol}: {added} rows ({mode})")
            if added == 0:
                failed.append((inst.symbol, "no data returned"))
        except Exception as e:
            db.rollback()
            print(f"[{n}/{len(insts)}] {inst.symbol}: FAILED ({e})")
            failed.append((inst.symbol, str(e)))
        time.sleep(pause)
    return failed