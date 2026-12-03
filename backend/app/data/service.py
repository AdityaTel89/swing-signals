import csv
import time
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ..models import DailyCandle, Instrument
from .source_yahoo import fetch_daily

BACKFILL_YEARS = 6
LOOKBACK_DAYS = 400        # compare this much stored history with Yahoo's current version
REFETCH_TOLERANCE = 0.001  # 0.1%: a bigger difference means Yahoo re-adjusted its history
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


def sync_instrument(db: Session, inst: Instrument, force_full: bool = False) -> tuple[int, str]:
    """Returns (rows written, mode). Modes: backfill, updated, REFETCHED..., no data.

    The daily update fetches the last LOOKBACK_DAYS of history and compares it with what is
    stored. If Yahoo's closes differ anywhere (a split, bonus or dividend re-adjusts ALL older
    prices), the stock's full history is downloaded again."""
    full_start = date.today() - timedelta(days=365 * BACKFILL_YEARS)
    last_date = db.scalar(
        select(func.max(DailyCandle.date)).where(DailyCandle.instrument_id == inst.id)
    )

    if last_date is None or force_full:
        df = fetch_daily(inst.yf_symbol, full_start)
        if df.empty:
            return 0, "no data"
        return _upsert(db, inst, df), ("backfill" if last_date is None else "REFETCHED: forced full refresh")

    check_start = last_date - timedelta(days=LOOKBACK_DAYS)
    df = fetch_daily(inst.yf_symbol, check_start)
    if df.empty:
        return 0, "no data"

    stored = dict(
        db.execute(
            select(DailyCandle.date, DailyCandle.close).where(
                DailyCandle.instrument_id == inst.id, DailyCandle.date >= check_start
            )
        ).all()
    )
    worst, worst_date = 0.0, None
    for d, new_close in zip(df["date"], df["close"]):
        old = stored.get(d)
        if old and old > 0:
            diff = abs(float(new_close) / old - 1)
            if diff > worst:
                worst, worst_date = diff, d

    if worst > REFETCH_TOLERANCE:
        df = fetch_daily(inst.yf_symbol, full_start)
        if df.empty:
            return 0, "no data"
        return _upsert(db, inst, df), f"REFETCHED: stored prices differed from Yahoo's by up to {worst:.1%} (e.g. {worst_date})"

    return _upsert(db, inst, df[df["date"] >= last_date]), "updated"


def sync_all(db: Session, symbol: str | None = None, limit: int | None = None,
             pause: float = 1.0, force_full: bool = False):
    q = select(Instrument).where(Instrument.active.is_(True))
    if symbol:
        q = q.where(Instrument.symbol == symbol)
    insts = sorted(db.scalars(q).all(), key=lambda i: (i.kind != "index", i.symbol))
    if limit:
        insts = insts[:limit]

    failed = []
    for n, inst in enumerate(insts, 1):
        try:
            added, mode = sync_instrument(db, inst, force_full)
            print(f"[{n}/{len(insts)}] {inst.symbol}: {added} rows ({mode})")
            if added == 0:
                failed.append((inst.symbol, "no data returned"))
        except Exception as e:
            db.rollback()
            print(f"[{n}/{len(insts)}] {inst.symbol}: FAILED ({e})")
            failed.append((inst.symbol, str(e)))
        time.sleep(pause)
    return failed