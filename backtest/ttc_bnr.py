"""The Trading Channel break-and-retest, coded objectively (his 'conservative entry').
A) Trend-continuation B&R: uptrend (rising swing highs+lows); a close above the last swing high = break;
   retest = price trades back into zone (level +-0.3 ATR) within 15 bars without closing beyond the far side;
   entry trigger = first green candle (bull) / red (bear) inside the zone; stop below the retest swing low (lowest low
   since break) - 0.1 ATR; target 1.5R / 2R.
B) Consolidation B&R: a 20-bar range whose top and bottom were each touched >=2 times (within 0.25 ATR) and height < 4 ATR;
   close above top / below bottom = break; then same retest + candle trigger.
Entry at next open. One trade at a time per market."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250)
M = {"EURUSD=X": 1.5e-4, "GBPUSD=X": 2e-4, "JPY=X": 1.5e-4, "AUDUSD=X": 2e-4, "CAD=X": 2e-4, "NZDUSD=X": 3e-4,
     "EURJPY=X": 2.5e-4, "GBPJPY=X": 3e-4, "GC=F": 3e-4, "^GSPC": 3e-4, "^GDAXI": 4e-4, "BTC-USD": 1e-3}
def get(t, period=None, interval="1d"):
    d = yf.download(t, start=None if period else "2005-01-01", period=period, interval=interval, auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d[["Open", "High", "Low", "Close"]].dropna(); d = d[d.High > d.Low]; d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d

def breaks(d, mode):
    """yield (break_bar, side, level)"""
    O, H, L, C = (d[k].values for k in ("Open", "High", "Low", "Close")); n = len(d)
    tr = np.maximum(H - L, np.maximum(abs(H - np.r_[C[0], C[:-1]]), abs(L - np.r_[C[0], C[:-1]])))
    atr = pd.Series(tr).rolling(14).mean().values
    if mode == "trend":
        ph = [i for i in range(2, n - 2) if H[i] > max(H[i-2], H[i-1], H[i+1], H[i+2])]
        pl = [i for i in range(2, n - 2) if L[i] < min(L[i-2], L[i-1], L[i+1], L[i+2])]
        used = set()
        for i in range(60, n):
            hs = [p for p in ph if p + 2 <= i][-3:]; ls = [p for p in pl if p + 2 <= i][-3:]
            if len(hs) < 2 or len(ls) < 2: continue
            if H[hs[-1]] > H[hs[-2]] and L[ls[-1]] > L[ls[-2]] and C[i] > H[hs[-1]] and C[i - 1] <= H[hs[-1]] and ("u", hs[-1]) not in used:
                used.add(("u", hs[-1])); yield i, 1, H[hs[-1]], atr
            if H[hs[-1]] < H[hs[-2]] and L[ls[-1]] < L[ls[-2]] and C[i] < L[ls[-1]] and C[i - 1] >= L[ls[-1]] and ("d", ls[-1]) not in used:
                used.add(("d", ls[-1])); yield i, -1, L[ls[-1]], atr
    else:
        for i in range(60, n):
            a = atr[i - 1]
            if np.isnan(a): continue
            hi, lo = H[i - 20:i].max(), L[i - 20:i].min()
            if hi - lo > 4 * a: continue
            th = (H[i - 20:i] >= hi - .25 * a).sum(); tl = (L[i - 20:i] <= lo + .25 * a).sum()
            if th < 2 or tl < 2: continue
            if C[i] > hi and C[i - 1] <= hi: yield i, 1, hi, atr
            elif C[i] < lo and C[i - 1] >= lo: yield i, -1, lo, atr

def run(d, cost, mode, rr):
    O, H, L, C = (d[k].values for k in ("Open", "High", "Low", "Close")); n = len(d); out = []; free = 0
    for b, side, lvl, atr in breaks(d, mode):
        if b < free: continue
        a = atr[b]
        if np.isnan(a): continue
        for i in range(b + 1, min(b + 16, n - 1)):
            if (side == 1 and C[i] < lvl - .3 * a) or (side == -1 and C[i] > lvl + .3 * a): break       # failed break
            touched = (L[i] <= lvl + .3 * a) if side == 1 else (H[i] >= lvl - .3 * a)
            if not touched: continue
            if (side == 1 and C[i] > O[i]) or (side == -1 and C[i] < O[i]):
                e = O[i + 1]
                stop = (L[b:i + 1].min() - .1 * a) if side == 1 else (H[b:i + 1].max() + .1 * a)
                risk = abs(e - stop)
                if risk <= 0 or (side == 1 and e <= stop) or (side == -1 and e >= stop): break
                tgt = e + side * rr * risk; j = i + 1; res = None
                while j < n:
                    if side == 1:
                        if L[j] <= stop: res = stop / e - 1; break
                        if H[j] >= tgt: res = tgt / e - 1; break
                    else:
                        if H[j] >= stop: res = -(stop / e - 1); break
                        if L[j] <= tgt: res = -(tgt / e - 1); break
                    j += 1
                if res is not None:
                    out.append((d.index[i], (res - cost) / (risk / e))); free = j + 1
                break
    return pd.Series(dict(out), dtype=float).sort_index()

def st(x):
    if len(x) < 8: return f"n={len(x)}"
    t = x.mean() / x.std() * np.sqrt(len(x)) if x.std() > 0 else 0
    return f"n={len(x):4d} win={(x>0).mean()*100:3.0f}% avgR={x.mean():+.2f} t={t:+.1f}"

for tf in ("daily", "4h"):
    print(f"\n==================== {tf} ====================")
    for mode in ("trend", "consol"):
        for rr in (1.5, 2.0):
            allr = []
            print(f"\n-- {mode} B&R, target {rr}R --")
            for t, c in M.items():
                d = get(t) if tf == "daily" else get(t, "730d", "1h").resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
                r = run(d, c, mode, rr); allr.append(r)
                if tf == "daily":
                    print(f"  {t:9s} 2006-21: {st(r[r.index < '2022'])} | 2022-now: {st(r[r.index >= '2022'])}")
                else:
                    print(f"  {t:9s} all: {st(r)} | 2024 H2: {st(r[(r.index >= '2024-07-01') & (r.index < '2025-01-01')])}")
            a = pd.concat(allr).sort_index()
            if tf == "daily":
                print(f"  ALL       2006-21: {st(a[a.index < '2022'])} | 2022-now: {st(a[a.index >= '2022'])}")
            else:
                hy = a.groupby([a.index.year, (a.index.month > 6)]).agg(["count", "mean"])
                print(f"  ALL       all: {st(a)}")
                print("  by half-year (count, avgR):", "  ".join(f"{y}{'H2' if h else 'H1'}:{int(r['count'])},{r['mean']:+.2f}" for (y, h), r in hy.iterrows()))
