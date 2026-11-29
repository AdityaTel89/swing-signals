from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import DEFAULT_SETTINGS
from .db import Base, SessionLocal, engine, get_db
from .models import DailyCandle, Instrument, Setting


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
    return {
        "data_last_updated": last.isoformat() if last else None,
        "stocks": stocks,
        "candles": candles,
        "market_filter": "not_computed",
        "message": "No signals yet. Scanner not built.",
    }