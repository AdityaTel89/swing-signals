import datetime as dt
import json
import math

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import BacktestRun, BacktestTrade

TRADE_COLS = [
    "symbol", "signal_date", "entry_date", "exit_date", "exit_reason", "qty", "entry_fill",
    "stop", "exit_price", "holding_days", "risk_amount", "gross", "slippage", "fees",
    "net", "r_gross", "r_net",
]
DATE_COLS = ["signal_date", "entry_date", "exit_date"]


def _clean(o):
    """Make numpy, pandas and non-finite numbers JSON-safe."""
    if isinstance(o, bool):
        return o
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (np.floating, float)):
        v = float(o)
        return v if math.isfinite(v) else None
    if isinstance(o, (pd.Timestamp, dt.date, dt.datetime)):
        return o.isoformat()
    return o


def save_run(db: Session, kind: str, label: str, target_mode: str, params: dict, years: int,
             data_end: dt.date, summary: dict, trades: pd.DataFrame) -> int:
    run = BacktestRun(
        kind=kind, label=label, target_mode=target_mode, years=years, data_end=data_end,
        trade_count=len(trades), params_json=json.dumps(_clean(params)),
        summary_json=json.dumps(_clean(summary)),
    )
    db.add(run)
    db.flush()
    for rec in trades[TRADE_COLS].to_dict("records"):
        for c in DATE_COLS:
            rec[c] = pd.Timestamp(rec[c]).date()
        db.add(BacktestTrade(run_id=run.id, **rec))
    db.commit()
    return run.id


def list_runs(db: Session, limit: int = 20) -> list[BacktestRun]:
    return list(db.scalars(select(BacktestRun).order_by(BacktestRun.id.desc()).limit(limit)))


def load_run(db: Session, run_id: int):
    run = db.get(BacktestRun, run_id)
    if run is None:
        return None, None
    rows = db.scalars(select(BacktestTrade).where(BacktestTrade.run_id == run_id)).all()
    df = pd.DataFrame([{c: getattr(r, c) for c in TRADE_COLS} for r in rows], columns=TRADE_COLS)
    for c in DATE_COLS:
        df[c] = pd.to_datetime(df[c])
    return run, df