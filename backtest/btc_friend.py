"""Friend's BTC strategy, made mechanical (1-hour Binance BTCUSDT, 2017-08 .. now).
SHORT (mirror for LONG):
 1 trend down: EMA50 < EMA200 (1h)  [chart shows two MAs]
 2 'pushed down twice': two confirmed swing highs within TOL of each other; neckline = lowest low between them
 3 break: a 1h candle CLOSES below the neckline (before any close above the highs)
 4 entry: price comes back up, trades ABOVE the higher swing high (liquidity sweep) and the same or next candle
   closes back below it (rejection) -> short at that close. Setup expires after W hours.
 5 stop: above the sweep high (+0.1%);  target: nearest untapped bullish FVG below (1h, or daily); else 14-day time exit.
Results in R (risk units) after a CFD cost of 0.12% round trip."""
import json, time, urllib.request, sys, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
def klines(interval, start="2017-08-17"):
    t0 = int(pd.Timestamp(start, tz="UTC").timestamp() * 1000); rows = []
    step = {"1h": 3600_000, "1d": 86400_000}[interval]
    while True:
        url = f"https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval={interval}&startTime={t0}&limit=1000"
        for k in range(5):
            try: ch = json.loads(urllib.request.urlopen(url, timeout=30).read()); break
            except Exception: time.sleep(2 + k)
        else: break
        if not ch: break
        rows += ch; t0 = ch[-1][0] + step
        if len(ch) < 1000: break
    d = pd.DataFrame([r[:5] for r in rows], columns=["t", "o", "h", "l", "c"]).astype(float)
    d.index = pd.to_datetime(d.t, unit="ms", utc=True); return d[["o", "h", "l", "c"]]
H1 = klines("1h"); D1 = klines("1d")
print("BTC 1h", H1.index[0], "->", H1.index[-1], len(H1), "bars", flush=True)
O, Hh, L, C = (H1[c].values for c in "ohlc")
e50 = H1.c.ewm(span=50, adjust=False).mean().values; e200 = H1.c.ewm(span=200, adjust=False).mean().values
dO, dH, dL, dC = (D1[c].values for c in "ohlc"); dts = D1.index
ts = H1.index

def fvg_target(i_entry, side, entry, tf):
    """nearest untapped FVG beyond entry in the trade direction, formed before entry. returns price or None"""
    if tf == "1h":
        hi, lo, lim = Hh, L, i_entry
    else:
        lim = int(np.searchsorted(dts, ts[i_entry], side="right")) - 1   # last completed day index (exclusive of today)
        hi, lo = dH, dL
    best = None
    start = max(2, lim - (2000 if tf == "1h" else 400))
    for i in range(lim - 1, start, -1):
        if side < 0 and lo[i] > hi[i - 2]:          # bullish FVG below price: zone [hi[i-2], lo[i]]
            top = lo[i]
            if top >= entry * .997: continue
            after_min = lo[i + 1:lim].min() if lim > i + 1 else np.inf
            if tf == "1h": after_min = min(after_min, L[i + 1:i_entry + 1].min() if i_entry >= i + 1 else np.inf)
            if after_min > top and (best is None or top > best): best = top
        if side > 0 and hi[i] < lo[i - 2]:          # bearish FVG above price: zone [hi[i], lo[i-2]]
            bot = hi[i]
            if bot <= entry * 1.003: continue
            after_max = hi[i + 1:lim].max() if lim > i + 1 else -np.inf
            if tf == "1h": after_max = max(after_max, Hh[i + 1:i_entry + 1].max() if i_entry >= i + 1 else -np.inf)
            if after_max < bot and (best is None or bot < best): best = bot
    return best

def run(N=5, TOL=.006, W=120, trend=True, sides=(-1, 1), tp="1h", cost=.0012, max_hold=336):
    n = len(C); piv_h = []; piv_l = []; trades = []
    setups = []   # dicts
    busy_until = -1
    for t in range(2 * N + 1, n - 1):
        c = t - N    # bar confirmed as pivot now
        if Hh[c] == Hh[c - N:c + N + 1].max(): piv_h.append(c)
        if L[c] == L[c - N:c + N + 1].min(): piv_l.append(c)
        # new double top / double bottom setups
        if len(piv_h) >= 2 and piv_h[-1] == c and -1 in sides:
            a, b = piv_h[-2], piv_h[-1]
            if abs(Hh[a] - Hh[b]) / Hh[b] <= TOL and b - a >= N:
                neck = L[a:b + 1].min(); setups.append(dict(side=-1, lvl=max(Hh[a], Hh[b]), neck=neck, t0=t, broke=False, tb=None))
        if len(piv_l) >= 2 and piv_l[-1] == c and 1 in sides:
            a, b = piv_l[-2], piv_l[-1]
            if abs(L[a] - L[b]) / L[b] <= TOL and b - a >= N:
                neck = Hh[a:b + 1].max(); setups.append(dict(side=1, lvl=min(L[a], L[b]), neck=neck, t0=t, broke=False, tb=None))
        keep = []
        for s in setups:
            sd, lvl = s["side"], s["lvl"]
            if sd < 0 and C[t] > lvl * (1 + TOL) and not s["broke"]: continue        # invalidated before break
            if sd > 0 and C[t] < lvl * (1 - TOL) and not s["broke"]: continue
            if not s["broke"]:
                if t - s["t0"] > W: continue
                if (sd < 0 and C[t] < s["neck"]) or (sd > 0 and C[t] > s["neck"]):
                    if not trend or (sd < 0 and e50[t] < e200[t]) or (sd > 0 and e50[t] > e200[t]):
                        s["broke"] = True; s["tb"] = t
                    else: continue
                keep.append(s); continue
            if t - s["tb"] > W: continue
            swept = (sd < 0 and Hh[t] > lvl) or (sd > 0 and L[t] < lvl)
            if swept:
                s.setdefault("sweep_ext", Hh[t] if sd < 0 else L[t])
                s["sweep_ext"] = max(s["sweep_ext"], Hh[t]) if sd < 0 else min(s["sweep_ext"], L[t])
            if "sweep_ext" in s and ((sd < 0 and C[t] < lvl) or (sd > 0 and C[t] > lvl)) and t > busy_until:
                e = C[t]; stop = s["sweep_ext"] * (1.001 if sd < 0 else .999); risk = abs(stop - e)
                if risk / e < .002 or risk / e > .08: continue
                if tp == "2R": tgt = e + sd * 2 * risk
                else: tgt = fvg_target(t, sd, e, tp)
                if tgt is None: continue
                res = None
                for j in range(t + 1, min(n, t + max_hold)):
                    if (sd < 0 and Hh[j] >= stop) or (sd > 0 and L[j] <= stop): res = -1.0; break
                    if (sd < 0 and L[j] <= tgt) or (sd > 0 and Hh[j] >= tgt): res = abs(tgt - e) / risk; break
                if res is None: j = min(n - 1, t + max_hold - 1); res = sd * (C[j] - e) / risk
                res -= cost * e / risk
                trades.append((ts[t], sd, res, abs(tgt - e) / risk, risk / e)); busy_until = j
                continue
            if (sd < 0 and C[t] > s.get("sweep_ext", lvl) * 1.01) or (sd > 0 and C[t] < s.get("sweep_ext", lvl) * .99): continue
            keep.append(s)
        setups = keep[-50:]
    return pd.DataFrame(trades, columns=["t", "side", "R", "rr", "riskpct"])
def st(r):
    r = np.asarray(r)
    if len(r) < 5: return f"n={len(r)}"
    w, l = r[r > 0].sum(), -r[r < 0].sum()
    return f"n={len(r):4d} win {np.mean(r>0)*100:3.0f}% PF {w/l:4.2f} avg {r.mean():+.3f}R total {r.sum():+6.1f}R"
mid = pd.Timestamp("2022-01-01", tz="UTC")
def show(lab, t):
    print(f"{lab:46s} ALL {st(t.R)} | 2017-21 {st(t.R[t.t < mid])} | 2022-26 {st(t.R[t.t >= mid])}", flush=True)
base = run(); show("MAIN: N5, tol .6%, trend on, both sides, 1h FVG", base)
show("  shorts only (his example)", base[base.side < 0]); show("  longs only", base[base.side > 0])
print("  median target distance:", round(base.rr.median(), 2), "R; median stop size:", round(base.riskpct.median() * 100, 2), "% of price")
print("  by year:", base.groupby(base.t.dt.year).R.sum().round(1).to_dict())
print("  last 12 months:", st(base.R[base.t >= base.t.max() - pd.Timedelta(days=365)]))
show("cost 0.05% instead of 0.12%", run(cost=.0005))
show("target = daily FVG", run(tp="1d")); show("target = fixed 2R", run(tp="2R"))
show("no trend filter", run(trend=False))
for N in (3, 8): show(f"swing size N={N}", run(N=N))
for tol in (.003, .01): show(f"double-top tolerance {tol*100:.1f}%", run(TOL=tol))
# placebo: same entry times, same stop % and target R, random direction
def sim(t_idx, sd, riskpct, rr, cost=.0012, max_hold=336):
    e = C[t_idx]; risk = e * riskpct; stop = e - sd * risk; tgt = e + sd * rr * risk
    for j in range(t_idx + 1, min(len(C), t_idx + max_hold)):
        if (sd < 0 and Hh[j] >= stop) or (sd > 0 and L[j] <= stop): return -1 - cost / riskpct
        if (sd < 0 and L[j] <= tgt) or (sd > 0 and Hh[j] >= tgt): return rr - cost / riskpct
    j = min(len(C) - 1, t_idx + max_hold - 1); return sd * (C[j] - e) / risk - cost / riskpct
pos = {t: i for i, t in enumerate(ts)}
ix = [pos[t] for t in base.t]
real = base.R.values; rp = real[real > 0].sum() / -real[real < 0].sum()
rng = np.random.default_rng(0); pfs = []
for k in range(300):
    sds = rng.choice([-1, 1], len(base))
    r = np.array([sim(i, s_, rk, rr) for i, s_, rk, rr in zip(ix, sds, base.riskpct, base.rr)])
    pfs.append(r[r > 0].sum() / -r[r < 0].sum())
print(f"  real PF {rp:.2f}; random-direction PF median {np.median(pfs):.2f}; real beats {np.mean(np.array(pfs) < rp)*100:.0f}% of random")
