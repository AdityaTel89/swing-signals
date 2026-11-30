from app.backtest.costs import Costs, charges, round_trip

NO_SLIP = Costs(slippage_pct=0.0)


def close_to(a, b, tol=1e-4):
    assert abs(a - b) < tol, f"{a} != {b}"


# Rs 5,000 buy: STT 5.00 + stamp 0.75 + exchange 0.161 + SEBI 0.005 + GST 0.02988
close_to(charges(5000, "buy"), 5.94588)
# Rs 5,000 sell: STT 5.00 + exchange 0.161 + SEBI 0.005 + GST 0.02988 + DP 15.34
close_to(charges(5000, "sell"), 20.53588)

# Buy 10 at 500, sell 10 at 540 with no slippage: gross 400, fees 5.94588 + 20.95155
r = round_trip(500, 540, 10, NO_SLIP)
close_to(r["gross"], 400.0)
close_to(r["fees"], 26.89743)
close_to(r["net"], 373.10257)
close_to(r["slippage"], 0.0)

# Flat trade with default slippage (0.05% each side) on Rs 5,000: slippage is Rs 5
r = round_trip(500, 500, 10)
close_to(r["slippage"], 5.0, 1e-9)
assert 26.4 < r["fees"] < 26.6
total = r["fees"] + r["slippage"]
print(
    f"Rs 5,000 round trip: fees Rs {r['fees']:.2f} + slippage Rs {r['slippage']:.2f} = Rs {total:.2f} "
    f"({total / 5000 * 100:.2f}% of the position, {total / 100 * 100:.0f}% of a Rs 100 risk)"
)

try:
    charges(1000, "hold")
    raise SystemExit("bad side was accepted")
except ValueError:
    pass

print("All cost checks passed.")