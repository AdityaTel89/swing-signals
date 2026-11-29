from app.signals.sizing import size_position

CAP, RISK, POS = 10000, 1, 50  # Rs 10,000 capital, 1% risk, 50% position cap

# risk/share 20 -> 5 shares by risk, 10 by cap -> 5 shares, Rs 100 at risk
s = size_position(500, 480, CAP, RISK, POS)
assert (s.quantity, s.position_value, s.risk_amount, s.affordable) == (5, 2500.0, 100.0, True)

# risk/share 100 -> 1 share by risk, 2 by cap -> 1 share
s = size_position(2000, 1900, CAP, RISK, POS)
assert (s.quantity, s.risk_amount) == (1, 100.0)

# one share costs Rs 10,000, the cap is Rs 5,000 -> not affordable
s = size_position(10000, 9800, CAP, RISK, POS)
assert not s.affordable and s.quantity == 0 and "position cap" in s.note

# risk/share 150 is above the Rs 100 risk budget -> not affordable
s = size_position(300, 150, CAP, RISK, POS)
assert not s.affordable and "risk budget" in s.note

# tiny stop: 100 shares by risk, but the cap allows only 50
s = size_position(100, 99, CAP, RISK, POS)
assert (s.quantity, s.position_value, s.risk_amount) == (50, 5000.0, 50.0)

print("All sizing checks passed.")