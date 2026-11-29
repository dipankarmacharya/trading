import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
d = yf.download("GLD", start="2005-01-01", auto_adjust=False, progress=False)
if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
c = d.Close; r = c.pct_change().dropna(); idx = r.index; ym = idx.to_period("M"); s = pd.Series(1, index=idx)
fe = s[::-1].groupby(ym[::-1]).cumsum()[::-1]; fs = s.groupby(ym).cumsum()
for en, ex in ((2, 4), (1, 3), (3, 3), (5, 4)):
    # daily return r[t] is earned when holding over day t; window = last `en` days of month + first `ex` days of next
    win = (fe <= en) | (fs <= ex)
    print(f"\nToM window: last {en} days + first {ex} days ({win.mean()*100:.0f}% of days)")
    for a, b, lab in (("2005", "2022", "2005-21"), ("2022", "2100", "2022-now"), ("2005", "2100", "all")):
        m = (idx >= a) & (idx < b); x_in = r[m & win]; x_out = r[m & ~win]
        diff = x_in.mean() - x_out.mean(); se = np.sqrt(x_in.var() / len(x_in) + x_out.var() / len(x_out))
        print(f"  {lab:9s} in-window {x_in.mean()*1e4:+.1f}bp/day  other days {x_out.mean()*1e4:+.1f}bp/day  "
              f"difference {diff*1e4:+.1f}bp t={diff/se:+.2f}")
    # placebo: same-length windows at every other point of the month
    vals = []
    for shift in range(3, 16):
        w2 = win.shift(shift).fillna(False)
        vals.append(r[w2].mean() * 1e4)
    print(f"  placebo windows (shifted 3-15 days): mean {np.mean(vals):+.1f}bp/day, max {np.max(vals):+.1f}; real window {r[win].mean()*1e4:+.1f}")
