"""Which trades did the portfolio take, and which did it skip?

Usage (from the backend folder, after running both commands):
    python analyze_selection.py swing_high 100000
    python analyze_selection.py fixed_r 10000
"""
import sys
from pathlib import Path

import pandas as pd

target = sys.argv[1] if len(sys.argv) > 1 else "swing_high"
capital = sys.argv[2] if len(sys.argv) > 2 else "100000"
folder = Path(sys.argv[3]) if len(sys.argv) > 3 else Path("backtests")

everything = pd.read_csv(folder / f"trades_{target}.csv", parse_dates=["entry_date"])
taken = pd.read_csv(folder / f"portfolio_{target}_{capital}.csv", parse_dates=["entry_date"])

key = ["symbol", "entry_date"]
flag = taken[key].drop_duplicates().assign(taken=True)
merged = everything.merge(flag, on=key, how="left")
merged["taken"] = merged["taken"].fillna(False).astype(bool)

print(f"Rule {target}, portfolio capital Rs {int(capital):,}")
print(f"Unconstrained trades: {len(everything)}   portfolio trades: {len(taken)}   "
      f"of which also in the unconstrained set: {int(merged['taken'].sum())}\n")

for name, g in (("taken", merged[merged["taken"]]), ("skipped", merged[~merged["taken"]]), ("all", merged)):
    n = len(g)
    if n == 0:
        print(f"{name:<8} 0 trades")
        continue
    se = g["r_gross"].std(ddof=1) / n ** 0.5 if n > 1 else float("nan")
    print(f"{name:<8}{n:>5} trades   mean gross R {g['r_gross'].mean():+.3f}  (one standard error {se:.3f})   "
          f"win rate {(g['net'] > 0).mean():.1%}")

print("\nBy entry year (trades taken / skipped, mean gross R of each):")
rows = []
for y, g in merged.groupby(merged["entry_date"].dt.year):
    t, s = g[g["taken"]], g[~g["taken"]]
    rows.append((y, len(t), len(s),
                 t["r_gross"].mean() if len(t) else float("nan"),
                 s["r_gross"].mean() if len(s) else float("nan")))
print(f"  {'year':<6}{'taken':>6}{'skipped':>8}{'taken_R':>9}{'skipped_R':>11}")
for y, a, b, ra, rb in rows:
    print(f"  {y:<6}{a:>6}{b:>8}{ra:>+9.2f}{rb:>+11.2f}")

print("\nCaution: the gap between 'taken' and 'skipped' is a sampling effect unless it is much larger "
      "than the standard errors above.")