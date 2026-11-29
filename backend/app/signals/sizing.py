import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Sizing:
    quantity: int
    position_value: float
    risk_amount: float
    affordable: bool
    note: str


def size_position(
    entry: float, stop: float, capital: float, risk_pct: float, max_position_pct: float
) -> Sizing:
    """Whole shares: limited by the risk budget and by the position cap."""
    risk_per_share = entry - stop
    if entry <= 0 or risk_per_share <= 0:
        return Sizing(0, 0.0, 0.0, False, "invalid entry or stop")

    eps = 1e-9  # guards against 4.9999999 from floating point
    by_risk = math.floor(capital * risk_pct / 100 / risk_per_share + eps)
    by_cap = math.floor(capital * max_position_pct / 100 / entry + eps)
    qty = min(by_risk, by_cap)

    if qty < 1:
        note = (
            "one share costs more than the position cap"
            if by_cap < 1
            else "risk per share is above the risk budget"
        )
        return Sizing(0, 0.0, 0.0, False, note)
    return Sizing(qty, round(qty * entry, 2), round(qty * risk_per_share, 2), True, "")