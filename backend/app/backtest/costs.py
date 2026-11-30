from dataclasses import dataclass


@dataclass(frozen=True)
class Costs:
    brokerage: float = 0.0          # Rs per order; delivery is free for retail clients
    stt_pct: float = 0.1            # % of value, on buy and on sell
    exchange_pct: float = 0.00322   # NSE transaction charge, % of value
    sebi_per_crore: float = 10.0    # Rs per crore of value
    stamp_buy_pct: float = 0.015    # % of value, buy side only
    gst_pct: float = 18.0           # on brokerage + exchange + SEBI charges
    dp_charge_sell: float = 15.34   # Rs per scrip per sale, GST included
    slippage_pct: float = 0.05      # assumed, per side, against you


def charges(value: float, side: str, c: Costs = Costs()) -> float:
    """Taxes and fees for one side of a delivery trade. side is 'buy' or 'sell'."""
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    stt = value * c.stt_pct / 100
    exchange = value * c.exchange_pct / 100
    sebi = value * c.sebi_per_crore / 1e7
    gst = (c.brokerage + exchange + sebi) * c.gst_pct / 100
    stamp = value * c.stamp_buy_pct / 100 if side == "buy" else 0.0
    dp = c.dp_charge_sell if side == "sell" else 0.0
    return c.brokerage + stt + exchange + sebi + gst + stamp + dp


def buy_fill(price: float, c: Costs = Costs()) -> float:
    """What you actually pay per share: slippage pushes the price up."""
    return price * (1 + c.slippage_pct / 100)


def sell_fill(price: float, c: Costs = Costs()) -> float:
    """What you actually receive per share: slippage pushes the price down."""
    return price * (1 - c.slippage_pct / 100)


def round_trip(entry: float, exit_: float, qty: int, c: Costs = Costs()) -> dict:
    """Buy at `entry`, sell at `exit_` (quoted prices, before slippage)."""
    buy, sell = buy_fill(entry, c), sell_fill(exit_, c)
    gross = (exit_ - entry) * qty
    slippage = ((buy - entry) + (exit_ - sell)) * qty
    fees = charges(buy * qty, "buy", c) + charges(sell * qty, "sell", c)
    return {"gross": gross, "slippage": slippage, "fees": fees, "net": gross - slippage - fees}