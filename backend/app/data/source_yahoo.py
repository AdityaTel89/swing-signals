import time
from datetime import date

import pandas as pd
import yfinance as yf

COLUMNS = ["date", "open", "high", "low", "close", "volume"]


def fetch_daily(yf_symbol: str, start: date, retries: int = 3) -> pd.DataFrame:
    """Daily candles from `start` to today. Prices are split/dividend adjusted."""
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            raw = yf.Ticker(yf_symbol).history(
                start=start.isoformat(),
                interval="1d",
                auto_adjust=True,
                actions=False,
            )
            return _clean(raw)
        except Exception as e:  # rate limits, network errors
            last_err = e
            time.sleep(15 * attempt)
    raise RuntimeError(f"Failed to fetch {yf_symbol}: {last_err}")


def _clean(raw: pd.DataFrame) -> pd.DataFrame:
    if raw is None or raw.empty:
        return pd.DataFrame(columns=COLUMNS)
    df = raw.reset_index().rename(
        columns={
            "Date": "date", "Open": "open", "High": "high",
            "Low": "low", "Close": "close", "Volume": "volume",
        }
    )
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.date
    df = df.dropna(subset=["open", "high", "low", "close"])
    df = df.drop_duplicates(subset="date", keep="last")
    df["volume"] = df["volume"].fillna(0).astype("int64")
    return df[COLUMNS]