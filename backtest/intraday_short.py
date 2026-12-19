"""SSRN 3920557 'Square it off': short the index at the open, buy back at the close, every day.
Yahoo daily cash-index open/close. Cost per round trip in index points (CFD spread). Also the
paper's DAX filter: only after an overnight gap UP."""
import yfinance as yf, numpy as np, pandas as pd
IDX = {"^GDAXI": ("DAX/GER40", 2.0), "^FCHI": ("CAC40/FRA40", 2.0), "^GSPC": ("S&P500/SPX500", 0.6),
       "^NDX": ("Nasdaq100/NAS100", 2.0), "^DJI": ("Dow/US30", 3.0), "^FTSE": ("FTSE100/UK100", 1.5)}
def st(r):
    r = r.dropna()
    if len(r) == 0: return "no trades"
    pf = r[r > 0].sum() / -r[r < 0].sum()
    return f"n={len(r)} win {100*(r>0).mean():.0f}% PF {pf:.2f} avg {r.mean():+.2f} pts/day total {r.sum():+.0f} pts"
for tk, (name, cost) in IDX.items():
    d = yf.download(tk, start="2000-01-01", progress=False, auto_adjust=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d[["Open", "Close"]].dropna()
    d = d[(d.Open != d.Close.shift())]
    short = (d.Open - d.Close) - cost
    gap_up = d.Open > d.Close.shift()
    print(f"\n=== {name} ({tk}) {d.index[0].date()} .. {d.index[-1].date()}, cost {cost} pts")
    print(f"  short open->close, 2000-2014 (paper era): {st(short.loc['2000':'2014'])}")
    print(f"  short open->close, 2015-2026 (after paper): {st(short.loc['2015':])}")
    print(f"  short open->close, last 12 months: {st(short[short.index >= short.index.max() - pd.Timedelta(days=365)])}")
    print(f"  only after a gap up, 2015-2026: {st(short[gap_up].loc['2015':])}")
    s15 = short.loc['2015':]
    print("  by year (2015+):", " | ".join(f"{y}: {s.sum():+.0f}" for y, s in s15.groupby(s15.index.year)))
