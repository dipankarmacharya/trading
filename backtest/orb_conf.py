"""thebigdaddymax 'ORB with 5 confluences' on S&P 500 + Nasdaq-100, Dukascopy 1-min data.
Long: SPX breaks ORB high, NQ breaks ORB high, NQ above ORB midline, SPX in uptrend, last 3 bars green on both. Short = mirror.
Trade the S&P (US500). Compared with plain SPX ORB break and with random entries."""
import glob, numpy as np, pandas as pd
def load(sym):
    fs = sorted(glob.glob(f"data/{sym}_m1_*.csv"))
    d = pd.concat([pd.read_csv(f, index_col=0, parse_dates=True) for f in fs]).sort_index()
    d = d[~d.index.duplicated()]; d.index = d.index.tz_convert("America/New_York")
    return d
S, N = load("USA500IDXUSD"), load("USATECHIDXUSD")
print("SPX m1", len(S), S.index[0], S.index[-1], "| NQ m1", len(N), N.index[0], N.index[-1], flush=True)
COST = 0.6   # S&P points round trip (spread+slippage, Elev8-ish)
def bars(d, tf):
    d = d[(d.index.time >= pd.Timestamp("09:30").time()) & (d.index.time < pd.Timestamp("16:00").time())]
    return d.resample(f"{tf}min", label="left", closed="left").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
def st(r):
    r = np.asarray(r)
    if len(r) < 5: return f"n={len(r)}"
    w, l = r[r > 0].sum(), -r[r < 0].sum()
    return f"PF {w/l:.2f} avg {r.mean():+.2f}pt win {np.mean(r>0)*100:.0f}% n={len(r)}"
rng = np.random.default_rng(7)
def run(orb_min, tf, conf, exitm, last_entry="12:00", rand=False):
    s, n = bars(S, tf), bars(N, tf)
    j = s.join(n, lsuffix="_s", rsuffix="_n", how="inner")
    out = []
    for day, g in j.groupby(j.index.date):
        t = g.index.time
        o = g[t < (pd.Timestamp("09:30") + pd.Timedelta(minutes=orb_min)).time()]
        if len(o) < max(1, orb_min // tf) or len(g) < 30: continue
        sh, sl, nh, nl = o.h_s.max(), o.l_s.min(), o.h_n.max(), o.l_n.min(); nm = (nh + nl) / 2; sm = (sh + sl) / 2
        rest = g.iloc[len(o):]
        if rand:
            k = rng.integers(0, max(1, (rest.index.time < pd.Timestamp(last_entry).time()).sum()))
            side = rng.choice([-1, 1]); ent = k
        else:
            ent = None
            cs, cn = g.c_s.values, g.c_n.values; os_, on = g.o_s.values, g.o_n.values
            ema = pd.Series(cs).ewm(span=20).mean().values
            for i in range(len(o), len(g) - 1):
                if g.index[i].time() >= pd.Timestamp(last_entry).time(): break
                up = cs[i] > sh; dn = cs[i] < sl
                if not (up or dn): continue
                side = 1 if up else -1
                if conf:
                    if side == 1: ok = cn[i] > nh and cn[i] > nm and cs[i] > ema[i] and i >= 2 and all(cs[i-k] > os_[i-k] and cn[i-k] > on[i-k] for k in range(3))
                    else: ok = cn[i] < nl and cn[i] < nm and cs[i] < ema[i] and i >= 2 and all(cs[i-k] < os_[i-k] and cn[i-k] < on[i-k] for k in range(3))
                    if not ok: continue
                ent = i + 1 - len(o); break
            if ent is None: continue
        r = rest.iloc[ent:]
        if len(r) < 2: continue
        e = r.o_s.iloc[0]
        stop = sm if exitm != "orb" else (sl if side == 1 else sh)
        risk = abs(e - stop)
        if risk <= 0.5 or side * (e - stop) <= 0:
            stop = e - side * max(risk, (sh - sl) / 2); risk = abs(e - stop)
        res = None
        for _, b in r.iterrows():
            if side == 1 and b.l_s <= stop: res = stop - e; break
            if side == -1 and b.h_s >= stop: res = e - stop; break
            if exitm == "2R":
                if side == 1 and b.h_s >= e + 2 * risk: res = 2 * risk; break
                if side == -1 and b.l_s <= e - 2 * risk: res = 2 * risk; break
        if res is None: res = side * (r.c_s.iloc[-1] - e)
        out.append((pd.Timestamp(day), side, res - COST, (res - COST) / risk))
    return pd.DataFrame(out, columns=["day", "side", "pts", "R"])
mid = pd.Timestamp("2023-01-01")
print("\nORB  bar  rule            exit | first half (to 2022)            | second half (2023-26)           | R total, losing years")
for orb in (5, 15, 30):
    for tf in (1, 5):
        if tf > orb: continue
        for conf, nm in ((False, "plain SPX break"), (True, "5 confluences  ")):
            for ex in ("eod", "2R", "orb"):
                t = run(orb, tf, conf, ex)
                if t.empty: print(orb, tf, nm, ex, "no trades"); continue
                y = t.groupby(t.day.dt.year).pts.sum()
                print(f"{orb:3d}m {tf}m  {nm} {ex:3s} | {st(t.pts[t.day<mid])} | {st(t.pts[t.day>=mid])} | {t.R.sum():+.0f}R, losing yrs {(y<0).sum()}/{len(y)}", flush=True)
for orb in (5, 15):
    for ex in ("eod", "2R"):
        rs = [run(orb, 5, False, ex, rand=True) for _ in range(3)]
        print(f"RANDOM side+time {orb}m 5m {ex}: " + " / ".join(st(t.pts) for t in rs), flush=True)
t = run(15, 5, True, "eod"); print("\n15m/5m confluence eod by year (pts):", t.groupby(t.day.dt.year).pts.sum().round(0).to_dict(), "| longs", st(t.pts[t.side==1]), "| shorts", st(t.pts[t.side==-1]))
