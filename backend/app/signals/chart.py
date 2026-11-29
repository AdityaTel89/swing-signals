import json
import webbrowser
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session

from ..db import DATA_DIR
from .indicators import add_indicators
from .loader import load_candles
from .params import Params
from .setups import find_signals

CHART_DIR = DATA_DIR.parent / "charts"

PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>__TITLE__</title>
<style>
  body { margin: 0; font-family: Segoe UI, Arial, sans-serif; background: #0f1115; color: #e6e6e6; }
  header { padding: 10px 16px; font-size: 14px; }
  header small { color: #9aa0a6; display: block; margin-top: 4px; }
  #chart { width: 100%; height: calc(100vh - 70px); }
</style></head>
<body>
<header><b>__TITLE__</b><small>__INFO__</small>
<small>Lines: orange = EMA 20, blue = SMA 50, purple = SMA 200. Green arrow = signal day.</small></header>
<div id="chart"></div>
<script src="https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<script>
const D = __DATA__;
const chart = LightweightCharts.createChart(document.getElementById('chart'), {
  autoSize: true,
  layout: { background: { color: '#0f1115' }, textColor: '#d1d4dc' },
  grid: { vertLines: { color: '#1c2026' }, horzLines: { color: '#1c2026' } },
  timeScale: { borderColor: '#2b2f36' },
  rightPriceScale: { borderColor: '#2b2f36' }
});
const candles = chart.addCandlestickSeries({
  upColor: '#26a69a', downColor: '#ef5350', borderVisible: false,
  wickUpColor: '#26a69a', wickDownColor: '#ef5350'
});
candles.setData(D.candles);
candles.setMarkers(D.markers);
D.lines.forEach(l => candles.createPriceLine({
  price: l.price, color: l.color, lineWidth: 1, lineStyle: 2,
  axisLabelVisible: true, title: l.title
}));
[['ema20', '#f5a623'], ['sma50', '#42a5f5'], ['sma200', '#ab47bc']].forEach(([key, color]) => {
  const s = chart.addLineSeries({ color: color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
  s.setData(D[key]);
});
const vol = chart.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: '' });
vol.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
vol.setData(D.volume);
chart.timeScale().fitContent();
</script></body></html>
"""


def _day(d) -> str:
    return d.strftime("%Y-%m-%d")


def _line(series: pd.Series) -> list[dict]:
    return [{"time": _day(d), "value": round(float(v), 2)} for d, v in series.dropna().items()]


def build_chart(
    db: Session,
    symbol: str,
    p: Params = Params(),
    days: int = 250,
    plan_date: str | None = None,
    open_browser: bool = True,
) -> Path:
    symbol = symbol.upper()
    df = add_indicators(load_candles(db, symbol))
    if df.empty:
        raise ValueError(f"No candles for {symbol}")
    index_df = add_indicators(load_candles(db, "NIFTY50"))
    _, plan = find_signals(df, index_df, p)

    plan_day = pd.Timestamp(plan_date) if plan_date else None
    if plan_day is not None:
        pos = int(df.index.searchsorted(plan_day))
        end = min(len(df), pos + 41)  # show 40 trading days after the date
        view = df.iloc[max(0, end - days) : end]
    else:
        view = df.tail(days)

    in_view = (plan.index >= view.index[0]) & (plan.index <= view.index[-1])
    signal_days = plan.index[plan["signal"] & in_view]
    if plan_day is None and len(signal_days):
        plan_day = signal_days[-1]  # draw the most recent signal's plan by default

    lines = []
    if plan_day is not None and plan_day in plan.index:
        r = plan.loc[plan_day]
        if r[["entry", "stop", "target"]].notna().all():
            lines = [
                {"price": round(float(r["entry"]), 2), "title": f"entry (close {plan_day.date()})", "color": "#4c8dff"},
                {"price": round(float(r["stop"]), 2), "title": "stop", "color": "#ef5350"},
                {"price": round(float(r["target"]), 2), "title": f"target ({p.target_mode})", "color": "#26a69a"},
            ]

    payload = {
        "candles": [
            {
                "time": _day(d), "open": round(float(r["open"]), 2), "high": round(float(r["high"]), 2),
                "low": round(float(r["low"]), 2), "close": round(float(r["close"]), 2),
            }
            for d, r in view.iterrows()
        ],
        "volume": [
            {
                "time": _day(d), "value": int(r["volume"]),
                "color": "#26a69a66" if r["close"] >= r["open"] else "#ef535066",
            }
            for d, r in view.iterrows()
        ],
        "ema20": _line(df.loc[view.index, "ema20"]),
        "sma50": _line(df.loc[view.index, "sma50"]),
        "sma200": _line(df.loc[view.index, "sma200"]),
        "markers": [
            {"time": _day(d), "position": "belowBar", "color": "#00c07f", "shape": "arrowUp", "text": "signal"}
            for d in signal_days
        ],
        "lines": lines,
    }

    title = f"{symbol} - daily - split/dividend adjusted prices"
    info = f"Target rule: {p.target_mode} | signals in view: {len(signal_days)}"
    if lines:
        info += f" | plan lines for {plan_day.date()}"

    CHART_DIR.mkdir(exist_ok=True)
    path = CHART_DIR / f"{symbol}.html"
    html = PAGE.replace("__TITLE__", title).replace("__INFO__", info).replace("__DATA__", json.dumps(payload))
    path.write_text(html, encoding="utf-8")
    if open_browser:
        webbrowser.open(path.as_uri())
    return path