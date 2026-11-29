"""Index + gold hunt (new ideas). Periods 2008-21 vs 2022-now. Costs: US500/NAS100/US30 3bp, GER40 4bp, gold 3bp, silver 6bp round trip."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250)
def dl(t, start="2003-01-01", **k):
    d = yf.download(t, start=start, auto_adjust=False, progress=False, **k) if "period" not in k else yf.download(t, auto_adjust=False, progress=False, **k)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    if "interval" not in k: d.index = pd.DatetimeIndex(d.index).tz_localize(None)
    return d.dropna(subset=["Close"])
def ev(t, a, b):
    t = t[(t.index >= a) & (t.index < b)].dropna()
    if len(t) < 8: return f"n={len(t)}"
    pf = t[t > 0].sum() / -t[t < 0].sum() if (t < 0).any() else 99; s = t.sort_values()
    pf5 = s.iloc[:-5][s.iloc[:-5] > 0].sum() / -s[s < 0].sum() if (s < 0).any() else 99
    yrs = max((t.index[-1] - t.index[0]).days / 365, 1)
    return f"n={len(t):4d} ({len(t)/yrs:4.1f}/yr) avg {t.mean()*1e4:+6.1f}bp win {(t>0).mean()*100:3.0f}% PF {pf:4.2f} (-top5 {pf5:4.2f})"
def show(lab, t): print(f"  {lab:52s} | 08-21: {ev(t,'2008','2022')} | 22-now: {ev(t,'2022','2100')}")
IDX = {"US500": ("^GSPC", 3e-4), "NAS100": ("^NDX", 3e-4), "US30": ("^DJI", 3e-4), "GER40": ("^GDAXI", 4e-4)}
D = {k: dl(v[0]) for k, v in IDX.items()}

print("=== 1) PRE-HOLIDAY: last trading day before an exchange holiday (holidays = weekdays missing from the data) ===")
for m, d in D.items():
    cost = IDX[m][1]; idx = d.index; bd = pd.bdate_range(idx[0], idx[-1]); hol = bd.difference(idx)
    pre = [idx[idx < h][-1] for h in hol if (idx < h).any()]; pre = pd.DatetimeIndex(sorted(set(pre)))
    cc = d.Close.pct_change(); oc = d.Close / d.Open - 1
    show(f"{m} pre-holiday close->close", cc.reindex(pre) - cost)
    if m != "GER40": show(f"{m} pre-holiday open->close (buy at open)", oc.reindex(pre) - cost)
    rnd = [cc[cc.index >= '2008'].sample(len(pre[pre >= '2008']), random_state=i).mean() for i in range(300)]
    print(f"      placebo random days avg {np.mean(rnd)*1e4:+.1f}bp (95th pct {np.percentile(rnd,95)*1e4:+.1f})")

print("\n=== 2) OPTION-EXPIRATION WEEK (week containing the 3rd Friday): hold Fri close -> opex Fri close; and the week after ===")
for m in ("US500", "NAS100", "US30"):
    d = D[m]; c = d.Close; cost = IDX[m][1]; res, aft = {}, {}
    for p in pd.period_range(c.index[0], c.index[-1], freq="M"):
        fr = pd.date_range(p.start_time, p.end_time, freq="W-FRI")
        if len(fr) < 3: continue
        f3 = fr[2]; prev = c[c.index <= f3 - pd.Timedelta(days=7)]; on = c[c.index <= f3]; nx = c[c.index <= f3 + pd.Timedelta(days=7)]
        if len(prev) and len(on) and on.index[-1] > prev.index[-1]: res[on.index[-1]] = on.iloc[-1] / prev.iloc[-1] - 1 - cost
        if len(on) and len(nx) and nx.index[-1] > on.index[-1]: aft[nx.index[-1]] = nx.iloc[-1] / on.iloc[-1] - 1
    show(f"{m} opex week long", pd.Series(res)); show(f"{m} week AFTER opex short", -pd.Series(aft) - cost)
    wk = c.resample("W-FRI").last().pct_change().dropna(); print(f"      avg of ALL weeks: {wk[wk.index>='2008'].mean()*1e4:+.1f}bp")

print("\n=== 3) VIX STRETCH (Connors-style): VIX close >= X% above its 10d average for N days -> buy US500/NAS100 at close, exit RSI2>65 or 7d ===")
vix = dl("^VIX").Close
for m in ("US500", "NAS100"):
    d = D[m]; c = d.Close; v = vix.reindex(c.index).ffill(); cost = IDX[m][1]
    dd = c.diff(); au = dd.clip(lower=0).ewm(alpha=.5, adjust=False).mean(); ad = (-dd.clip(upper=0)).ewm(alpha=.5, adjust=False).mean(); r2 = (100 - 100/(1+au/ad)).values
    for X, N in ((5, 3), (10, 3), (10, 1), (20, 1)):
        st = (v > v.rolling(10).mean() * (1 + X/100)).astype(int).rolling(N).sum() == N
        out = {}; i = 200; vv = c.values; sig = st.values
        while i < len(vv) - 1:
            if not sig[i]: i += 1; continue
            j = i + 1
            while j < len(vv) - 1 and j - i < 7 and r2[j] <= 65: j += 1
            out[c.index[i]] = vv[j] / vv[i] - 1 - cost; i = j
        show(f"{m} VIX >{X}% over 10d avg for {N}d", pd.Series(out))

print("\n=== 4) MONTH-END PENSION REBALANCING: stocks vs bonds (SPY vs TLT) month-to-date up to 6 days before month end ===")
spy, tlt = dl("SPY").Close, dl("TLT").Close
for m in ("US500", "NAS100"):
    c = D[m].Close; cost = IDX[m][1]; rows = []
    for p, g in c.groupby(c.index.to_period("M")):
        if len(g) < 15: continue
        t6, tend = g.index[-6], g.index[-2]       # trade from 6th-last close to 2nd-last close (avoid the live ToM day)
        ps = c[c.index < g.index[0]]
        if not len(ps): continue
        s0 = spy[spy.index < g.index[0]]; b0 = tlt[tlt.index < g.index[0]]
        if not len(s0) or not len(b0) or t6 not in spy.index or t6 not in tlt.index: continue
        gap = (spy[t6] / s0.iloc[-1] - 1) - (tlt[t6] / b0.iloc[-1] - 1)
        rows.append((tend, gap, g[tend] / g[t6] - 1))
    z = pd.DataFrame(rows, columns=["d", "gap", "r"]).set_index("d")
    for th in (0.0, 0.03):
        x = pd.Series(np.where(z.gap > th, -1, np.where(z.gap < -th, 1, 0)), z.index) * z.r - cost
        show(f"{m} short if stocks beat bonds by >{th*100:.0f}% (long if opposite)", x[x != -cost])
    print(f"      corr(gap, next ~4 days) 08-21 {z[z.index<'2022'].corr().iloc[0,1]:+.2f} | 22-now {z[z.index>='2022'].corr().iloc[0,1]:+.2f}")

print("\n=== 5) NAS100 vs US500 RELATIVE MEAN REVERSION: 5-day relative move z-score beyond 2 -> fade for 5 days (pair trade) ===")
rel = np.log(D["NAS100"].Close / D["US500"].Close).dropna(); r5 = rel.diff(5); z = (r5 - r5.rolling(250).mean()) / r5.rolling(250).std()
for th in (1.5, 2.0):
    out = {}; i = 260; vals = rel.values; zz = z.values
    while i < len(vals) - 6:
        if abs(zz[i]) < th: i += 1; continue
        s = -np.sign(zz[i]); out[rel.index[i]] = s * (vals[i + 5] - vals[i]) - 6e-4; i += 5
    show(f"NAS100/US500 pair fade |z|>{th}", pd.Series(out))

print("\n=== 6) GOLD: by session (GC=F hourly ~2y, UTC) and GLD overnight vs day (2008+) ===")
h = dl("GC=F", period="730d", interval="1h"); h.index = h.index.tz_convert("UTC"); hr = h.Close.pct_change().dropna()
hr = hr[hr.abs() < .05]; half = hr.index[len(hr) // 2]
for lab, hrs in (("Asia 23-07 UTC (04:45-12:45 NPT)", list(range(23, 24)) + list(range(0, 7))), ("London 07-13", range(7, 13)), ("NY 13-21", range(13, 21))):
    a = hr[hr.index.hour.isin(hrs)]; s1 = a[a.index < half].groupby(a[a.index < half].index.date).sum(); s2 = a[a.index >= half].groupby(a[a.index >= half].index.date).sum()
    tt = lambda s: s.mean() / s.std() * np.sqrt(len(s))
    print(f"  {lab:34s}: yr1 {s1.mean()*1e4:+5.1f}bp/day (t {tt(s1):+.1f}) | yr2 {s2.mean()*1e4:+5.1f}bp/day (t {tt(s2):+.1f})")
g = dl("GLD"); on = g.Open / g.Close.shift() - 1; dy = g.Close / g.Open - 1
for a, b in (("2008", "2022"), ("2022", "2100")):
    print(f"  GLD {a}-{b[:4]}: overnight {on[(on.index>=a)&(on.index<b)].mean()*1e4:+.1f}bp/day  day {dy[(dy.index>=a)&(dy.index<b)].mean()*1e4:+.1f}bp/day")

print("\n=== 7) GOLD EXTREME DAY: |return| > 2x its 20d std -> fade (or follow) next 1/3 days ===")
gc = dl("GC=F", "2000-09-01").Close; r = gc.pct_change(); sd = r.rolling(20).std().shift()
for hold in (1, 3):
    fwd = gc.shift(-hold) / gc - 1; big = (r.abs() > 2 * sd)
    x = (-np.sign(r) * fwd - 3e-4)[big]; show(f"gold fade extreme day, hold {hold}d", x); show(f"gold FOLLOW extreme day, hold {hold}d", -x - 6e-4)

print("\n=== 8) GOLD/SILVER RATIO: ratio z-score (60d) beyond 2 -> long the cheap metal, short the rich one, exit z back to 0 or 15d ===")
si = dl("SI=F", "2000-09-01").Close; ix = gc.index.intersection(si.index); lr = np.log(gc[ix] / si[ix]); zz = ((lr - lr.rolling(60).mean()) / lr.rolling(60).std()).values
for th in (1.5, 2.0):
    out = {}; i = 70; v = lr.values
    while i < len(v) - 2:
        if abs(zz[i]) < th: i += 1; continue
        s = -np.sign(zz[i]); j = i + 1
        while j < len(v) - 1 and j - i < 15 and np.sign(zz[j]) == np.sign(zz[i]): j += 1
        out[lr.index[i]] = s * (v[j] - v[i]) - 9e-4; i = j
    show(f"gold/silver ratio fade |z|>{th}", pd.Series(out))

print("\n=== 9) GOLD SEASONALITY by month (avg % per month) and autumn (Sep-Nov) ===")
mo = gc.resample("ME").last().pct_change().dropna()
for a, b in (("2001", "2015"), ("2015", "2100")):
    q = mo[(mo.index >= a) & (mo.index < b)]; print(f"  {a}-{b[:4]}:", " ".join(f"{k}:{v*100:+.1f}" for k, v in q.groupby(q.index.month).mean().items()))

print("\n=== 10) GOLD AFTER STOCK CRASH DAY: US500 down >2% -> gold next 1/5 days ===")
spx = D["US500"].Close.pct_change(); gcx = gc.reindex(spx.index).ffill()
for hold in (1, 5):
    fwd = gcx.shift(-hold) / gcx - 1; show(f"long gold {hold}d after US500 < -2%", (fwd - 3e-4)[spx < -.02])
