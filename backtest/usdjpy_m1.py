"""Verify USDJPY stop-size / exit-time variants on FXCM 1-MINUTE bid+ask data 2015-2026 (no intra-hour guesswork)."""
import gzip, io, time, urllib.request, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
def wk(a):
    y, w = a
    url = f"https://candledata.fxcorporate.com/m1/USDJPY/{y}/{w}.csv.gz"
    for k in range(4):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl/8.5.0"}), timeout=30).read()
            return pd.read_csv(io.BytesIO(gzip.decompress(raw)))
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(2 + k)
now = pd.Timestamp.utcnow()
with ThreadPoolExecutor(6) as ex:
    parts = [p for p in ex.map(wk, [(y, w) for y in range(2015, now.year + 1) for w in range(1, 54)]) if p is not None and len(p)]
d = pd.concat(parts); d.index = pd.to_datetime(d.DateTime, format="%m/%d/%Y %H:%M:%S.%f", utc=True)
d = d.sort_index(); d = d[~d.index.duplicated()]; d = d[d.index.dayofweek < 5]
spread = (d.AskClose - d.BidClose)
print(f"m1 bars {len(d)}, {d.index[0].date()}..{d.index[-1].date()}, weeks {len(parts)}, median spread {spread.median():.4f}", flush=True)
# mid prices
H = ((d.BidHigh + d.AskHigh) / 2).values; L = ((d.BidLow + d.AskLow) / 2).values; C = ((d.BidClose + d.AskClose) / 2).values
idx = d.index; mins = (idx.hour * 60 + idx.minute).values; day = idx.normalize()
COST = max(spread.median(), .015)   # one full spread per round trip, floor 1.5 pip
groups = pd.Series(np.arange(len(d)), index=day).groupby(level=0)
def run(sf=1.0, E=16, be=None):
    out = []
    for k, ix in groups:
        ix = ix.values; m = mins[ix]
        r = ix[(m >= 60) & (m < 240)]
        if len(r) < 150: continue
        hi, lo = H[r].max(), L[r].min(); R = hi - lo
        if R <= 0: continue
        a = ix[(m >= 240) & (m < E * 60)]
        side = 0; res = None
        for j in a:
            if side == 0:
                up, dn = H[j] >= hi, L[j] <= lo
                if up and dn: res = -1; side = 9; break
                if not (up or dn): continue
                side = 1 if up else -1; e = hi if up else lo; risk = R * sf; st = e - side * risk; moved = False
                continue
            if side == 1 and L[j] <= st: res = (st - e) / risk; break
            if side == -1 and H[j] >= st: res = (e - st) / risk; break
            if be and not moved and side * ((H[j] if side == 1 else L[j]) - e) >= be * risk: st = e; moved = True
        if side == 0: continue
        if side == 9: out.append((k, -1 - COST / R)); continue
        if res is None: res = side * (C[a[-1]] - e) / risk
        out.append((k, res - COST / risk))
    return pd.DataFrame(out, columns=["day", "R"])
def st(r):
    r = np.asarray(r); w, l = r[r > 0].sum(), -r[r < 0].sum(); return f"PF {w/l:.2f} avg {r.mean():+.3f}R win {np.mean(r>0)*100:.0f}% n={len(r)}"
mid = pd.Timestamp("2021-01-01", tz="UTC")
for sf, E, be in ((1.0, 16, None), (.75, 16, None), (.5, 16, None), (1.0, 18, None), (.5, 18, None), (.5, 16, 1), (.5, 18, 1), (1.0, 20, None), (.5, 20, None)):
    t = run(sf, E, be)
    print(f"stop {sf:.2f}x range, exit {E} UTC, BE {be}: 2015-20 {st(t.R[t.day<mid])} | 2021-26 {st(t.R[t.day>=mid])} | total {t.R.sum():+.0f}R", flush=True)
t = run(.5, 16); t["y"] = t.day.dt.year
print("half-stop exit16 by year (sum R):", t.groupby("y").R.sum().round(1).to_dict())
b = run(1.0, 16); b["y"] = b.day.dt.year
print("baseline by year (sum R):        ", b.groupby("y").R.sum().round(1).to_dict())
