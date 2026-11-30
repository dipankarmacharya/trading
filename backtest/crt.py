"""Instagram forexwaalaa 'Forex Strategy-1' = CRT (Candle Range Theory), SIMPLE 4H version.
Candle A = previous 4H candle. Candle B sweeps A's low (low_B < low_A) and closes back inside A (low_A < close_B < high_A)
-> LONG at next open, stop = B's low (sweep wick), target = A's high. Mirror for shorts (sweep of A's high).
One position at a time per market; stop checked first if both hit in one bar; max hold M bars then exit at close.
R multiples net of cost. Placebo: same entry times + same stop/target distances, random direction.
Data: Yahoo 1h (~730d) resampled to 4H for FX/gold/indices; Binance 4h from 2019 for BTC/ETH."""
import time, json, urllib.request, numpy as np, pandas as pd, yfinance as yf

def klines(sym, interval="4h", start="2019-01-01"):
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

def yh4(tk):
    d = yf.download(tk, period="730d", interval="1h", progress=False, auto_adjust=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d.rename(columns=str.lower)[["open", "high", "low", "close"]].dropna()
    d.index = d.index.tz_convert("UTC") if d.index.tz else d.index.tz_localize("UTC")
    r = d.resample("4h").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    return r.rename(columns={"open": "o", "high": "h", "low": "l", "close": "c"})

def run(d, cost, M=6, minrr=0.0, rand=None):
    O, H, L, C = (d[k].values for k in "ohlc"); n = len(d); res = []; i = 1
    while i < n - 2:
        s = 0
        if L[i] < L[i-1] and L[i-1] < C[i] < H[i-1] and H[i] <= H[i-1]: s = 1
        elif H[i] > H[i-1] and L[i-1] < C[i] < H[i-1] and L[i] >= L[i-1]: s = -1
        if s == 0: i += 1; continue
        e = O[i+1]
        sl, tp = (L[i], H[i-1]) if s == 1 else (H[i], L[i-1])
        risk, rew = (e - sl) * s, (tp - e) * s
        if risk <= e * 1e-4 or rew <= 0 or rew / risk < minrr: i += 1; continue
        if rand is not None:                     # placebo: same distances, random direction
            s = rand[i]; sl, tp = e - s * risk, e + s * rew
        j, r = i + 1, None
        while j < n and j <= i + M:
            if (s == 1 and L[j] <= sl) or (s == -1 and H[j] >= sl): r = -1.0; break
            if (s == 1 and H[j] >= tp) or (s == -1 and L[j] <= tp): r = rew / risk; break
            j += 1
        if r is None:
            j = min(j, n - 1); r = (C[j] - e) * s / risk
        res.append((d.index[i], r - cost * e / risk, s)); i = j + 1
    return pd.DataFrame(res, columns=["t", "R", "s"]).set_index("t")

def pf(x): return x[x > 0].sum() / -x[x < 0].sum() if (x < 0).any() else np.inf
def rep(t, lab):
    if len(t) < 20: print(f"  {lab:34s} n={len(t)}"); return
    yrs = max((t.index[-1] - t.index[0]).days / 365, .1); eq = t.R.cumsum()
    top5 = t.R.drop(t.R.nlargest(5).index)
    print(f"  {lab:34s} n={len(t):5d} ({len(t)/yrs:4.0f}/yr) win {(t.R>0).mean()*100:3.0f}% avg {t.R.mean():+.3f}R "
          f"PF {pf(t.R):.2f} (no top5 {pf(top5):.2f}) total {t.R.sum():+6.0f}R maxDD {(eq-eq.cummax()).min():5.0f}R")

MK = {"EURUSD": ("EURUSD=X", .00012), "GBPUSD": ("GBPUSD=X", .00015), "USDJPY": ("JPY=X", .00012),
      "AUDUSD": ("AUDUSD=X", .0002), "USDCAD": ("CAD=X", .0002), "GBPJPY": ("GBPJPY=X", .0003),
      "XAUUSD": ("GC=F", .0003), "US500": ("ES=F", .0002), "US100": ("NQ=F", .0002),
      "BTCUSD": ("BTCUSDT", .001), "ETHUSD": ("ETHUSDT", .0012)}
data = {}
for k, (tk, c) in MK.items():
    try: data[k] = klines(tk) if tk.endswith("USDT") else yh4(tk); print(k, len(data[k]), data[k].index[0].date(), "->", data[k].index[-1].date())
    except Exception as ex: print(k, "FAILED", ex)

print("\n=== as posted (simple 4H CRT): sweep + close back inside, stop = wick, target = other side of prev candle, max hold 6 bars (24h) ===")
allt = []
for k, d in data.items():
    t = run(d, MK[k][1]); rep(t, k); allt.append(t.assign(m=k))
A = pd.concat(allt).sort_index(); rep(A, "ALL MARKETS POOLED")
fx = A[~A.m.isin(["BTCUSD", "ETHUSD"])]; rep(fx, "FX+gold+indices pooled (~2y)")

print("\n=== no costs (is there any raw edge?) ===")
rep(pd.concat([run(d, 0) for d in data.values()]), "all pooled, zero cost")

print("\n=== nearby settings (pooled, with costs) ===")
for M in (3, 12): rep(pd.concat([run(d, MK[k][1], M=M) for k, d in data.items()]), f"max hold {M} bars")
for mr in (1.0, 2.0): rep(pd.concat([run(d, MK[k][1], minrr=mr) for k, d in data.items()]), f"only if reward/risk >= {mr}")

print("\n=== crypto split before/after 2022 ===")
for k in ("BTCUSD", "ETHUSD"):
    if k in data:
        t = run(data[k], MK[k][1]); rep(t[t.index < "2022"], f"{k} 2019-21"); rep(t[t.index >= "2022"], f"{k} 2022-26")
        print("      by year (R):", " ".join(f"{y}:{v:+.0f}" for y, v in t.R.groupby(t.index.year).sum().items()))

print("\n=== placebo: same entries & stop/target distances, random direction (20 runs, pooled, costs) ===")
rng = np.random.default_rng(0); real = A.R.mean(); av = []
for _ in range(20):
    av.append(pd.concat([run(d, MK[k][1], rand=rng.choice([-1, 1], len(d))) for k, d in data.items()]).R.mean())
print(f"  real avg {real:+.3f}R vs random {np.mean(av):+.3f}R (min {np.min(av):+.3f}, max {np.max(av):+.3f})")
