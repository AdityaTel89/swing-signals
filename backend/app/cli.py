import argparse
from datetime import date, timedelta

import pandas as pd
from sqlalchemy import select

from .backtest.costs import Costs
from .backtest.portfolio import run_portfolio_report
from .backtest.runner import print_summary, run_backtest
from .backtest.simulator import UNCONSTRAINED
from .data import service, validate
from .db import DATA_DIR, Base, SessionLocal, engine
from .models import DailyCandle, Instrument
from .signals import indicators as ind
from .signals.chart import build_chart
from .signals.diagnose import run_diagnose
from .signals.filters import evaluate_latest
from .signals.funnel import run_funnel
from .signals.loader import load_candles
from .signals.params import Params
from .signals.scan import run_scan
from .signals.setups import find_signals
from .signals.stats import run_pullback_stats

BACKTEST_DIR = DATA_DIR.parent / "backtests"


def inspect(db, symbol: str, day: str):
    inst = db.scalar(select(Instrument).where(Instrument.symbol == symbol.upper()))
    if inst is None:
        print(f"Unknown symbol {symbol}")
        return
    d = date.fromisoformat(day)
    rows = db.scalars(
        select(DailyCandle)
        .where(
            DailyCandle.instrument_id == inst.id,
            DailyCandle.date >= d - timedelta(days=10),
            DailyCandle.date <= d + timedelta(days=10),
        )
        .order_by(DailyCandle.date)
    ).all()
    prev = None
    for r in rows:
        chg = f"{(r.close / prev - 1) * 100:+7.1f}%" if prev else ""
        print(f"{r.date}  close {r.close:10.2f}  vol {r.volume:>13,}  {chg}")
        prev = r.close


def main():
    p = argparse.ArgumentParser(prog="app.cli")
    p.add_argument(
        "--target", choices=["swing_high", "fixed_r"], default="swing_high",
        help="target rule for the signal commands; put it BEFORE the command name",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    li = sub.add_parser("load-instruments", help="load Nifty 200 from CSV")
    li.add_argument("--csv", default=str(DATA_DIR / "nifty200.csv"))

    bf = sub.add_parser("backfill", help="backfill or update daily candles")
    bf.add_argument("--symbol")
    bf.add_argument("--limit", type=int)
    bf.add_argument("--pause", type=float, default=1.0)

    sub.add_parser("validate", help="run data quality checks")

    ins = sub.add_parser("inspect", help="show candles around a date")
    ins.add_argument("symbol")
    ins.add_argument("date", help="YYYY-MM-DD")

    ix = sub.add_parser("indicators", help="print latest indicator values")
    ix.add_argument("symbol")
    ix.add_argument("--rows", type=int, default=5)

    fl = sub.add_parser("filters", help="show every filter result for one stock")
    fl.add_argument("symbol")

    sub.add_parser("funnel", help="how many stocks pass each filter today")

    pb = sub.add_parser("pullback", help="pullback signals for one stock")
    pb.add_argument("symbol")
    pb.add_argument("--date", help="show every rule for this date (YYYY-MM-DD)")
    pb.add_argument("--rows", type=int, default=10)

    sub.add_parser("pullback-stats", help="how often the pullback rules fire")
    sub.add_parser("diagnose", help="which rule removes the most candidates")

    sc = sub.add_parser("scan", help="signals for a day, with position sizes")
    sc.add_argument("--date", help="scan a past date (YYYY-MM-DD) instead of the latest")
    sc.add_argument("--no-save", action="store_true", help="do not write to the signals table")
    sc.add_argument("--reasons", action="store_true", help="print why each signal fired")

    ch = sub.add_parser("chart", help="write an HTML chart for one stock")
    ch.add_argument("symbol")
    ch.add_argument("--days", type=int, default=250, help="candles to show (default 250)")
    ch.add_argument("--date", help="centre the chart on this date and draw its trade plan (YYYY-MM-DD)")
    ch.add_argument("--no-open", action="store_true", help="write the file but do not open the browser")

    bt = sub.add_parser("backtest", help="replay the signals as trades (Rs 1 crore notional)")
    bt.add_argument("--years", type=int, default=5)
    bt.add_argument("--slippage", type=float, default=Costs().slippage_pct, help="percent per side")
    bt.add_argument("--no-csv", action="store_true", help="do not write the trades file")

    pr = sub.add_parser("portfolio", help="small-capital portfolio simulation, several capital levels")
    pr.add_argument("--capital", type=float, nargs="+", default=[10000, 25000, 50000, 100000, 250000])
    pr.add_argument("--risk-pct", type=float, default=1.0)
    pr.add_argument("--max-positions", type=int, default=2)
    pr.add_argument("--runs", type=int, default=20, help="random tie-break runs per capital level")
    pr.add_argument("--years", type=int, default=5)
    pr.add_argument("--slippage", type=float, default=Costs().slippage_pct, help="percent per side")
    pr.add_argument("--no-csv", action="store_true", help="do not write the trades files")

    args = p.parse_args()
    params = Params(target_mode=args.target)
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        if args.cmd == "load-instruments":
            n = service.load_instruments(db, args.csv)
            print(f"Loaded {n} stocks plus the index.")
        elif args.cmd == "backfill":
            failed = service.sync_all(db, args.symbol, args.limit, args.pause)
            print(f"\nDone. {len(failed)} problem(s).")
            for sym, why in failed:
                print(f"  {sym}: {why}")
        elif args.cmd == "validate":
            issues = validate.validate_all(db)
            if not issues:
                print("No issues found.")
            for sym, code, detail in issues:
                print(f"{sym:<14}{code:<15}{detail}")
            print(f"\n{len(issues)} issue(s).")
        elif args.cmd == "inspect":
            inspect(db, args.symbol, args.date)
        elif args.cmd == "indicators":
            df = ind.add_indicators(load_candles(db, args.symbol.upper()))
            cols = ["close", "sma20", "sma50", "sma200", "rsi14", "atr14", "vol_avg20"]
            print(df[cols].tail(args.rows).round(2).to_string())
        elif args.cmd == "filters":
            df = ind.add_indicators(load_candles(db, args.symbol.upper()))
            index_df = ind.add_indicators(load_candles(db, "NIFTY50"))
            for name, ok in evaluate_latest(df, index_df, params).items():
                print(f"{name:<20}{'PASS' if ok else 'fail'}")
        elif args.cmd == "funnel":
            run_funnel(db, params)
        elif args.cmd == "pullback":
            df = ind.add_indicators(load_candles(db, args.symbol.upper()))
            index_df = ind.add_indicators(load_candles(db, "NIFTY50"))
            checks, plan = find_signals(df, index_df, params)
            if args.date:
                day = pd.Timestamp(args.date)
                if day not in checks.index:
                    print("No candle for that date.")
                else:
                    print(checks.loc[day].map(lambda x: "PASS" if x else "fail").to_string())
                    print(plan.loc[day, ["entry", "stop", "target", "rr"]].round(2).to_string())
            else:
                hits = plan[plan["signal"]].drop(columns="signal").tail(args.rows)
                print(hits.round(2).to_string() if not hits.empty else "No signals found.")
        elif args.cmd == "pullback-stats":
            run_pullback_stats(db, params)
        elif args.cmd == "diagnose":
            run_diagnose(db, params)
        elif args.cmd == "scan":
            run_scan(db, params, args.date, save=not args.no_save, show_reasons=args.reasons)
        elif args.cmd == "chart":
            path = build_chart(db, args.symbol, params, args.days, args.date, open_browser=not args.no_open)
            print(f"Chart written to {path}")
        elif args.cmd == "backtest":
            costs = Costs(slippage_pct=args.slippage)
            trades, skipped = run_backtest(db, params, costs, UNCONSTRAINED, years=args.years)
            print_summary(trades, skipped, f"target rule {params.target_mode}, slippage {args.slippage}% per side")
            if not args.no_csv and not trades.empty:
                BACKTEST_DIR.mkdir(exist_ok=True)
                path = BACKTEST_DIR / f"trades_{params.target_mode}.csv"
                trades.to_csv(path, index=False)
                print(f"\nTrades written to {path}")
        elif args.cmd == "portfolio":
            run_portfolio_report(
                db, params, Costs(slippage_pct=args.slippage), args.capital, args.risk_pct,
                args.max_positions, args.runs, args.years,
                out_dir=None if args.no_csv else BACKTEST_DIR,
            )


if __name__ == "__main__":
    main()