import pandas as pd

from .filters import eligibility, market_ok, trend
from .params import Params


def pullback(df: pd.DataFrame, p: Params) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Pullback checks and trade plan for every day. Uses only data up to that day."""
    o, h, l, c, v = df["open"], df["high"], df["low"], df["close"], df["volume"]
    atr = df["atr14"]

    swing_high = h.rolling(p.high_lookback).max()
    depth = (swing_high - c) / swing_high

    entry = c
    stop = l.rolling(p.stop_lookback).min() - p.stop_buffer_atr * atr
    risk = entry - stop
    target = entry + p.target_r * risk if p.target_mode == "fixed_r" else swing_high
    rr = (target - entry) / risk

    checks = pd.DataFrame(
        {
            "pullback_depth": (depth >= p.min_depth) & (depth <= p.max_depth),
            "touched_ema20": l.rolling(p.ema_touch_window).min() <= df["ema20"] * (1 + p.ema_touch_tol),
            "rsi_in_zone": df["rsi14"].between(p.rsi_min, p.rsi_max),
            "volume_dried_up": v.rolling(p.volume_window).mean() <= df["vol_avg20"],
            "bullish_trigger": (c > o) & (c > h.shift(1)),
            "stop_distance_ok": (risk >= p.min_risk_atr * atr) & (risk <= p.max_risk_atr * atr),
            "reward_risk_ok": rr >= p.min_rr - 1e-9,
        }
    )
    plan = pd.DataFrame({"entry": entry, "stop": stop, "target": target, "rr": rr})
    return checks, plan


def find_signals(
    df: pd.DataFrame, index_df: pd.DataFrame, p: Params
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (checks, plan). `checks` has one True/False column per rule for every
    day; `plan` has entry/stop/target/rr plus `signal`, True on days where every rule
    (eligibility, trend, market and pullback) passes."""
    setup_checks, plan = pullback(df, p)
    base = pd.concat([eligibility(df, p), trend(df, p)], axis=1)
    base["market_ok"] = market_ok(index_df, p, df.index)
    checks = pd.concat([base, setup_checks], axis=1)
    plan["signal"] = checks.all(axis=1)
    return checks, plan     