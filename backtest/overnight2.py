import numpy as np, pandas as pd, yfinance as yf
COST = 0.0003
def get(s):
    d = yf.download(s, start="2006-01-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d[["Open","High","Low","Close"]].dropna()
def pf(x): return round(x[x>0].sum()/-x[x<0].sum(), 2)
for sym in ("^GSPC", "^NDX", "^DJI"):
    d = get(sym); O, H, L, C = d.Open, d.High, d.Low, d.Close
    ibs = ((C - L)/(H - L)).where(H > L, 0.5); nxt = (O.shift(-2)/O.shift(-1) - 1 - COST)
    print(f"\n=== {sym}: practical version (next open -> following open). PF 2008-21 / PF 2022-now / trades per yr")
    grid = []
    for n in (20, 25, 30):
        for k in (2.0, 2.5, 3.0):
            for ib in (0.2, 0.3, 0.4):
                band = H.rolling(10).max() - k*(H - L).rolling(n).mean()
                sig = (C < band) & (ibs < ib) & (d.index >= "2008-01-01")
                r = nxt[sig].dropna(); a, b = r[r.index < "2022"], r[r.index >= "2022"]
                grid.append((n, k, ib, pf(a), pf(b), round(len(r)/18.9, 1)))
    g = pd.DataFrame(grid, columns=["ATRlen","k","IBS<","PF_08_21","PF_22_now","per_yr"])
    print(g.to_string(index=False))
    print(f"settings profitable in both periods: {((g.PF_08_21>1)&(g.PF_22_now>1)).sum()}/{len(g)}; median PF {g.PF_08_21.median()} / {g.PF_22_now.median()}")
    band = H.rolling(10).max() - 2.5*(H - L).rolling(25).mean(); sig = (C < band) & (ibs < 0.3) & (d.index >= "2008-01-01")
    r = nxt[sig].dropna()
    print(f"base: total {r.sum()*100:.0f}% from {len(r)} trades; without best 5: {r.sort_values().iloc[:-5].sum()*100:.0f}%; worst trade {r.min()*100:.1f}%; best {r.max()*100:.1f}%")
    two = (O.shift(-3)/O.shift(-1) - 1 - COST)[sig].dropna()
    print(f"hold 2 days instead: PF {pf(two[two.index<'2022'])} / {pf(two[two.index>='2022'])}")
    # overlap with RSI2 positions held by the bot
    dd = C.diff(); au = dd.clip(lower=0).ewm(alpha=.5,adjust=False).mean(); ad = (-dd.clip(upper=0)).ewm(alpha=.5,adjust=False).mean()
    rsi = 100-100/(1+au/ad); rs = (rsi < 10) & (C > C.ewm(span=200,adjust=False).mean())
    same = (sig & rs).sum(); print(f"signals on the same day as an RSI(2) entry: {same}/{sig.sum()}")
    mr = r.groupby(r.index.to_period('M')).sum()
    rr = nxt[rs & (d.index >= '2008')].dropna(); mrr = rr.groupby(rr.index.to_period('M')).sum()
    print(f"monthly corr with RSI(2)-day returns: {pd.concat([mr, mrr], axis=1).fillna(0).corr().iloc[0,1]:.2f}")
