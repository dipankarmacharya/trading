"""Instagram trendwisdom 'XAU/USD 15m liquidity grab' (claims 98 trades, 76.5% win, 1:1, DD<2%).
Rules: EMA30 trend filter (buy only if close>EMA30, sell only if close<EMA30). Levels = pivot lows/highs with left=right=1
(LuxAlgo 'Support & Resistance with Breaks', 15->1). Grab candle: low breaks the latest unused support but closes back above it
(mirror for resistance). Entry = buy stop at the grab candle high (sell stop at low), valid N bars, cancelled if the grab
candle's low is taken first. Stop = grab candle low; target 1R. Stop assumed first if both inside one bar. Costs in price fraction.
Data: Binance PAXGUSDT 15m (gold-backed token, weekdays only) from 2020; Yahoo GC=F 15m (60d) and 1h (730d) as cross-checks."""
import time, json, urllib.request, numpy as np, pandas as pd, yfinance as yf

def klines(sym, interval="15m", start="2020-01-01"):
    out, t = [], int(pd.Timestamp(start, tz="UTC").timestamp() * 1000); end = int(time.time() * 1000)
    while t < end:
        url = f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval={interval}&startTime={t}&limit=1000"
        rows = None
        for _ in range(3):
            try: rows = json.loads(urllib.request.urlopen(url, timeout=30).read()); break
            except Exception: time.sleep(2)
        if not rows: break
        out += rows; t = rows[-1][0] + 1
        if len(rows) < 1000: break
    d = pd.DataFrame(out, columns=list("tohlcv") + ["ct", "q", "n", "tb", "tq", "ig"])[list("tohlc")].astype(float)
    d.index = pd.to_datetime(d.t, unit="ms", utc=True); return d.drop(columns="t")

def yh(tk, period, iv):
    d = yf.download(tk, period=period, interval=iv, progress=False, auto_adjust=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d.rename(columns=str.lower)[["open", "high", "low", "close"]].dropna()
    d.index = d.index.tz_convert("UTC") if d.index.tz else d.index.tz_localize("UTC")
    return d.rename(columns={"open": "o", "high": "h", "low": "l", "close": "c"})

def run(d, cost=.0001, ema=30, valid=3, rr=1.0, trend=True, rand=None):
    O, H, L, C = (d[k].values for k in "ohlc"); n = len(d)
    E = d.c.ewm(span=ema, adjust=False).mean().values
    sup = res_ = np.nan; res = []; i = 2
    while i < n - 2:
        k = i - 1                                            # pivot at k confirmed at i (right=1)
        if L[k] < L[k-1] and L[k] < L[i]: sup = L[k]
        if H[k] > H[k-1] and H[k] > H[i]: res_ = H[k]
        s = 0
        if not np.isnan(sup) and L[i] < sup < C[i] and (C[i] > E[i] or not trend): s = 1; sup = np.nan
        elif not np.isnan(res_) and H[i] > res_ > C[i] and (C[i] < E[i] or not trend): s = -1; res_ = np.nan
        if s == 0: i += 1; continue
        trig, sl = (H[i], L[i]) if s == 1 else (L[i], H[i])
        risk = abs(trig - sl)
        if risk <= trig * 2e-5: i += 1; continue
        j, e = i + 1, None                                    # wait for the trigger
        while j < n and j <= i + valid:
            if (s == 1 and L[j] <= sl) or (s == -1 and H[j] >= sl): break   # invalidated first (conservative)
            if (s == 1 and H[j] >= trig) or (s == -1 and L[j] <= trig):
                e = max(trig, O[j]) if s == 1 else min(trig, O[j]); break
            j += 1
        if e is None: i += 1; continue
        if rand is not None: s = rand[i]
        sl2, tp = e - s * risk, e + s * rr * risk
        r = None
        # entry bar: if it also reaches the stop, count a loss (can't know order)
        if (s == 1 and L[j] <= sl2) or (s == -1 and H[j] >= sl2): r = -1.0
        elif (s == 1 and C[j] >= tp) or (s == -1 and C[j] <= tp): r = rr
        m = j + 1
        while r is None and m < n:
            if (s == 1 and L[m] <= sl2) or (s == -1 and H[m] >= sl2): r = -1.0; break
            if (s == 1 and H[m] >= tp) or (s == -1 and L[m] <= tp): r = rr; break
            m += 1
        if r is None: break
        res.append((d.index[j], r - cost * e / risk, s, risk / e)); i = max(m, j) + 1
    return pd.DataFrame(res, columns=["t", "R", "s", "rk"]).set_index("t")

def pf(x): return x[x > 0].sum() / -x[x < 0].sum() if (x < 0).any() else np.inf
def rep(t, lab):
    if len(t) < 15: print(f"  {lab:40s} n={len(t)}"); return
    yrs = max((t.index[-1] - t.index[0]).days / 365, .1); eq = t.R.cumsum()
    print(f"  {lab:40s} n={len(t):5d} ({len(t)/yrs:4.0f}/yr) win {(t.R>0).mean()*100:3.0f}% avg {t.R.mean():+.3f}R PF {pf(t.R):.2f} "
          f"(no top5 {pf(t.R.drop(t.R.nlargest(5).index)):.2f}) total {t.R.sum():+6.0f}R maxDD {(eq-eq.cummax()).min():5.0f}R  med stop {t.rk.median()*100:.3f}%")

pax = klines("PAXGUSDT"); pax = pax[pax.index.dayofweek < 5]
print("PAXG 15m:", len(pax), pax.index[0].date(), "->", pax.index[-1].date())
g15 = yh("GC=F", "60d", "15m"); g1h = yh("GC=F", "730d", "1h")
print("GC=F 15m:", len(g15), g15.index[0].date(), "| GC=F 1h:", len(g1h), g1h.index[0].date())

print("\n=== as posted: 15m, EMA30, pivot 1/1, 1:1 ===")
for c in (0, .0001, .0002):
    rep(run(pax, c), f"PAXG 15m, cost {c*100:.2f}%")
rep(run(g15, .0001), "GC=F futures 15m (last 60 days), cost 0.01%")
rep(run(g1h, .0001), "GC=F futures 1h (2y), cost 0.01%")

t = run(pax, .0001)
print("      PAXG by year (R):", " ".join(f"{y}:{v:+.0f}" for y, v in t.R.groupby(t.index.year).sum().items()))
print("      PAXG win% by year:", " ".join(f"{y}:{v*100:.0f}" for y, v in (t.R > 0).groupby(t.index.year).mean().items()))
rep(t[t.index < "2022"], "PAXG before 2022"); rep(t[t.index >= "2022"], "PAXG 2022+")
rep(t[t.s == 1], "longs only"); rep(t[t.s == -1], "shorts only")
for a, b, lab in ((0, 7, "Asia 00-07 UTC"), (7, 12, "London 07-12"), (12, 17, "NY 12-17"), (17, 24, "late 17-24")):
    rep(t[(t.index.hour >= a) & (t.index.hour < b)], lab)
print("\n=== nearby settings (PAXG, cost 0.01%) ===")
rep(run(pax, .0001, trend=False), "no EMA filter")
for e in (20, 50): rep(run(pax, .0001, ema=e), f"EMA{e}")
for v in (1, 6): rep(run(pax, .0001, valid=v), f"trigger valid {v} bars")
for rr in (1.5, 2.0): rep(run(pax, .0001, rr=rr), f"target {rr}R")
print("\n=== placebo: same entries & distances, random direction (20 runs) ===")
rng = np.random.default_rng(0); av = [run(pax, .0001, rand=rng.choice([-1, 1], len(pax))).R.mean() for _ in range(20)]
print(f"  real avg {t.R.mean():+.3f}R vs random {np.mean(av):+.3f}R (min {np.min(av):+.3f}, max {np.max(av):+.3f})")
