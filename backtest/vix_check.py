"""VIX stretch: practical entries (next US open, ~20:15 Nepal) + overlap with the live RSI2 (US500) / Double-5 (NAS100)."""
exec(open("backtest/rsi2_exact.py").read().split("\nrows = []\nfor s in")[0])
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
vix = yf.download("^VIX", start="2003-01-01", auto_adjust=False, progress=False)
if isinstance(vix.columns, pd.MultiIndex): vix.columns = vix.columns.get_level_values(0)
vix = vix.Close; vix.index = pd.DatetimeIndex(vix.index).tz_localize(None)
def rsi2(c):
    d = c.diff(); au = d.clip(lower=0).ewm(alpha=.5, adjust=False).mean(); ad = (-d.clip(upper=0)).ewm(alpha=.5, adjust=False).mean()
    return 100 - 100 / (1 + au / ad), au, ad
def vix_trades(df, cost, X=10, N=1, L=10, exit_="tp", trend=None, maxd=7):
    """signal at US close; buy NEXT open. exit_: 'rsi65' = next open after close with RSI2>65; 'tp' = intraday TP at the RSI>50 price (bot style).
    5% stop. trend: None / 'sma200'. returns list of (sig_idx, entry_idx, exit_idx, ret)"""
    C = df.Close; v = vix.reindex(C.index).ffill(); r, au, ad = rsi2(C); tp = (C + (ad - au).clip(lower=0)).values
    sig = ((v > v.rolling(L).mean() * (1 + X / 100)).astype(int).rolling(N).sum() == N)
    if trend == "sma200": sig &= C > C.rolling(200).mean()
    sig = sig.values; O, H, Lo, Cv, rv = df.Open.values, df.High.values, df.Low.values, C.values, r.values; n = len(C); i = 200; out = []
    while i < n - 2:
        if not sig[i]: i += 1; continue
        e = O[i + 1]; stop = e * .95; j = i + 1; px = None
        while j < n - 1:
            if Lo[j] <= stop: px = min(O[j], stop); break
            if exit_ == "tp":
                x = tp[j - 1]
                if H[j] >= x and (j > i + 1 or x > e): px = max(O[j], x) if j > i + 1 else x; break
                if j - i >= maxd: px = Cv[j]; break
            else:
                if rv[j] > 65 or j - i >= maxd: px = O[j + 1]; j += 1; break
            j += 1
        if px is None: break
        out.append((i, i + 1, j, px / e - 1 - cost)); i = j + 1
    return out
def st(tr, idx, a, b):
    t = pd.Series([x[3] for x in tr], index=[idx[x[0]] for x in tr]); t = t[(t.index >= a) & (t.index < b)]
    if len(t) < 8: return f"n={len(t)}"
    s = t.sort_values(); pf = t[t > 0].sum() / -t[t < 0].sum(); pf5 = s.iloc[:-5][s.iloc[:-5] > 0].sum() / -t[t < 0].sum()
    yrs = (t.index[-1] - t.index[0]).days / 365
    return f"n={len(t):3d} ({len(t)/yrs:4.1f}/yr) avg {t.mean()*1e4:+5.0f}bp win {(t>0).mean()*100:3.0f}% PF {pf:4.2f} (-top5 {pf5:4.2f})"
def daily_pos(tr, n):
    p = np.zeros(n)
    for _, e, x, _ in tr: p[e:x + 1] = 1
    return p
for s, live_name in (("^GSPC", "RSI2"), ("^NDX", "Double-5")):
    d = get(s); cost = MKTS[s][1]; idx = d.index; n = len(d)
    print(f"\n==================== {MKTS[s][0]} (live: {live_name}) — buy at NEXT open after the signal ====================")
    for X, N in ((5, 3), (10, 1), (10, 3), (15, 1), (20, 1)):
        for ex in ("tp", "rsi65"):
            for tf in (None, "sma200"):
                tr = vix_trades(d, cost, X, N, exit_=ex, trend=tf)
                print(f"  VIX>{X:2d}% x{N}d exit={ex:5s} filter={str(tf):6s} | 08-21 {st(tr, idx, '2008', '2022')} | 22-now {st(tr, idx, '2022', '2100')}")
    print("  nearby lookbacks (X=10, N=1, tp):", " | ".join(f"L={L}: 22-now {st(vix_trades(d, cost, 10, 1, L=L), idx, '2022', '2100')[:60]}" for L in (5, 20)))
    # overlap with the live strategy
    base = vix_trades(d, cost, 10, 1, exit_="tp")
    live = rsi2_exact(d, cost) if s == "^GSPC" else double_exact(d, cost)
    lp = np.zeros(n)
    for dt in live.index:
        k = idx.get_loc(dt); lp[k + 1:k + 1 + 10] = 1            # approx live holding window (<=10d)
    vp = daily_pos(base, n)
    both = [t for t in base if lp[t[1]] == 1]; only = [t for t in base if lp[t[1]] == 0]
    print(f"  OVERLAP: {len(both)}/{len(base)} VIX trades start while {live_name} is (approx) already in a trade")
    print(f"     VIX trades NOT overlapping live: 08-21 {st(only, idx, '2008', '2022')} | 22-now {st(only, idx, '2022', '2100')}")
    # combined portfolio: live strategy alone vs live + VIX (each 1 unit), daily close-to-close approximation
    r = d.Close.pct_change().fillna(0).values
    lr = pd.Series(lp * r, idx); vr = pd.Series(vp * r, idx)
    for a, b in (("2008", "2022"), ("2022", "2100")):
        m = (idx >= a) & (idx < b); f = lambda x: x[m].mean() / x[m].std() * np.sqrt(252)
        print(f"     {a}-{b[:4]}: days in market live {lp[m].mean()*100:.0f}% / VIX {vp[m].mean()*100:.0f}% / both {(lp*vp)[m].mean()*100:.0f}% | "
              f"Sharpe live {f(lr):.2f}, VIX {f(vr):.2f}, live+VIX (max 1 unit) {f(pd.Series(np.maximum(lp, vp) * r, idx)):.2f}, corr {lr[m].corr(vr[m]):.2f}")
    # placebo: random entry days with the same holding lengths
    rng = np.random.default_rng(1); hl = [x[2] - x[1] for x in base if idx[x[0]] >= pd.Timestamp('2008')]
    O, Cv = d.Open.values, d.Close.values; real = np.mean([x[3] for x in base if idx[x[0]] >= pd.Timestamp('2008')]); vals = []
    start = idx.get_indexer([pd.Timestamp('2008-01-02')], method='bfill')[0]
    for _ in range(300):
        ks = rng.integers(start, n - 12, len(hl)); vals.append(np.mean([Cv[k + h] / O[k] - 1 - cost for k, h in zip(ks, hl)]))
    print(f"  PLACEBO (random days, same holding times): avg {np.mean(vals)*1e4:+.1f}bp, 95th {np.percentile(vals,95)*1e4:+.1f}bp vs real {real*1e4:+.1f}bp")
