"""Instagram 'BITCOIN Trading Strategy': BTC 15m, close crosses SMA150 -> long (above) / short (below); SL = previous swing
(lowest low / highest high of last N bars); TP = 2R; one position at a time; SL checked first if both hit in a bar.
Variants: all hours vs London-NY overlap entries (12:00-16:00 UTC), swing N, costs. Placebo: random direction & time, same SL/TP rules."""
import time, json, urllib.request, numpy as np, pandas as pd
def klines(sym="BTCUSDT", interval="15m", start="2019-01-01"):
    out, t = [], int(pd.Timestamp(start, tz="UTC").timestamp() * 1000); end = int(time.time() * 1000)
    while t < end:
        url = f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval={interval}&startTime={t}&limit=1000"
        for _ in range(3):
            try: rows = json.loads(urllib.request.urlopen(url, timeout=30).read()); break
            except Exception as e: time.sleep(2); rows = None
        if not rows: break
        out += rows; t = rows[-1][0] + 1
        if len(rows) < 1000: break
    d = pd.DataFrame(out, columns=list("tohlcv") + ["ct", "q", "n", "tb", "tq", "ig"])[list("tohlc")].astype(float)
    d.index = pd.to_datetime(d.t, unit="ms", utc=True); return d.drop(columns="t")
d = klines(); print("bars:", len(d), d.index[0], "->", d.index[-1])
O, H, L, C = (d[k].values for k in "ohlc"); sma = d.c.rolling(150).mean().values; hrs = d.index.hour.values; n = len(d)
def run(N=10, session=False, cost=0.001, rr=2.0, sig=None):
    res = []; i = 200
    while i < n - 2:
        if sig is None:
            up = C[i] > sma[i] and C[i - 1] <= sma[i - 1]; dn = C[i] < sma[i] and C[i - 1] >= sma[i - 1]
            s = 1 if up else -1 if dn else 0
        else: s = sig[i]
        if s == 0 or (session and not (12 <= hrs[i + 1] < 16)): i += 1; continue
        e = O[i + 1]; sl = L[i - N + 1:i + 1].min() if s == 1 else H[i - N + 1:i + 1].max()
        risk = (e - sl) * s
        if risk <= e * 0.0005: i += 1; continue                    # stop too close/invalid
        tp = e + s * rr * risk; j = i + 1; r = None
        while j < n:
            if (s == 1 and L[j] <= sl) or (s == -1 and H[j] >= sl): r = -1.0; break
            if (s == 1 and H[j] >= tp) or (s == -1 and L[j] <= tp): r = rr; break
            j += 1
        if r is None: break
        res.append((d.index[i], r - cost * e / risk, s)); i = j + 1   # R multiple net of cost
    return pd.DataFrame(res, columns=["t", "R", "s"]).set_index("t")
def rep(t, lab):
    if len(t) < 20: print(f"  {lab}: n={len(t)}"); return
    pf = t.R[t.R > 0].sum() / -t.R[t.R < 0].sum(); eq = t.R.cumsum(); dd = (eq - eq.cummax()).min()
    yrs = (t.index[-1] - t.index[0]).days / 365
    print(f"  {lab:44s} n={len(t):5d} ({len(t)/yrs:4.0f}/yr) win {(t.R>0).mean()*100:3.0f}% avg {t.R.mean():+.3f}R PF {pf:.2f} total {t.R.sum():+6.0f}R maxDD {dd:5.0f}R")
    print("      by year (R):", " ".join(f"{y}:{v:+.0f}" for y, v in t.R.groupby(t.index.year).sum().items()))
print("\n=== as posted: SMA150 cross, SL previous swing (10 bars), TP 2R ===")
for session in (False, True):
    for cost in (0.0006, 0.001):
        rep(run(10, session, cost), f"{'London-NY overlap only' if session else 'all hours'}, cost {cost*100:.2f}%")
print("\n=== nearby settings (cost 0.10%) ===")
for N in (5, 20):
    for session in (False, True): rep(run(N, session, .001), f"swing {N} bars, {'overlap' if session else 'all hours'}")
for rr in (1.5, 3.0): rep(run(10, True, .001, rr), f"overlap, TP {rr}R")
print("\n=== placebo: random direction at random times (same stop/target rules), overlap, cost 0.10% ===")
rng = np.random.default_rng(0); avgs = []
base = run(10, True, .001); p = len(base) / n
for k in range(20):
    sg = np.where(rng.random(n) < p * 1.5, rng.choice([-1, 1], n), 0); t = run(10, True, .001, sig=sg); avgs.append(t.R.mean())
print(f"  real avg {base.R.mean():+.3f}R vs random avg {np.mean(avgs):+.3f}R (min {np.min(avgs):+.3f}, max {np.max(avgs):+.3f})")
