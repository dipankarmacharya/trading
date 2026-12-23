"""USDJPY rule (0.8x stop, exit 16 UTC) on FXCM 1-minute data 2015-2026, split by:
 #2 regime (volatility percentile, trend alignment), #5 entry method (stop / 15-min close confirm / retest),
 #6 correlation (EURUSD confirming the USD move or not)."""
import gzip, io, time, urllib.request, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
def get(pair):
    def wk(a):
        y, w = a; url = f"https://candledata.fxcorporate.com/m1/{pair}/{y}/{w}.csv.gz"
        for k in range(4):
            try:
                raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl/8.5.0"}), timeout=30).read()
                return pd.read_csv(io.BytesIO(gzip.decompress(raw)))
            except Exception as e:
                if "404" in str(e): return None
                time.sleep(2 + k)
    with ThreadPoolExecutor(6) as ex:
        parts = [p for p in ex.map(wk, [(y, w) for y in range(2015, 2027) for w in range(1, 54)]) if p is not None and len(p)]
    d = pd.concat(parts); d.index = pd.to_datetime(d.DateTime, format="%m/%d/%Y %H:%M:%S.%f", utc=True)
    d = d.sort_index(); d = d[~d.index.duplicated()]; d = d[d.index.dayofweek < 5]
    return pd.DataFrame({"h": (d.BidHigh + d.AskHigh) / 2, "l": (d.BidLow + d.AskLow) / 2, "c": (d.BidClose + d.AskClose) / 2,
                         "spr": d.AskClose - d.BidClose})
J = get("USDJPY"); E = get("EURUSD")["c"]
print("USDJPY m1", len(J), J.index[0].date(), J.index[-1].date(), "| EURUSD m1", len(E), flush=True)
COST = max(J.spr.median(), .015); SF = 0.8
daily = J.resample("1D").agg({"h": "max", "l": "min", "c": "last"}).dropna()
daily = daily[daily.index.dayofweek < 5]
drng = (daily.h - daily.l); atr20 = drng.rolling(20).mean().shift(1)
atr_pct = atr20.rolling(250, min_periods=120).rank(pct=True)
sma50 = daily.c.rolling(50).mean().shift(1); trend = np.sign(daily.c.shift(1) - sma50)
H, L, C = J.h.values, J.l.values, J.c.values
mins = (J.index.hour * 60 + J.index.minute).values
groups = pd.Series(np.arange(len(J)), index=J.index.normalize()).groupby(level=0)
rows = []
for day, ix in groups:
    ix = ix.values; m = mins[ix]
    r = ix[(m >= 60) & (m < 240)]
    if len(r) < 150: continue
    hi, lo = H[r].max(), L[r].min(); R = hi - lo
    if R <= 0: continue
    a = ix[(m >= 240) & (m < 960)]
    if len(a) < 100: continue
    # first touch
    t0 = None
    for k, j in enumerate(a):
        up, dn = H[j] >= hi, L[j] <= lo
        if up and dn: t0 = None; break
        if up or dn: t0 = k; side = 1 if up else -1; break
    if t0 is None: continue
    lvl = hi if side == 1 else lo; stop = lvl - side * SF * R; risk0 = SF * R
    def follow(k0, e):
        risk = abs(e - stop)
        if risk <= 0: return np.nan
        for j in a[k0 + 1:]:
            if (side == 1 and L[j] <= stop) or (side == -1 and H[j] >= stop): return -1 - COST / risk
        return side * (C[a[-1]] - e) / risk - COST / risk
    res_stop = follow(t0, lvl)
    # confirmation: first 15-min bar close beyond level, at or after the touch (close of minute ending :14,:29,:44,:59)
    res_conf = np.nan
    for k in range(t0, len(a)):
        j = a[k]
        if m[np.searchsorted(ix, j)] % 15 == 14:
            if (side == 1 and L[a[t0:k + 1]].min() <= stop) or (side == -1 and H[a[t0:k + 1]].max() >= stop): break
            if side * (C[j] - lvl) > 0: res_conf = follow(k, C[j]); break
    # retest: after the touch, price comes back to the level within 3h (limit fill at level)
    res_ret = np.nan
    for k in range(t0 + 1, min(len(a), t0 + 180)):
        j = a[k]
        if (side == 1 and L[j] <= stop) or (side == -1 and H[j] >= stop): break
        if (side == 1 and L[j] <= lvl) or (side == -1 and H[j] >= lvl):
            res_ret = follow(k, lvl); break
    # correlation: EURUSD move from 01:00 UTC to the touch minute
    tt = J.index[a[t0]]; e0 = E.asof(day + pd.Timedelta(hours=1)); e1 = E.asof(tt)
    eur = np.sign(e1 - e0) if pd.notna(e0) and pd.notna(e1) else 0
    usd_confirm = (eur == -side)
    dd = day.tz_localize(None) if day.tz is not None else day
    rows.append(dict(day=day, side=side, R_stop=res_stop, R_conf=res_conf, R_ret=res_ret, usd_confirm=usd_confirm,
                     vol=atr_pct.get(day, np.nan), trend_align=(trend.get(day, 0) == side), range_pips=R * 100))
t = pd.DataFrame(rows); mid = pd.Timestamp("2021-01-01", tz="UTC")
def st(x):
    x = x.dropna(); w, l = x[x > 0].sum(), -x[x < 0].sum()
    return f"n={len(x):4d} PF {w/l:4.2f} avg {x.mean():+.3f}R" if len(x) > 30 else f"n={len(x)}"
def show(lab, sel, col="R_stop"):
    a, b = t[sel & (t.day < mid)][col], t[sel & (t.day >= mid)][col]
    print(f"  {lab:44s} 2015-20 {st(a)} | 2021-26 {st(b)}")
ALL = np.ones(len(t), bool)
print("\nBASELINE (stop entry, 0.8x stop)"); show("all trades", ALL)
print("\n#2 REGIME: volatility (20-day ATR percentile vs last year)")
show("calm (vol below 33rd pct)", t.vol < .33); show("normal (33-67)", (t.vol >= .33) & (t.vol < .67)); show("wild (above 67th pct)", t.vol >= .67)
print("#2 REGIME: trend (yesterday's close vs 50-day average)")
show("breakout WITH the trend", t.trend_align); show("breakout AGAINST the trend", ~t.trend_align)
print("\n#5 ENTRY METHOD")
show("stop order at the level (current)", ALL, "R_stop"); show("wait for a 15-min close beyond the level", ALL, "R_conf"); show("wait for a retest of the level (limit)", ALL, "R_ret")
print("  share of days the retest fills:", f"{t.R_ret.notna().mean()*100:.0f}%", "| confirm fills:", f"{t.R_conf.notna().mean()*100:.0f}%")
print("\n#6 CORRELATION (EURUSD 01:00 UTC -> breakout)")
show("EURUSD confirms the USD move", t.usd_confirm); show("EURUSD contradicts / flat", ~t.usd_confirm)
print("\n#4 FAILED SETUPS: range size")
q = t.range_pips.quantile([.33, .67]).values
show(f"narrow range (< {q[0]:.0f} pips)", t.range_pips < q[0]); show("medium", (t.range_pips >= q[0]) & (t.range_pips < q[1])); show(f"wide range (> {q[1]:.0f} pips)", t.range_pips >= q[1])
print("  long vs short:"); show("buy breakouts", t.side == 1); show("sell breakouts", t.side == -1)
