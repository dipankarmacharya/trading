"""29 Dec reels, tested on FXCM EURUSD 1-minute bid+ask 2015-2026.
A) algopuzzle: M15 candle opens below last close -> sell, SL 15 / TP 45 pips, one trade at a time.
B) hengyanquant / traderdrysdale: session VWAP-band 'false breakout' fade back to VWAP (bands from price, k grid)."""
import gzip, io, time, urllib.request, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
from numba import njit

def wk(a):
    y, w = a
    url = f"https://candledata.fxcorporate.com/m1/EURUSD/{y}/{w}.csv.gz"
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
print("columns", list(d.columns))
print(f"m1 bars {len(d)}, {d.index[0].date()}..{d.index[-1].date()}, median spread {(d.AskClose-d.BidClose).median()*1e4:.2f} pip", flush=True)
bo, bh, bl, bc = [d[c].values.astype(np.float64) for c in ("BidOpen", "BidHigh", "BidLow", "BidClose")]
ao, ah, al, ac = [d[c].values.astype(np.float64) for c in ("AskOpen", "AskHigh", "AskLow", "AskClose")]
idx = d.index
mins = (idx.hour * 60 + idx.minute).values.astype(np.int64)
dayid = ((idx - pd.Timestamp("2015-01-01", tz="UTC")).days).values.astype(np.int64)
yr = idx.year.values
P = 1e-4

def st(r):
    r = np.asarray(r)
    if len(r) == 0: return "n=0"
    w, l = r[r > 0].sum(), -r[r < 0].sum()
    return f"PF {w/l if l else 99:.2f} avg {r.mean():+.2f}pip win {np.mean(r>0)*100:.0f}% n={len(r)}"

# ---------- A) M15 open-below-close sell ----------
@njit(cache=True)
def m15(bo, bh, bl, bc, ao, ah, al, ac, mins, side, sl, tp, mode, seed):
    n = len(bo); out_i = np.empty(n, np.int64); out_r = np.empty(n); k = 0
    pos = 0; e = 0.0; ei = 0; lastc = -1.0
    np.random.seed(seed)
    for i in range(1, n):
        if mins[i] % 15 == 0:
            # bar boundary: previous M15 close = previous m1 close
            if pos != 0:
                pass
            elif mode == 0:   # the rule: this candle opens below last close (bid)
                cond = bo[i] < bc[i - 1] if side == -1 else bo[i] > bc[i - 1]
                if cond and mins[i] - mins[i - 1] == 1:
                    pos = side; e = bo[i] if side == -1 else ao[i]; ei = i
            elif mode == 1:   # placebo: random 50% of M15 opens
                if np.random.random() < 0.5 and mins[i] - mins[i - 1] == 1:
                    pos = side; e = bo[i] if side == -1 else ao[i]; ei = i
        if pos == -1:
            if ah[i] >= e + sl:
                out_i[k] = ei; out_r[k] = -sl; k += 1; pos = 0
            elif al[i] <= e - tp:
                out_i[k] = ei; out_r[k] = tp; k += 1; pos = 0
        elif pos == 1:
            if bl[i] <= e - sl:
                out_i[k] = ei; out_r[k] = -sl; k += 1; pos = 0
            elif bh[i] >= e + tp:
                out_i[k] = ei; out_r[k] = tp; k += 1; pos = 0
    return out_i[:k], out_r[:k]

print("\n=== A) algopuzzle: M15 opens below last close -> SELL, SL15 TP45 (pips, after real bid/ask spread) ===")
for side, name in ((-1, "SELL rule"), (1, "BUY mirror")):
    for sl, tp in ((15, 45), (12, 36), (18, 54), (15, 30), (15, 60)):
        ii, rr = m15(bo, bh, bl, bc, ao, ah, al, ac, mins, side, sl * P, tp * P, 0, 1)
        r = rr / P; y = yr[ii]; t = idx[ii]
        last = t >= pd.Timestamp("2025-12-24", tz="UTC")
        yrs = pd.Series(r).groupby(y).sum().round(0).astype(int).to_dict()
        print(f"{name} SL{sl}/TP{tp}: 2015-20 {st(r[y<=2020])} | 2021-26 {st(r[y>=2021])} | their year {st(r[last])} | by year {yrs}", flush=True)
for side, name in ((-1, "random SELL"), (1, "random BUY")):
    pfs = []
    for s in range(5):
        ii, rr = m15(bo, bh, bl, bc, ao, ah, al, ac, mins, side, 15 * P, 45 * P, 1, s)
        r = rr / P; t = idx[ii]; last = t >= pd.Timestamp("2025-12-24", tz="UTC")
        pfs.append(f"all {st(r)} / their year {st(r[last])}")
    print(f"{name} SL15/TP45 placebo:", *pfs[:2], sep="\n   ")
# how often does an M15 candle 'open below the last close' at all?
b = (mins % 15 == 0)
cnt = np.mean(bo[1:][b[1:]] < bc[:-1][b[1:]]); eq = np.mean(bo[1:][b[1:]] == bc[:-1][b[1:]])
print(f"share of M15 opens below last close: {cnt*100:.0f}% (equal: {eq*100:.0f}%)")
# EURUSD drift in their test year
m = idx >= pd.Timestamp("2025-12-24", tz="UTC")
print(f"EURUSD in their full-year window: {bc[m][0]:.5f} -> {bc[m][-1]:.5f} ({(bc[m][-1]/bc[m][0]-1)*100:+.1f}%)")

# ---------- B) VWAP-band false-breakout fade ----------
@njit(cache=True)
def vwapfade(bo, bh, bl, bc, ao, ah, al, ac, mins, dayid, k, a0, s0, l0, flat, slS, slL, which):
    n = len(bo); out_i = np.empty(n, np.int64); out_r = np.empty(n); out_s = np.empty(n, np.int64); c = 0
    curday = -1; sx = 0.0; sxx = 0.0; m = 0; traded = False; pos = 0; e = 0.0; tgt = 0.0; ei = 0; stp = 0.0
    above = False; below = False
    for i in range(n):
        if dayid[i] != curday:
            if pos != 0:   # should not happen (flat rule) but close at prev bar
                pos = 0
            curday = dayid[i]; sx = 0.0; sxx = 0.0; m = 0; traded = False; above = False; below = False
        mid = (bc[i] + ac[i]) / 2
        if mins[i] >= a0:
            tp_ = (bh[i] + bl[i] + bc[i]) / 3 + (ac[i] - bc[i]) / 2
            sx += tp_; sxx += tp_ * tp_; m += 1
        # manage open trade
        if pos == -1:
            if ah[i] >= stp: out_r[c] = e - stp; out_i[c] = ei; out_s[c] = -1; c += 1; pos = 0
            elif al[i] <= tgt: out_r[c] = e - tgt; out_i[c] = ei; out_s[c] = -1; c += 1; pos = 0
            elif mins[i] >= flat: out_r[c] = e - ac[i]; out_i[c] = ei; out_s[c] = -1; c += 1; pos = 0
        elif pos == 1:
            if bl[i] <= stp: out_r[c] = stp - e; out_i[c] = ei; out_s[c] = 1; c += 1; pos = 0
            elif bh[i] >= tgt: out_r[c] = tgt - e; out_i[c] = ei; out_s[c] = 1; c += 1; pos = 0
            elif mins[i] >= flat: out_r[c] = bc[i] - e; out_i[c] = ei; out_s[c] = 1; c += 1; pos = 0
        if m < 30 or traded or pos != 0 or mins[i] >= flat - 30 or i + 1 >= n or dayid[i + 1] != curday:
            continue
        vw = sx / m; sd = np.sqrt(max(sxx / m - vw * vw, 0.0)); up = vw + k * sd; dn = vw - k * sd
        if bh[i] > up: above = True
        if bl[i] < dn: below = True
        # short: had poked above upper band, now closes back inside
        if which != 1 and mins[i] >= s0 and above and mid < up and mid > vw:
            pos = -1; e = bo[i + 1]; tgt = vw; stp = e + slS; ei = i + 1; traded = True; continue
        if which != -1 and mins[i] >= l0 and below and mid > dn and mid < vw:
            pos = 1; e = ao[i + 1]; tgt = vw; stp = e - slL; ei = i + 1; traded = True
    return out_i[:c], out_r[:c], out_s[:c]

print("\n=== B) VWAP-band false-breakout fade, target VWAP, flat 21:00 UTC (16:00 CT), 1 trade/day ===")
print("anchor 08:00 UTC (03:00 CT); shorts from 11:00 UTC, longs from 12:00 UTC; stops 47.5 pip short / 75 pip long (= their 95/150 ticks)")
rows = []
for k in (0.75, 1.0, 1.5, 2.0, 2.5):
    for which, nm in ((0, "both"), (-1, "short"), (1, "long")):
        ii, rr, ss = vwapfade(bo, bh, bl, bc, ao, ah, al, ac, mins, dayid, k, 480, 660, 720, 1260, 47.5 * P, 75 * P, which)
        r = rr / P; y = yr[ii]
        yrs = pd.Series(r).groupby(y).sum()
        print(f"k={k} {nm:5s}: 2015-20 {st(r[y<=2020])} | 2021-26 {st(r[y>=2021])} | losing yrs {(yrs<0).sum()}/{len(yrs)}", flush=True)
# tighter stop variant (drysdale-style: stop just beyond the extreme ~ 1 band width)
for k in (1.5, 2.0):
    for sl in (10, 15, 20):
        ii, rr, ss = vwapfade(bo, bh, bl, bc, ao, ah, al, ac, mins, dayid, k, 480, 660, 720, 1260, sl * P, sl * P, 0)
        r = rr / P; y = yr[ii]
        print(f"k={k} both, stop {sl} pip: 2015-20 {st(r[y<=2020])} | 2021-26 {st(r[y>=2021])}", flush=True)
# same thing on the US session only (13:30-20:00 UTC), drysdale trades ES in the US morning
for k in (1.5, 2.0):
    ii, rr, ss = vwapfade(bo, bh, bl, bc, ao, ah, al, ac, mins, dayid, k, 810, 840, 840, 1200, 15 * P, 15 * P, 0)
    r = rr / P; y = yr[ii]
    print(f"US-session VWAP k={k} stop 15: 2015-20 {st(r[y<=2020])} | 2021-26 {st(r[y>=2021])}", flush=True)
