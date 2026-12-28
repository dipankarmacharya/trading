"""Strategies built from the friend's ideas (double top/bottom, broken level, liquidity sweep), tested on
BTC & ETH (Binance 1h and 4h, 2017-2026) and EURUSD/USDJPY/GBPUSD (FXCM 1h, 2015-2026). Results in R after costs.
 A  NECKLINE RETEST : double top -> close breaks neckline -> price comes back UP to the neckline and closes back below -> short.
                      stop above the retest high, target = measured move (pattern height) or 2R
 B  BREAK & GO      : double top -> short on the close that breaks the neckline. stop above the 2nd top, target = measured move
 C  SWEEP & REJECT  : no pattern: a candle trades above the latest swing high but CLOSES back below it -> short.
                      stop above that candle's high, target 2R or the latest swing low
 (all mirrored for longs; optional trend filter EMA50 vs EMA200)"""
import json, time, urllib.request, glob, os, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
def binance(sym):
    t0 = int(pd.Timestamp("2017-08-17", tz="UTC").timestamp() * 1000); rows = []
    while True:
        url = f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1h&startTime={t0}&limit=1000"
        for k in range(5):
            try: ch = json.loads(urllib.request.urlopen(url, timeout=30).read()); break
            except Exception: time.sleep(2 + k)
        else: break
        if not ch: break
        rows += ch; t0 = ch[-1][0] + 3600_000
        if len(ch) < 1000: break
    d = pd.DataFrame([r[:5] for r in rows], columns=["t", "o", "h", "l", "c"]).astype(float)
    d.index = pd.to_datetime(d.t, unit="ms", utc=True); return d[["o", "h", "l", "c"]]
def to4h(d): return d.resample("4h").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
FLOOR = {"EURUSD": 1.2, "USDJPY": 1.5, "GBPUSD": 1.6}
MARKETS = {}
for s in ("BTCUSDT", "ETHUSDT"):
    d = binance(s); MARKETS[f"{s[:3]} 1h"] = (d, .0012, None); MARKETS[f"{s[:3]} 4h"] = (to4h(d), .0012, None)
for f in sorted(glob.glob("data/*.csv")):
    p = os.path.basename(f)[:-4]
    if p not in FLOOR: continue
    d = pd.read_csv(f, index_col=0); d.index = pd.to_datetime(d.index, utc=True)
    pip = .01 if p.endswith("JPY") else .0001
    MARKETS[f"{p} 1h"] = (d[["o", "h", "l", "c"]], None, max(d.spread.median() + .2 * pip, FLOOR[p] * pip))
for k, (d, _, _) in MARKETS.items(): print(k, d.index[0].date(), "->", d.index[-1].date(), len(d), flush=True)

def signals(d, kind, N, TOL, trend, tgt_mode, W=60):
    O, H, L, C = (d[c].values for c in "ohlc")
    e50 = pd.Series(C).ewm(span=50, adjust=False).mean().values; e200 = pd.Series(C).ewm(span=200, adjust=False).mean().values
    n = len(C); ph, pl = [], []; out = []; setups = []
    for t in range(2 * N + 1, n - 1):
        c = t - N
        if H[c] == H[c - N:c + N + 1].max(): ph.append(c)
        if L[c] == L[c - N:c + N + 1].min(): pl.append(c)
        up_ok = (not trend) or e50[t] > e200[t]; dn_ok = (not trend) or e50[t] < e200[t]
        if kind == "C":
            if ph and dn_ok:
                lvl = H[ph[-1]]
                if t - ph[-1] <= 100 and H[t] > lvl and C[t] < lvl:
                    stop = H[t]; risk = stop - C[t]
                    tg = C[t] - 2 * risk if tgt_mode == "2R" else (L[pl[-1]] if pl and L[pl[-1]] < C[t] else None)
                    if tg is not None: out.append((t, -1, stop, tg))
            if pl and up_ok:
                lvl = L[pl[-1]]
                if t - pl[-1] <= 100 and L[t] < lvl and C[t] > lvl:
                    stop = L[t]; risk = C[t] - stop
                    tg = C[t] + 2 * risk if tgt_mode == "2R" else (H[ph[-1]] if ph and H[ph[-1]] > C[t] else None)
                    if tg is not None: out.append((t, 1, stop, tg))
            continue
        # pattern kinds A/B: detect double tops/bottoms
        if len(ph) >= 2 and ph[-1] == c:
            a, b = ph[-2], ph[-1]
            if abs(H[a] - H[b]) / H[b] <= TOL and b - a >= N:
                setups.append(dict(sd=-1, top=max(H[a], H[b]), neck=L[a:b + 1].min(), t0=t, tb=None))
        if len(pl) >= 2 and pl[-1] == c:
            a, b = pl[-2], pl[-1]
            if abs(L[a] - L[b]) / L[b] <= TOL and b - a >= N:
                setups.append(dict(sd=1, top=min(L[a], L[b]), neck=H[a:b + 1].max(), t0=t, tb=None))
        keep = []
        for s in setups:
            sd, top, neck = s["sd"], s["top"], s["neck"]; height = abs(top - neck)
            if s["tb"] is None:
                if t - s["t0"] > W or (sd < 0 and C[t] > top) or (sd > 0 and C[t] < top): continue
                if (sd < 0 and C[t] < neck and dn_ok) or (sd > 0 and C[t] > neck and up_ok):
                    s["tb"] = t; s["ext"] = H[t] if sd < 0 else L[t]
                    if kind == "B":
                        stop = top; risk = abs(stop - C[t])
                        tg = C[t] + sd * (height if tgt_mode == "MM" else 2 * risk)
                        out.append((t, sd, stop, tg)); continue
                keep.append(s); continue
            if kind == "B": continue
            if t - s["tb"] > W: continue
            # retest of the neckline from the other side, then close back on the break side
            if sd < 0:
                if C[t] > neck + .5 * height: continue
                if H[t] >= neck and C[t] < neck:
                    stop = H[t]; risk = stop - C[t]; tg = C[t] - (height if tgt_mode == "MM" else 2 * risk)
                    out.append((t, -1, stop, tg)); continue
            else:
                if C[t] < neck - .5 * height: continue
                if L[t] <= neck and C[t] > neck:
                    stop = L[t]; risk = C[t] - stop; tg = C[t] + (height if tgt_mode == "MM" else 2 * risk)
                    out.append((t, 1, stop, tg)); continue
            keep.append(s)
        setups = keep[-50:]
    return out

def simulate(d, sigs, frac_cost, abs_cost, max_hold=120, buf=.0005):
    H, L, C = d.h.values, d.l.values, d.c.values; ts = d.index; res = []; busy = -1
    for t, sd, stop, tg in sigs:
        if t <= busy: continue
        e = C[t]; stop = stop * (1 + buf) if sd < 0 else stop * (1 - buf); risk = abs(e - stop)
        if risk <= 0 or risk / e > .1: continue
        cost = frac_cost * e if frac_cost else abs_cost
        if cost / risk > .5: continue                        # stop too tight to beat costs: skip
        r = None
        for j in range(t + 1, min(len(C), t + max_hold)):
            if (sd < 0 and H[j] >= stop) or (sd > 0 and L[j] <= stop): r = -1.0; break
            if (sd < 0 and L[j] <= tg) or (sd > 0 and H[j] >= tg): r = abs(tg - e) / risk; break
        if r is None: j = min(len(C) - 1, t + max_hold - 1); r = sd * (C[j] - e) / risk
        res.append((ts[t], sd, r - cost / risk, risk / e, abs(tg - e) / risk, t)); busy = j
    return pd.DataFrame(res, columns=["t", "sd", "R", "riskpct", "rr", "i"])
def pf(x):
    x = np.asarray(x); l = -x[x < 0].sum(); return x[x > 0].sum() / l if l > 0 else np.nan
rows = []
for mk, (d, fc, ac) in MARKETS.items():
    mid = d.index[0] + (d.index[-1] - d.index[0]) / 2
    for kind, tgts in (("A", ("MM", "2R")), ("B", ("MM", "2R")), ("C", ("2R", "SW"))):
        for N in (3, 5, 8):
            for TOL in ((.003, .006, .01) if kind != "C" else (0,)):
                if ac is not None and kind != "C": TOL = TOL / 3       # forex moves ~3x smaller than crypto
                for trend in (True, False):
                    for tm in tgts:
                        t = simulate(d, signals(d, kind, N, TOL, trend, tm), fc, ac)
                        a, b = t[t.t < mid], t[t.t >= mid]
                        rows.append(dict(mkt=mk, kind=kind, N=N, tol=TOL, trend=trend, tgt=tm, n1=len(a), pf1=pf(a.R), n2=len(b), pf2=pf(b.R), avgR=t.R.mean() if len(t) else np.nan))
    print("done", mk, flush=True)
R = pd.DataFrame(rows); pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200)
R["minpf"] = R[["pf1", "pf2"]].min(axis=1)
ok = R[(R.pf1 > 1.15) & (R.pf2 > 1.15) & (R.n1 >= 80) & (R.n2 >= 80)]
print(f"\n=== {len(R)} settings tested; PASS (PF>1.15 in both halves, 80+ trades each): {len(ok)}")
print(ok.sort_values("minpf", ascending=False).round(3).to_string(index=False) if len(ok) else "none")
print("\nbest 12 by weaker half:"); print(R[(R.n1 >= 40) & (R.n2 >= 40)].sort_values("minpf", ascending=False).head(12).round(3).to_string(index=False))
print("\nmedian PF by strategy & market:"); print(R.groupby(["kind", "mkt"])[["pf1", "pf2"]].median().round(2).unstack(0).to_string())
# placebo + neighbours for anything that passed
for _, r in ok.sort_values("minpf", ascending=False).head(5).iterrows():
    d, fc, ac = MARKETS[r.mkt]; t = simulate(d, signals(d, r.kind, int(r.N), r.tol, r.trend, r.tgt), fc, ac)
    real = pf(t.R); rng = np.random.default_rng(0); pfs = []
    H, L, C = d.h.values, d.l.values, d.c.values
    for k in range(200):
        out = []
        for (_, row), sd in zip(t.iterrows(), rng.choice([-1, 1], len(t))):
            i = int(row.i); e = C[i]; risk = e * row.riskpct; stop = e - sd * risk; tg = e + sd * row.rr * risk; rr = None
            for j in range(i + 1, min(len(C), i + 120)):
                if (sd < 0 and H[j] >= stop) or (sd > 0 and L[j] <= stop): rr = -1; break
                if (sd < 0 and L[j] <= tg) or (sd > 0 and H[j] >= tg): rr = row.rr; break
            if rr is None: j = min(len(C) - 1, i + 119); rr = sd * (C[j] - e) / risk
            out.append(rr - (row.rr - row.R if False else 0) - ((fc * e if fc else ac) / risk))
        pfs.append(pf(out))
    print(f"PLACEBO {r.mkt} {r.kind} N{r.N} tol{r.tol} trend{r.trend} {r.tgt}: real PF {real:.2f}, random-direction median {np.median(pfs):.2f}, real beats {np.mean(np.array(pfs) < real)*100:.0f}%")
