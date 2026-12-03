import datetime as dt

from sqlalchemy import (
    BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(String)


class Instrument(Base):
    __tablename__ = "instruments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String, unique=True, index=True)  # e.g. RELIANCE
    yf_symbol: Mapped[str] = mapped_column(String)                        # e.g. RELIANCE.NS
    name: Mapped[str] = mapped_column(String, default="")
    sector: Mapped[str] = mapped_column(String, default="")
    kind: Mapped[str] = mapped_column(String, default="stock")            # stock | index
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class DailyCandle(Base):
    __tablename__ = "daily_candles"

    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(BigInteger)

class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (UniqueConstraint("signal_date", "symbol", "setup", "target_mode"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    signal_date: Mapped[dt.date] = mapped_column(Date, index=True)
    symbol: Mapped[str] = mapped_column(String, index=True)
    setup: Mapped[str] = mapped_column(String, default="pullback")
    target_mode: Mapped[str] = mapped_column(String)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)  # filled in Step 6
    entry: Mapped[float] = mapped_column(Float)
    stop: Mapped[float] = mapped_column(Float)
    target: Mapped[float] = mapped_column(Float)
    rr: Mapped[float] = mapped_column(Float)
    quantity: Mapped[int] = mapped_column(Integer)
    position_value: Mapped[float] = mapped_column(Float)
    risk_amount: Mapped[float] = mapped_column(Float)
    affordable: Mapped[bool] = mapped_column(Boolean)
    note: Mapped[str] = mapped_column(String, default="")
    max_buy_price: Mapped[float] = mapped_column(Float)
    valid_until: Mapped[dt.date] = mapped_column(Date)
    reasons: Mapped[str] = mapped_column(Text, default="[]")  # JSON list of strings


class ScanRun(Base):
    __tablename__ = "scan_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scan_date: Mapped[dt.date] = mapped_column(Date, index=True)
    target_mode: Mapped[str] = mapped_column(String)
    market_ok: Mapped[bool] = mapped_column(Boolean)
    candidates: Mapped[int] = mapped_column(Integer)
    affordable: Mapped[int] = mapped_column(Integer)
    run_at: Mapped[dt.datetime] = mapped_column(DateTime, default=dt.datetime.now)

class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=dt.datetime.now)
    kind: Mapped[str] = mapped_column(String)            # unconstrained or portfolio
    label: Mapped[str] = mapped_column(String, default="")
    target_mode: Mapped[str] = mapped_column(String)
    years: Mapped[int] = mapped_column(Integer)
    data_end: Mapped[dt.date] = mapped_column(Date)      # last candle date the run used
    trade_count: Mapped[int] = mapped_column(Integer)
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    summary_json: Mapped[str] = mapped_column(Text, default="{}")


class BacktestTrade(Base):
    __tablename__ = "backtest_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("backtest_runs.id"), index=True)
    symbol: Mapped[str] = mapped_column(String)
    signal_date: Mapped[dt.date] = mapped_column(Date)
    entry_date: Mapped[dt.date] = mapped_column(Date)
    exit_date: Mapped[dt.date] = mapped_column(Date)
    exit_reason: Mapped[str] = mapped_column(String)
    qty: Mapped[int] = mapped_column(Integer)
    entry_fill: Mapped[float] = mapped_column(Float)
    stop: Mapped[float] = mapped_column(Float)
    exit_price: Mapped[float] = mapped_column(Float)
    holding_days: Mapped[int] = mapped_column(Integer)
    risk_amount: Mapped[float] = mapped_column(Float)
    gross: Mapped[float] = mapped_column(Float)
    slippage: Mapped[float] = mapped_column(Float)
    fees: Mapped[float] = mapped_column(Float)
    net: Mapped[float] = mapped_column(Float)
    r_gross: Mapped[float] = mapped_column(Float)
    r_net: Mapped[float] = mapped_column(Float)