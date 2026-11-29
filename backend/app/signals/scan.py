import json

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import Instrument, ScanRun, Setting, Signal
from .filters import market
from .indicators import add_indicators
from .loader import load_candles
from .params import Params
from .setups import find_signals
from .sizing import size_position


def load_budget(db: Session) -> dict:
    s = {r.key: r.value for r in db.scalars(select(Setting))}
    return {
        "capital": float(s["capital"]),
        "risk_pct": float(s["risk_per_trade_pct"]),
        "max_position_pct": float(s["max_position_pct"]),
    }


def _reasons(df: pd.DataFrame, day: pd.Timestamp, p: Params, plan_row) -> list[str]:
    r = df.loc[day]
    swing = df["high"].rolling(p.high_lookback).max().loc[day]
    vol5 = df["volume"].rolling(p.volume_window).mean().loc[day]
    risk = float(plan_row["entry"] - plan_row["stop"])
    return [
        "Uptrend: close above rising 50 and 200-day averages, with a higher high and higher low",
        "Market filter is on (Nifty above its 200-day average, 50-day rising)",
        f"Pullback: close {(swing - r['close']) / swing * 100:.1f}% below the 20-day high",
        "Low touched the 20-day EMA zone",
        f"RSI(14) at {r['rsi14']:.0f}, inside {p.rsi_min:.0f} to {p.rsi_max:.0f}",
        f"Volume dried up: 5-day average is {vol5 / r['vol_avg20']:.2f}x the 20-day average",
        "Bullish candle closed above the previous day's high",
        f"Stop {risk / r['atr14']:.1f} ATR below entry; reward:risk {float(plan_row['rr']):.2f}",
    ]


def run_scan(
    db: Session,
    p: Params = Params(),
    as_of: str | None = None,
    save: bool = True,
    show_reasons: bool = False,
) -> None:
    index_df = add_indicators(load_candles(db, "NIFTY50"))
    day = pd.Timestamp(as_of) if as_of else index_df.index[-1]
    if day not in index_df.index:
        print(f"No market candle for {day.date()}. Latest market date is {index_df.index[-1].date()}.")
        return

    m = market(index_df, p).loc[day]
    market_ok = bool(m.all())
    detail = {k: bool(v) for k, v in m.items()}
    budget = load_budget(db)
    valid_until = (day + pd.offsets.BDay(1)).date()  # weekends skipped, holidays not known

    print(f"Scan for {day.date()}  |  target rule: {p.target_mode}")
    print(f"Market filter: {'ON' if market_ok else 'OFF'}  {detail}")

    stocks = db.scalars(
        select(Instrument)
        .where(Instrument.kind == "stock", Instrument.active.is_(True))
        .order_by(Instrument.symbol)
    ).all()

    rows = []
    for inst in stocks:
        df = add_indicators(load_candles(db, inst.symbol))
        if df.empty or day not in df.index:
            continue  # no candle that day (stale or not listed yet)
        _, plan = find_signals(df, index_df, p)
        if not bool(plan.loc[day, "signal"]):
            continue
        pr = plan.loc[day]
        entry, stop = float(pr["entry"]), float(pr["stop"])
        sz = size_position(entry, stop, budget["capital"], budget["risk_pct"], budget["max_position_pct"])
        rows.append(
            dict(
                symbol=inst.symbol,
                entry=round(entry, 2),
                stop=round(stop, 2),
                target=round(float(pr["target"]), 2),
                rr=round(float(pr["rr"]), 2),
                quantity=sz.quantity,
                position_value=sz.position_value,
                risk_amount=sz.risk_amount,
                affordable=sz.affordable,
                note=sz.note,
                max_buy=round(entry + p.max_chase_risk_frac * (entry - stop), 2),
                reasons=_reasons(df, day, p, pr),
            )
        )

    rows.sort(key=lambda r: (not r["affordable"], -r["rr"], r["symbol"]))
    n_ok = sum(r["affordable"] for r in rows)

    if not rows:
        print("\nNo signals today.")
    else:
        print(
            f"\n{len(rows)} candidate(s), {n_ok} affordable at Rs {budget['capital']:,.0f} capital "
            "(unranked: sorted by affordability, then reward:risk)\n"
        )
        table = (
            pd.DataFrame(rows)
            .drop(columns=["reasons", "note"])
            .rename(columns={"quantity": "qty", "position_value": "value", "risk_amount": "risk", "affordable": "ok"})
        )
        print(table.to_string(index=False))
        for r in rows:
            if not r["affordable"]:
                print(f"  not affordable: {r['symbol']} - {r['note']}")
        print(
            f"\nValid until the close of {valid_until}. Skip a signal if the open is above max_buy, "
            "or if price falls below the stop before you buy."
        )
        if show_reasons:
            for r in rows:
                print(f"\n{r['symbol']}:")
                for line in r["reasons"]:
                    print(f"  - {line}")

    if save:
        d = day.date()
        db.execute(delete(Signal).where(Signal.signal_date == d, Signal.target_mode == p.target_mode))
        db.execute(delete(ScanRun).where(ScanRun.scan_date == d, ScanRun.target_mode == p.target_mode))
        for r in rows:
            db.add(
                Signal(
                    signal_date=d, symbol=r["symbol"], setup="pullback", target_mode=p.target_mode,
                    entry=r["entry"], stop=r["stop"], target=r["target"], rr=r["rr"],
                    quantity=r["quantity"], position_value=r["position_value"],
                    risk_amount=r["risk_amount"], affordable=r["affordable"], note=r["note"],
                    max_buy_price=r["max_buy"], valid_until=valid_until,
                    reasons=json.dumps(r["reasons"]),
                )
            )
        db.add(
            ScanRun(scan_date=d, target_mode=p.target_mode, market_ok=market_ok,
                    candidates=len(rows), affordable=n_ok)
        )
        db.commit()
        print("\nSaved to the signals table.")