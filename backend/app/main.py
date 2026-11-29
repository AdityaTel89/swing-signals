import json
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import DEFAULT_SETTINGS
from .db import Base, SessionLocal, engine, get_db
from .models import DailyCandle, Instrument, ScanRun, Setting, Signal


def seed_settings():
    with SessionLocal() as db:
        existing = {s.key for s in db.query(Setting).all()}
        for key, value in DEFAULT_SETTINGS.items():
            if key not in existing:
                db.add(Setting(key=key, value=value))
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_settings()
    yield


app = FastAPI(title="Swing Signals", lifespan=lifespan)


def latest_run(db: Session):
    return db.scalars(
        select(ScanRun).order_by(ScanRun.scan_date.desc(), ScanRun.run_at.desc()).limit(1)
    ).first()


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/settings")
def get_settings(db: Session = Depends(get_db)):
    return {s.key: s.value for s in db.query(Setting).all()}


@app.get("/api/status")
def get_status(db: Session = Depends(get_db)):
    last = db.scalar(select(func.max(DailyCandle.date)))
    stocks = db.scalar(
        select(func.count()).select_from(Instrument)
        .where(Instrument.kind == "stock", Instrument.active.is_(True))
    )
    candles = db.scalar(select(func.count()).select_from(DailyCandle))

    run = latest_run(db)
    if run is None:
        market_filter, message = "not_computed", "No scan has been run yet."
    elif not run.market_ok:
        market_filter, message = "off", f"Market filter is off for {run.scan_date}. No signals today."
    elif run.candidates == 0:
        market_filter, message = "on", f"No signals for {run.scan_date}."
    else:
        market_filter, message = "on", f"{run.candidates} signal(s) for {run.scan_date}."

    return {
        "data_last_updated": last.isoformat() if last else None,
        "stocks": stocks,
        "candles": candles,
        "market_filter": market_filter,
        "message": message,
    }


@app.get("/api/signals")
def get_signals(db: Session = Depends(get_db)):
    run = latest_run(db)
    if run is None:
        return {"scan_date": None, "count": 0, "signals": [], "message": "No scan has been run yet."}

    rows = db.scalars(
        select(Signal)
        .where(Signal.signal_date == run.scan_date, Signal.target_mode == run.target_mode)
        .order_by(Signal.affordable.desc(), Signal.rr.desc(), Signal.symbol)
    ).all()
    return {
        "scan_date": run.scan_date.isoformat(),
        "target_mode": run.target_mode,
        "market_ok": run.market_ok,
        "count": len(rows),
        "signals": [
            {
                "symbol": s.symbol, "setup": s.setup, "entry": s.entry, "stop": s.stop,
                "target": s.target, "rr": s.rr, "quantity": s.quantity,
                "position_value": s.position_value, "risk_amount": s.risk_amount,
                "affordable": s.affordable, "note": s.note, "max_buy_price": s.max_buy_price,
                "valid_until": s.valid_until.isoformat(), "reasons": json.loads(s.reasons),
            }
            for s in rows
        ],
    }