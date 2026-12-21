"""USDJPY bot rule variants, FXCM hourly 2015-2026. Range 01-04 UTC (03-06 broker). Variants judged in R (risk units)
so a tighter stop is compared fairly (same $ risk -> bigger lot). Must beat baseline in BOTH halves.
Same-bar stop & target -> counted as stop (conservative)."""
import numpy as np, pandas as pd, itertools, warnings
warnings.filterwarnings("ignore")
d = pd.read_csv("data/USDJPY.csv", index_col=0); d.index = pd.to_datetime(d.index, utc=True)
COST = max(d.spread.median() + .002, .015)
d = d[d.index.dayofweek < 5]
days = [(k, g) for k, g in d.groupby(d.index.normalize())]
rng_hist = []
def run(stop_frac=1.0, tgt=None, E=16, be=None, wf=None):
    out = []; hist = []
    for day, g in days:
        hr = g.index.hour
        r = g[(hr >= 1) & (hr < 4)]
        if len(r) < 3: continue
        hi, lo = r.h.max(), r.l.min(); R = hi - lo
        if R <= 0: continue
        hist.append(R); past = hist[-61:-1]
        if wf and len(past) >= 40:
            q_lo, q_hi = np.quantile(past, wf[0]), np.quantile(past, wf[1])
            if not (q_lo <= R <= q_hi): continue
        a = g[(hr >= 4) & (hr < E)]
        if a.empty: continue
        side = 0; res = None
        for t, b in a.iterrows():
            if side == 0:
                up, dn = b.h >= hi, b.l <= lo
                if up and dn: res = -1; break
                if not (up or dn): continue
                side = 1 if up else -1; e = max(hi, b.o) if up else min(lo, b.o)
                risk = R * stop_frac; st = e - side * risk; tp = e + side * tgt * risk if tgt else None
                moved = False
                # entry bar: order of high/low unknown -> judge it only by its close
                if (side == 1 and b.c <= st) or (side == -1 and b.c >= st): res = -1; break
                continue
            if side == 1:
                if b.l <= st: res = (st - e) / risk; break
                if tp and b.h >= tp: res = tgt; break
                if be and not moved and b.h >= e + be * risk: st = e; moved = True
            else:
                if b.h >= st: res = (e - st) / risk; break
                if tp and b.l <= tp: res = tgt; break
                if be and not moved and b.l <= e - be * risk: st = e; moved = True
        if side == 0: continue
        if res is None: res = side * (a.c.iloc[-1] - e) / risk
        out.append((day, res - COST / risk))
    return pd.DataFrame(out, columns=["day", "R"])
def st(r):
    r = np.asarray(r); w, l = r[r > 0].sum(), -r[r < 0].sum()
    return dict(n=len(r), win=round(100 * np.mean(r > 0)), pf=round(w / l, 2), avg=round(r.mean(), 3))
mid = pd.Timestamp("2021-01-01", tz="UTC")
def show(lab, t):
    a, b = st(t.R[t.day < mid]), st(t.R[t.day >= mid])
    print(f"{lab:48s} 2015-20 PF {a['pf']:.2f} avg {a['avg']:+.3f}R n={a['n']} | 2021-26 PF {b['pf']:.2f} avg {b['avg']:+.3f}R win {b['win']}%", flush=True)
    return a, b
base = run(); ba, bb = show("BASELINE (bot rule: stop other side, exit 16 UTC)", base)
rows = []
for sf, tg, E, be in itertools.product((1.0, .75, .5), (None, 1, 1.5, 2, 3), (14, 16, 18, 20), (None, 1)):
    if (sf, tg, E, be) == (1.0, None, 16, None): continue
    t = run(sf, tg, E, be); a, b = st(t.R[t.day < mid]), st(t.R[t.day >= mid])
    rows.append((sf, tg, E, be, a["avg"], b["avg"], a["pf"], b["pf"]))
res = pd.DataFrame(rows, columns=["stop_frac", "target_R", "exit_UTC", "breakeven_at_R", "avgR_1520", "avgR_2126", "pf_1520", "pf_2126"])
better = res[(res.avgR_1520 > ba["avg"]) & (res.avgR_2126 > bb["avg"])].sort_values("avgR_2126", ascending=False)
print(f"\n{len(res)} variants; {len(better)} beat the baseline avg R in BOTH halves:")
print(better.head(15).to_string(index=False))
print("\nstop-size effect alone (exit 16, no target):"); print(res[(res.target_R.isna()) & (res.exit_UTC == 16) & (res.breakeven_at_R.isna())].to_string(index=False))
for wf in ((0, .8), (.2, 1), (.2, .8), (0, .5), (.5, 1)):
    show(f"width filter: keep range in quantiles {wf} of last 60d", run(wf=wf))
