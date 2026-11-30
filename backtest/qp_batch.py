"""Quantpedia batch: (1) gold festival drift, (2) gold/BTC dual momentum, (3) gold+bond 12m regime, (4) 3-down-day pullback above SMA200, 1-day hold."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf, holidays
def dl(t, start="2004-11-01"):
    d = yf.download(t, start=start, auto_adjust=True, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d.dropna(subset=["Close"]); d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d
def S(x, ann=252): return x.mean() / x.std() * np.sqrt(ann) if x.std() > 0 else 0
def dd(x): e = (1 + x).cumprod(); return (e / e.cummax() - 1).min() * 100
def per(x, a, b, ann=252):
    x = x[(x.index >= a) & (x.index < b)]; return f"Sharpe {S(x,ann):5.2f} ret {x.mean()*ann*100:5.1f}%/yr DD {dd(x):4.0f}%"

print("=== (1) GOLD FESTIVAL DRIFT (GLD): long D-1..D+2 around Christmas, Eid al-Fitr, Diwali, Lunar New Year ===")
yrs = range(2005, 2027); fest = {}
for y in yrs:
    fest.setdefault("Christmas", []).append(pd.Timestamp(y, 12, 25))
    for dt, nm in holidays.China(years=y).items():
        if "Spring Festival" in nm or "Chinese New Year" in nm: fest.setdefault("LunarNY", []).append(pd.Timestamp(dt))
    for dt, nm in holidays.India(years=y).items():
        if "Diwali" in nm or "Deepavali" in nm: fest.setdefault("Diwali", []).append(pd.Timestamp(dt))
    for dt, nm in holidays.Turkey(years=y).items():
        if "Ramadan Feast" in nm or "Eid al-Fitr" in nm: fest.setdefault("Eid", []).append(pd.Timestamp(dt))
for k, v in fest.items():
    v = sorted(set(v)); fest[k] = [d for i, d in enumerate(v) if i == 0 or (d - v[i - 1]).days > 20]   # first day only
    print(f"  {k}: {len(fest[k])} dates, e.g. {[str(d.date()) for d in fest[k][-3:]]}")
g = dl("GLD"); r = g.Close.pct_change().fillna(0); idx = g.index
def window_mask(dates, pre=1, post=2):
    m = pd.Series(False, idx)
    for d in dates:
        k = idx.searchsorted(d)                                   # first trading day on/after the festival
        lo, hi = max(k - pre, 0), min(k + post, len(idx) - 1); m.iloc[lo:hi + 1] = True
    return m
allm = pd.Series(False, idx)
for k, v in fest.items():
    m = window_mask(v); allm |= m; x = (r * m.shift(1).fillna(False)) - (m.astype(int).diff().clip(lower=0).shift(1).fillna(0) * 3e-4)
    ev = x[m.shift(1).fillna(False)]; tot = ev.groupby((~m.shift(1).fillna(False)).cumsum()).sum()
    print(f"  {k:9s}: avg per event {tot.mean()*100:+.2f}% (n={len(tot)}) | win {(tot>0).mean()*100:.0f}% | 05-15 avg {tot[tot.index<tot.index[len(tot)//2]].mean()*100:+.2f}% / later {tot[tot.index>=tot.index[len(tot)//2]].mean()*100:+.2f}%")
mm = allm.shift(1).fillna(False); x = r * mm - allm.astype(int).diff().abs().shift(1).fillna(0) * 1.5e-4
print(f"  ALL festivals: days in market {mm.mean()*100:.0f}% | avg {r[mm].mean()*1e4:+.1f}bp/day vs all days {r.mean()*1e4:+.1f}bp/day | 05-15 {per(x,'2005','2016')} | 16-now {per(x,'2016','2100')}")
rng = np.random.default_rng(0); pl = []
for _ in range(500):
    rd = [d + pd.Timedelta(days=int(rng.integers(-60, 60))) for v in fest.values() for d in v]
    pm = window_mask(rd).shift(1).fillna(False); pl.append(r[pm].mean())
print(f"  placebo (same windows shifted randomly +/-60d): avg {np.mean(pl)*1e4:+.1f}bp/day, 95th {np.percentile(pl,95)*1e4:+.1f} -> real beats {np.mean(np.array(pl) < r[mm].mean())*100:.0f}%")

print("\n=== (2) GOLD vs BITCOIN DUAL MOMENTUM (weekly, Wed close): hold the stronger if its X-week return > 0, else cash ===")
b = dl("BTC-USD", "2014-09-01").Close; gc = g.Close
W = pd.DataFrame({"G": gc, "B": b}).dropna().resample("W-WED").last().dropna(); wr = W.pct_change()
for lbs in ((4,), (8,), (12,), (4, 8, 12)):
    w = pd.DataFrame(0.0, W.index, ["G", "B"])
    for lb in lbs:
        m = W.pct_change(lb); pick_b = (m.B > m.G) & (m.B > 0); pick_g = (m.G >= m.B) & (m.G > 0)
        w["B"] += pick_b / len(lbs); w["G"] += pick_g / len(lbs)
    cost = w.diff().abs().sum(axis=1).shift(1).fillna(0) * 1e-3
    x = (w.shift(1) * wr).sum(axis=1) - cost
    print(f"  lookback {str(lbs):11s}: 18-21 {per(x,'2018','2022',52)} | 22-now {per(x,'2022','2100',52)} | 15-17 {per(x,'2015','2018',52)}")
for k_, col in (("gold only", "G"), ("bitcoin only", "B")):
    print(f"  {k_:22s}: 18-21 {per(wr[col],'2018','2022',52)} | 22-now {per(wr[col],'2022','2100',52)}")
btc_tr = (W.B > W.B.rolling(7).mean()).astype(float)        # ~ our 50d trend, weekly proxy
print(f"  ~our BTC trend (weekly proxy): 18-21 {per(btc_tr.shift(1)*wr.B,'2018','2022',52)} | 22-now {per(btc_tr.shift(1)*wr.B,'2022','2100',52)}")

print("\n=== (3) GOLD + BOND REGIME: hold gold for the month if GLD AND IEF 12-month returns are both > 0 ===")
ief = dl("IEF").Close; M = pd.DataFrame({"G": gc, "I": ief}).dropna().resample("ME").last(); mr = M.pct_change()
sig = ((M.G.pct_change(12) > 0) & (M.I.pct_change(12) > 0)).astype(float); x = sig.shift(1) * mr.G - sig.diff().abs().shift(1).fillna(0) * 3e-4
print(f"  rule:   06-15 {per(x,'2006','2016',12)} | 16-21 {per(x,'2016','2022',12)} | 22-now {per(x,'2022','2100',12)} | in gold {sig.mean()*100:.0f}% of months")
print(f"  gold:   06-15 {per(mr.G,'2006','2016',12)} | 16-21 {per(mr.G,'2016','2022',12)} | 22-now {per(mr.G,'2022','2100',12)}")
sg = (M.G.pct_change(12) > 0).astype(float); xg = sg.shift(1) * mr.G
print(f"  gold 12m>0 only: 06-15 {per(xg,'2006','2016',12)} | 16-21 {per(xg,'2016','2022',12)} | 22-now {per(xg,'2022','2100',12)}")

print("\n=== (4) PULLBACK: close > SMA200 and N down days in a row -> hold 1 day (close->close, and next open->close) ===")
for nm, t, cost in (("US500", "^GSPC", 3e-4), ("XAUUSD", "GC=F", 3e-4), ("EURUSD", "EURUSD=X", 1.5e-4), ("GER40", "^GDAXI", 4e-4)):
    d = dl(t, "2003-01-01"); c = d.Close; rr = c.pct_change()
    for N in (2, 3):
        sig = (c > c.rolling(200).mean()) & (rr < 0).rolling(N).sum().eq(N)
        cc = (c.shift(-1) / c - 1 - cost)[sig].dropna()
        oc = (d.Close.shift(-1) / d.Open.shift(-1) - 1 - cost)[sig].dropna()
        f = lambda t_, a, b_: (lambda q: f"n={len(q):3d} avg {q.mean()*1e4:+5.1f}bp PF {q[q>0].sum()/-q[q<0].sum():.2f}")(t_[(t_.index >= a) & (t_.index < b_)])
        line = f"  {nm:6s} {N} down: close->close 08-21 {f(cc,'2008','2022')} | 22-now {f(cc,'2022','2100')}"
        if nm in ("US500", "GER40"): line += f" || open->close 22-now {f(oc,'2022','2100')}"
        print(line)
