import pandas as pd

from app.signals.indicators import atr, ema, relative_strength, rsi, sma


def close_to(a, b, tol=1e-9):
    assert abs(a - b) < tol, f"{a} != {b}"


# SMA of 1..5 over 3 days is [nan, nan, 2, 3, 4]
s = sma(pd.Series([1, 2, 3, 4, 5], dtype=float), 3)
assert s.iloc[:2].isna().all()
assert list(s.iloc[2:]) == [2.0, 3.0, 4.0]

# EMA of a constant is that constant
close_to(ema(pd.Series([10.0] * 30), 20).iloc[-1], 10.0)

# RSI: a series that only rises gives 100, one that only falls gives 0
up = pd.Series(range(1, 40), dtype=float)
close_to(rsi(up).iloc[-1], 100.0)
close_to(rsi(up[::-1].reset_index(drop=True)).iloc[-1], 0.0)

# ATR: close 10, high 11, low 9 every day -> true range is always 2
n = 30
close_to(atr(pd.Series([11.0] * n), pd.Series([9.0] * n), pd.Series([10.0] * n)).iloc[-1], 2.0)

# Relative strength: stock doubles over 60 days, index flat -> +100 points
days = pd.date_range("2026-01-01", periods=61, freq="D")
stock = pd.Series([100.0] * 60 + [200.0], index=days)
index = pd.Series([1000.0] * 61, index=days)
close_to(relative_strength(stock, index, 60).iloc[-1], 1.0)

print("All indicator checks passed.")