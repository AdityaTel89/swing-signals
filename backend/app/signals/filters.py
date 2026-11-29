import pandas as pd

from .params import Params


def eligibility(df: pd.DataFrame, p: Params) -> pd.DataFrame:
    """Per-day checks on whether a stock may be considered at all."""
    close = df["close"]
    candle_count = pd.Series(range(1, len(df) + 1), index=df.index)
    shock = ((close / close.shift(1) - 1).abs() > p.shock_pct).astype(float)
    recent_shock = shock.rolling(p.cooloff_days, min_periods=1).max() > 0
    return pd.DataFrame(
        {
            "enough_history": candle_count >= p.min_candles,
            "no_recent_shock": ~recent_shock,
            "liquid": df["value_avg20"] >= p.min_traded_value,
        }
    )


def trend(df: pd.DataFrame, p: Params) -> pd.DataFrame:
    """Per-day uptrend checks: price above rising 50 and 200 day averages,
    plus a higher high and higher low versus the previous window."""
    c, w = df["close"], p.swing_window
    high_n = df["high"].rolling(w).max()
    low_n = df["low"].rolling(w).min()
    return pd.DataFrame(
        {
            "above_sma50": c > df["sma50"],
            "above_sma200": c > df["sma200"],
            "sma50_rising": df["sma50"] > df["sma50"].shift(p.sma50_slope_days),
            "sma200_rising": df["sma200"] > df["sma200"].shift(p.sma200_slope_days),
            "higher_high": high_n > high_n.shift(w),
            "higher_low": low_n > low_n.shift(w),
        }
    )


def market(index_df: pd.DataFrame, p: Params) -> pd.DataFrame:
    """Per-day market filter on the Nifty 50 index."""
    return pd.DataFrame(
        {
            "nifty_above_sma200": index_df["close"] > index_df["sma200"],
            "nifty_sma50_rising": index_df["sma50"]
            > index_df["sma50"].shift(p.sma50_slope_days),
        }
    )


def market_ok(index_df: pd.DataFrame, p: Params, stock_index: pd.Index) -> pd.Series:
    """The market filter as one True/False per stock trading day (for the backtest)."""
    ok = market(index_df, p).all(axis=1).astype(float)
    return ok.reindex(stock_index, method="ffill").fillna(0.0) > 0.5


def evaluate_latest(df: pd.DataFrame, index_df: pd.DataFrame, p: Params) -> dict[str, bool]:
    """All checks for the most recent day, by name."""
    checks: dict[str, bool] = {}
    for frame in (eligibility(df, p), trend(df, p), market(index_df, p)):
        checks.update({k: bool(v) for k, v in frame.iloc[-1].items()})
    checks["fresh"] = bool(df.index[-1] == index_df.index[-1])
    return checks