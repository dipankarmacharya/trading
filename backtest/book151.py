"""151 Trading Strategies: (3.14) daily pivot-point S/R and (6.5) index volatility targeting."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
M = {"US500": ("^GSPC", 3e-4), "NAS100": ("^NDX", 3e-4), "GER40": ("^GDAXI", 4e-4), "XAUUSD": ("GC=F", 3e-4),
     "USDJPY": ("JPY=X", 1.5e-4), "EURUSD": ("EURUSD=X", 1.5e-4), "BTCUSD": ("BTC-USD", 1e-3)}
def S(x, ann=252): return x.mean() / x.std() * np.sqrt(ann) if x.std() > 0 else 0
def tst(t):
    if len(t) < 20: return f"n={len(t)}"
    pf = t[t > 0].sum() / -t[t < 0].sum(); s = t.sort_values(); pf5 = s.iloc[:-5][s.iloc[:-5] > 0].sum() / -t[t < 0].sum()
    return f"n={len(t):4d} avg {t.mean()*1e4:+5.1f}bp win {(t>0).mean()*100:3.0f}% PF {pf:4.2f} (-top5 {pf5:4.2f})"
print("=== (3.14) PIVOT POINTS: C=(H+L+C)/3 of yesterday, R=2C-L, S=2C-H. At today's open: long if open>C (TP at R), short if open<C (TP at S); else exit at the close ===")
for k, (t, cost) in M.items():
    d = yf.download(t, start="2005-01-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d.dropna(); d.index = pd.DatetimeIndex(d.index).tz_localize(None)
    d = d[d.Open != d.Close.shift()]                          # drop fake opens (open = previous close)
    H, L, C, O = d.High, d.Low, d.Close, d.Open
    P = (H + L + C).shift() / 3; R = 2 * P - L.shift(); Sp = 2 * P - H.shift()
    lg = O > P; r_long = np.where(H >= R, R / O - 1, C / O - 1); r_short = np.where(L <= Sp, O / Sp - 1, O / C - 1)
    tr = pd.Series(np.where(lg, r_long, r_short), d.index) - cost
    tr = tr[(R > O) & (Sp < O)].dropna()                      # skip days opening beyond R/S
    lo = pd.Series(r_long, d.index)[lg] - cost; fo = pd.Series(np.where(lg, O / C - 1, C / O - 1), d.index) - cost  # fade = opposite
    print(f"  {k:7s} 08-21: {tst(tr[(tr.index>='2008')&(tr.index<'2022')])} | 22-now: {tst(tr[tr.index>='2022'])}")
    print(f"          long side only 22-now: {tst(lo[lo.index>='2022'].dropna())} | opposite (fade the pivot, exit at close) 22-now: {tst(fo[fo.index>='2022'].dropna())}")
print("\n=== (6.5) VOLATILITY TARGETING on indices: weight = target vol / 20d realised vol (cap 1.0 and 1.5), rebalanced when weight moves >20% ===")
for k in ("US500", "NAS100", "GER40"):
    t, cost = M[k]; d = yf.download(t, start="2003-01-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    c = d.Close.dropna(); c.index = pd.DatetimeIndex(c.index).tz_localize(None); r = c.pct_change().fillna(0)
    vol = r.rolling(20).std() * np.sqrt(252); tgt = vol.median()
    rows = [f"buy&hold {S(r[(r.index>='2008')&(r.index<'2022')]):.2f}/{S(r[r.index>='2022']):.2f}"]
    for cap in (1.0, 1.5):
        w = (tgt / vol).clip(upper=cap).fillna(0); cur, ws = 0.0, []
        for x in w.values:
            if cur == 0 or abs(x - cur) / max(cur, 1e-9) > .2: cur = x
            ws.append(cur)
        ws = pd.Series(ws, c.index).shift().fillna(0); x = ws * r - ws.diff().abs().fillna(0) * cost / 2
        e = (1 + x[x.index >= "2008"]).cumprod(); e0 = (1 + r[r.index >= "2008"]).cumprod()
        rows.append(f"vol-target cap {cap}: {S(x[(x.index>='2008')&(x.index<'2022')]):.2f}/{S(x[x.index>='2022']):.2f} "
                    f"(DD {(e/e.cummax()-1).min()*100:.0f}% vs {(e0/e0.cummax()-1).min()*100:.0f}%)")
    print(f"  {k:7s} Sharpe 08-21/22-now | target {tgt*100:.0f}% | " + " | ".join(rows))
