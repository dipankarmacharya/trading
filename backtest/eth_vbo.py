"""ETH volatility breakout final check on hourly bars (~2y, realistic stop fills) + daily long history.
Level: day open +/- k x previous day's range. Exit at the day's end. Cost = 0.16% spread + slippage."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
def dl(t, **k):
    d = yf.download(t, auto_adjust=False, progress=False, **k)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    return d.dropna(subset=["Close"])
def tst(t):
    t = pd.Series(t, dtype=float)
    if len(t) < 8: return f"n={len(t)}"
    pf = t[t > 0].sum() / -t[t < 0].sum(); return f"n={len(t):4d} avg {t.mean()*1e4:+6.1f}bp win {(t>0).mean()*100:3.0f}% PF {pf:4.2f}"
h = dl("ETH-USD", period="730d", interval="1h"); h.index = h.index.tz_convert("UTC")
def run(k, start_hour=0, mode="oco", cost=0.0016, slip=0.0005):
    """mode: long / short / oco (first fill wins, other cancelled) / both (both can fill)"""
    hh = h.copy(); hh.index = hh.index - pd.Timedelta(hours=start_hour); out = {}
    days = list(hh.groupby(hh.index.floor("D")))
    for (d0, g0), (d1, g) in zip(days[:-1], days[1:]):
        if len(g) < 20 or len(g0) < 20: continue
        rg = g0.High.max() - g0.Low.min(); o = g.Open.iloc[0]; up, dn = o + k * rg, o - k * rg; c = g.Close.iloc[-1]
        bl = g[g.High >= up]; bs = g[g.Low <= dn]
        tl = bl.index[0] if len(bl) else None; ts = bs.index[0] if len(bs) else None
        rs = []
        if mode in ("long", "both", "oco") and tl is not None and not (mode == "oco" and ts is not None and ts < tl):
            f = max(up, bl.Open.iloc[0]); rs.append(c / f - 1 - cost - slip)
        if mode in ("short", "both", "oco") and ts is not None and not (mode == "oco" and tl is not None and tl <= ts):
            f = min(dn, bs.Open.iloc[0]); rs.append(f / c - 1 - cost - slip)
        if rs: out[d1] = sum(rs)
    return pd.Series(out, dtype=float)
print("=== ETH hourly, last ~2y, cost 0.16% + 0.05% slippage, day starts 00:00 UTC (05:45 Nepal) ===")
for k in (0.5, 0.6, 0.7, 0.8, 0.9):
    print(f" k={k}: " + " | ".join(f"{m}: {tst(run(k, mode=m))}" for m in ("long", "short", "oco")))
r = run(0.7, mode="oco"); half = r.index[len(r)//2]
print("\n k=0.7 OCO by half:", tst(r[r.index < half]), "||", tst(r[r.index >= half]))
print(" k=0.7 OCO by quarter (avg bp):", " ".join(f"{str(p)}:{v.mean()*1e4:+.0f}({len(v)})" for p, v in r.groupby(r.index.to_period('Q'))))
s = r.sort_values(); print(f" without top 5 days: PF {s.iloc[:-5][s.iloc[:-5]>0].sum()/-s[s<0].sum():.2f} | worst day {s.iloc[0]*100:.1f}% | best {s.iloc[-1]*100:.1f}%")
print(f" both-sides-allowed k=0.7: {tst(run(0.7, mode='both'))} | double fills (whipsaw) days: {(run(0.7,mode='long').index.intersection(run(0.7,mode='short').index)).size}")
print(" cost stress k=0.7 OCO: 0.30% total ->", tst(run(0.7, cost=.0025, slip=.0005)), "| 0.40% ->", tst(run(0.7, cost=.0035, slip=.0005)))
print("\n=== robustness: other day-start times (UTC) k=0.7 OCO ===")
for sh in (21, 22, 3, 6, 12):
    print(f"  day starts {sh:02d}:00 UTC: {tst(run(0.7, start_hour=sh if sh < 12 else sh))}")
# equity / drawdown with 1x notional per trade
eq = (1 + r).cumprod(); print(f"\n k=0.7 OCO at 1x notional: total {(eq.iloc[-1]-1)*100:+.0f}% over {len(r)} trades, max DD {(eq/eq.cummax()-1).min()*100:.0f}%")
print(" overlap with ETH 50d trend: share of long trades on days ETH was above 50d avg vs below:")
dd = dl("ETH-USD", period="3y"); dd.index = pd.DatetimeIndex(dd.index).tz_localize(None)
tr = (dd.Close > dd.Close.rolling(50).mean()).shift(1); L = run(0.7, mode="long"); S = run(0.7, mode="short")
Li = L.index.tz_localize(None); Si = S.index.tz_localize(None)
print(f"   longs in uptrend: {tst(L[tr.reindex(Li).fillna(False).values])} | longs in downtrend: {tst(L[~tr.reindex(Li).fillna(True).values])}")
print(f"   shorts in uptrend: {tst(S[tr.reindex(Si).fillna(False).values])} | shorts in downtrend: {tst(S[~tr.reindex(Si).fillna(True).values])}")
