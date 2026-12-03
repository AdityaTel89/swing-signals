from datetime import date, timedelta

import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

import app.data.service as svc
from app.db import Base
from app.models import DailyCandle, Instrument

COLS = ["date", "open", "high", "low", "close", "volume"]
START = date.today() - timedelta(days=40)


def series(n, price=100.0, start=START):
    days = [start + timedelta(days=i) for i in range(n)]
    return pd.DataFrame(
        {"date": days, "open": price, "high": price * 1.01, "low": price * 0.99, "close": price, "volume": 1000}
    )[COLS]


class Yahoo:
    """A pretend Yahoo: returns whatever `data` holds, from `start` onward."""

    def __init__(self, data):
        self.data = data

    def __call__(self, symbol, start, retries=3):
        return self.data[self.data["date"] >= start].reset_index(drop=True)


def stored_close(db, inst):
    rows = db.execute(
        select(DailyCandle.date, DailyCandle.close).where(DailyCandle.instrument_id == inst.id).order_by(DailyCandle.date)
    ).all()
    return dict(rows)


def fresh():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = Session(engine)
    inst = Instrument(symbol="TEST", yf_symbol="TEST.NS", kind="stock")
    db.add(inst)
    db.commit()
    return db, inst


# 1. First load, then a normal day: only the last day and the new day are written
db, inst = fresh()
y = Yahoo(series(10))
svc.fetch_daily = y
n, mode = svc.sync_instrument(db, inst)
assert mode == "backfill" and n == 10
y.data = pd.concat([series(10), series(1, 100.0, START + timedelta(days=10))], ignore_index=True)
n, mode = svc.sync_instrument(db, inst)
assert mode == "updated" and n == 2, (n, mode)
assert len(stored_close(db, inst)) == 11

# 2. The TECHM case: older days stored at 100, the last days already at 50 (a half-applied
#    adjustment). Yahoo now has everything at 50. A last-day-only check sees no change.
db, inst = fresh()
stored = series(14)
stored.loc[10:, ["open", "high", "low", "close"]] = stored.loc[10:, ["open", "high", "low", "close"]] / 2
svc.fetch_daily = Yahoo(stored)
svc.sync_instrument(db, inst)  # store the half-adjusted series
assert stored_close(db, inst)[START] == 100.0 and stored_close(db, inst)[START + timedelta(days=13)] == 50.0
yahoo_now = series(15)  # one new day
yahoo_now[["open", "high", "low", "close"]] = yahoo_now[["open", "high", "low", "close"]] / 2
svc.fetch_daily = Yahoo(yahoo_now)
last_day_only_same = abs(50.0 / stored_close(db, inst)[START + timedelta(days=13)] - 1) < 1e-3
assert last_day_only_same  # the old check would have said "nothing changed"
n, mode = svc.sync_instrument(db, inst)
assert mode.startswith("REFETCHED"), mode
assert set(stored_close(db, inst).values()) == {50.0}  # the whole history is on one basis now

# 3. A small dividend adjustment (0.5%) on older history triggers a refresh
db, inst = fresh()
svc.fetch_daily = Yahoo(series(10))
svc.sync_instrument(db, inst)
adj = series(11)
adj.loc[:5, "close"] = 99.5
svc.fetch_daily = Yahoo(adj)
n, mode = svc.sync_instrument(db, inst)
assert mode.startswith("REFETCHED"), mode
assert stored_close(db, inst)[START] == 99.5

# 4. A difference below 0.1% is treated as noise
db, inst = fresh()
svc.fetch_daily = Yahoo(series(10))
svc.sync_instrument(db, inst)
noisy = series(11)
noisy["close"] = 100.05
svc.fetch_daily = Yahoo(noisy)
n, mode = svc.sync_instrument(db, inst)
assert mode == "updated", mode

# 5. force_full refreshes everything even when nothing changed
db, inst = fresh()
svc.fetch_daily = Yahoo(series(10))
svc.sync_instrument(db, inst)
n, mode = svc.sync_instrument(db, inst, force_full=True)
assert mode.startswith("REFETCHED") and "forced" in mode and n == 10

# 6. No data from Yahoo
db, inst = fresh()
svc.fetch_daily = Yahoo(series(10))
svc.sync_instrument(db, inst)
svc.fetch_daily = Yahoo(series(0))
n, mode = svc.sync_instrument(db, inst)
assert (n, mode) == (0, "no data")

print("All sync checks passed.")