"""New intraday families not yet tested, FXCM hourly 2015-2026 (12 pairs) + Binance BTC/ETH hourly 2019+.
S1 London move (07->12 UTC) big -> fade / follow 13->20 UTC
S2 first break of prior-day high/low (07-17 UTC) -> follow / fade, exit 20 UTC
S3 Monday gap vs Friday close -> fade, exit at Friday close or Mon 12 UTC
S4 big prior day (> k ATR) -> fade / follow next day 07->20 UTC
Stops in ATR fractions (ATR = 20-day mean daily range); results in R. Fit 2015-20, test 2021-26."""
import glob, os, json, time, urllib.request, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
FLOOR = {"EURUSD": 1.2, "USDJPY": 1.5, "GBPUSD": 1.6, "AUDUSD": 1.4, "USDCAD": 1.8, "USDCHF": 1.8, "NZDUSD": 1.8,
         "EURGBP": 1.6, "EURJPY": 2.2, "EURCHF": 2.0, "AUDJPY": 2.2, "GBPJPY": 3.0}
SPLIT = pd.Timestamp("2021-01-01", tz="UTC")

def load_fx():
    out = {}
    for f in sorted(glob.glob("data/*.csv")):
        s = os.path.basename(f)[:-4]; d = pd.read_csv(f, index_col=0); d.index = pd.to_datetime(d.index, utc=True)
        pip = .01 if s.endswith("JPY") else .0001
        cost = max(d.spread.median() + .2 * pip, FLOOR.get(s, 2.5) * pip)
        out[s] = (d[["o", "h", "l", "c"]], cost)
    return out

def binance(sym):
    t0 = int(pd.Timestamp("2019-01-01", tz="UTC").timestamp() * 1000); rows = []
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

def days(d):
    d = d.copy(); d["day"] = d.index.normalize(); d["hr"] = d.index.hour
    g = {k: x for k, x in d.groupby("day")}
    keys = sorted(g)
    rng = pd.Series({k: g[k].h.max() - g[k].l.min() for k in keys})
    atr = rng.rolling(20).mean().shift(1)
    return keys, g, atr

def walk(x, side, entry, stop_dist, exit_hr, start_hr):
    """from bars with hr>=start_hr, stop checked on h/l, exit at close of bar exit_hr-1"""
    b = x[(x.hr >= start_hr) & (x.hr < exit_hr)]
    if b.empty: return None
    st = entry - side * stop_dist
    for _, r in b.iterrows():
        if side > 0 and r.l <= st: return -stop_dist
        if side < 0 and r.h >= st: return -stop_dist
    return side * (b.c.iloc[-1] - entry)

def run_all(d, cost, crypto=False):
    keys, g, atr = days(d); res = {}
    def add(name, day, pnl, risk):
        if pnl is None or not risk or risk <= 0: return
        res.setdefault(name, []).append((day, (pnl - cost) / risk))
    for i in range(21, len(keys)):
        k, x, a = keys[i], g[keys[i]], atr.iloc[i]
        if np.isnan(a) or (not crypto and k.dayofweek >= 5): continue
        j = i - 1
        while j > 0 and not crypto and keys[j].dayofweek >= 5: j -= 1
        prev = g[keys[j]]; a_prev = atr.iloc[j]
        # S1
        if not crypto:
            lo = x[(x.hr >= 7) & (x.hr < 12)]; at13 = x[x.hr == 13]
            if len(lo) >= 4 and len(at13):
                m = lo.c.iloc[-1] - lo.o.iloc[0]; e = at13.o.iloc[0]
                for kk in (.4, .7):
                    if abs(m) > kk * a:
                        for nm, sd in (("fade", -np.sign(m)), ("follow", np.sign(m))):
                            add(f"S1 London>{kk}ATR {nm}", k, walk(x, sd, e, .5 * a, 20, 13), .5 * a)
        # S2
        ph, pl = prev.h.max(), prev.l.min()
        b = x[(x.hr >= (7 if not crypto else 0)) & (x.hr < 17)]
        for _, r in b.iterrows():
            up, dn = r.h > ph, r.l < pl
            if up and dn: break
            if up or dn:
                sgn = 1 if up else -1; e = r.c
                for nm, sd in (("follow", sgn), ("fade", -sgn)):
                    for sm in (.3, .6):
                        add(f"S2 PDH/PDL break {nm} stop{sm}", k, walk(x, sd, e, sm * a, 20 if not crypto else 24, r.hr + 1), sm * a)
                break
        # S3 Monday gap (fx only): first bar of the week vs last close of Friday
        if not crypto and k.dayofweek == 0:
            fri = prev if keys[j].dayofweek == 4 else None
            sunk = k - pd.Timedelta(days=1)
            first = g[sunk] if sunk in g else x
            if fri is not None and len(first):
                fc, op = fri.c.iloc[-1], first.o.iloc[0]; gap = op - fc
                if abs(gap) > .1 * a:
                    sd = -np.sign(gap); b = x[x.hr < 12]; tgt, stp = fc, op + np.sign(gap) * abs(gap); pnl = None
                    for _, r in b.iterrows():
                        if (sd < 0 and r.h >= stp) or (sd > 0 and r.l <= stp): pnl = -abs(gap); break
                        if (sd < 0 and r.l <= tgt) or (sd > 0 and r.h >= tgt): pnl = abs(gap); break
                    if pnl is None and len(b): pnl = sd * (b.c.iloc[-1] - op)
                    add("S3 Monday gap fade", k, pnl, abs(gap))
        # S4
        pm = prev.c.iloc[-1] - prev.o.iloc[0]
        st_hr = 7 if not crypto else 0; e_b = x[x.hr == st_hr]
        if len(e_b):
            for kk in (.8, 1.2):
                if not np.isnan(a_prev) and abs(pm) > kk * a_prev:
                    for nm, sd in (("fade", -np.sign(pm)), ("follow", np.sign(pm))):
                        add(f"S4 bigday>{kk}ATR {nm}", k, walk(x, sd, e_b.o.iloc[0], .5 * a, 20 if not crypto else 24, st_hr), .5 * a)
    return {n: pd.Series([r for _, r in v], index=[t for t, _ in v]) for n, v in res.items()}

def pf(r):
    w, l = r[r > 0].sum(), -r[r < 0].sum(); return w / l if l > 0 else np.nan

def main():
    fx = load_fx(); print("pairs:", list(fx), flush=True)
    rows = []
    for s, (d, cost) in fx.items():
        t0 = time.time(); R = run_all(d, cost)
        for n, r in R.items():
            a, b = r[r.index < SPLIT], r[r.index >= SPLIT]
            rows.append(dict(sym=s, strat=n, n1=len(a), pf1=pf(a), n2=len(b), pf2=pf(b), R2=b.sum()))
        print(s, f"{time.time()-t0:.0f}s", flush=True)
    for sym, cost in (("BTCUSDT", None), ("ETHUSDT", None)):
        d = binance(sym); c = d.c.median() * .0012   # .12% round trip at median price (approx)
        R = run_all(d, 0, crypto=True)
        # proportional cost: subtract cost as fraction of risk -> recompute using price level per trade not kept; approximate with .12% / (stop % of price)
        atrp = (d.h.resample("1D").max() - d.l.resample("1D").min()).rolling(20).mean() / d.c.resample("1D").last()
        for n, r in R.items():
            sm = .5 if "stop0.6" not in n and "stop0.3" not in n else float(n.split("stop")[1])
            rc = r - .0012 / (sm * atrp.shift(1).reindex(r.index).fillna(atrp.median()))
            a, b = rc[rc.index < SPLIT], rc[rc.index >= SPLIT]
            rows.append(dict(sym=sym, strat=n, n1=len(a), pf1=pf(a), n2=len(b), pf2=pf(b), R2=b.sum()))
        print(sym, "done", flush=True)
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print("\n=== passes: PF>1.15 in BOTH 2015-20 and 2021-26, n>=40 each ===")
    ok = t[(t.pf1 > 1.15) & (t.pf2 > 1.15) & (t.n1 >= 40) & (t.n2 >= 40)]
    print(ok.round(2).to_string(index=False) if len(ok) else "none")
    print(f"\n{len(ok)} of {len(t)} combos pass (about {len(t)*0.04:.0f} expected by luck if PF~1)")
    print("\n=== per strategy: median PF across pairs (2021-26) ===")
    print(t[~t.sym.str.endswith("USDT")].groupby("strat").agg(pf1=("pf1", "median"), pf2=("pf2", "median"),
          pairs_ok=("pf2", lambda x: (x > 1.15).sum())).round(2).to_string())
    print("\ncrypto rows:"); print(t[t.sym.str.endswith("USDT")].round(2).to_string(index=False))

main()
