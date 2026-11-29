from dataclasses import dataclass


@dataclass(frozen=True)
class Params:
    # Eligibility
    min_candles: int = 250            # new listings wait until they have this much history
    shock_pct: float = 0.25           # a one-day move bigger than this...
    cooloff_days: int = 60            # ...makes the stock ineligible for this many trading days
    min_traded_value: float = 5e7     # Rs 5 crore average daily traded value (20 days)

    # Trend
    sma50_slope_days: int = 10        # 50-day average must be higher than 10 days ago
    sma200_slope_days: int = 20       # 200-day average must be higher than 20 days ago
    swing_window: int = 60            # higher high / higher low compared with the 60 days before

    # Pullback setup
    high_lookback: int = 20           # recent swing high = highest high of the last 20 days
    min_depth: float = 0.03           # close at least 3% below that high...
    max_depth: float = 0.10           # ...but no more than 10% below it
    ema_touch_window: int = 3         # low touched the 20 EMA zone within the last 3 days
    ema_touch_tol: float = 0.01       # "touched" = low within 1% above the 20 EMA
    rsi_min: float = 40.0
    rsi_max: float = 55.0
    volume_window: int = 5            # recent volume compared with the 20-day average
    stop_lookback: int = 10           # stop goes below the lowest low of the last 10 days
    stop_buffer_atr: float = 0.25     # minus a quarter of an ATR
    min_risk_atr: float = 1.0         # stop at least 1 ATR away
    max_risk_atr: float = 3.0         # and at most 3 ATR away
    min_rr: float = 2.0               # minimum reward:risk

    # Target rule: "swing_high" (20-day high) or "fixed_r" (entry + target_r * risk)
    target_mode: str = "swing_high"
    target_r: float = 2.0

    # Expiry
    max_chase_risk_frac: float = 0.25   # skip if the open is above entry + 25% of the risk