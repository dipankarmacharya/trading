"""Initial Balance (IB) strategy from the 'boring levels trader' video, NAS100 + gold.
IB = first 60 min of New York cash session (09:30-10:30 ET): high H, low L, mid M.
A) Trend continuation: IB 'up' (close > open and close > M) -> after 10:30 buy limit at M,
   target H. IB 'down' mirror (sell at M, target L).
   Stops tested: (i) other IB extreme (≈1:1), (ii) M -/+ 25% of IB range (≈2:1).
B) Failed auction: after 10:30 price trades below L, then a 5-min bar closes back above L
   -> long next bar open, stop = lowest low since the break, target M. Mirror at H.
Entries allowed 10:30-15:00 ET, everything flat at 16:00 ET. Same-bar stop+target = loss.
Costs (round trip, in price): NAS100 2.0 pts, gold 0.40. Results in R net of cost.
Placebo for A: fade the same touch (opposite side, same distances).
Data: Dukascopy 1m (2021 -> yesterday) + Yahoo 5m futures (last 60 days, newest check)."""
import lzma, struct, io, time, urllib.request, warnings
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")

SYMS = {"NAS100": ("USATECHIDXUSD", 1000, 2.0, "NQ=F"), "GOLD": ("XAUUSD", 1000, 0.40, "GC=F")}
START = pd.Timestamp("2023-01-01")

def duka_day(sym, day, div):
    url = (f"https://datafeed.dukascopy.com/datafeed/{sym}/{day.year}/{day.month-1:02d}/"
           f"{day.day:02d}/BID_candles_min_1.bi5")
    for k in range(4):
        try:
            raw = urllib.request.urlopen(url, timeout=12).read()
            break
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(1 + k)
    else:
        return None
    if not raw: return None
    data = lzma.decompress(raw)
    rows = [struct.unpack(">5if", data[i:i+24]) for i in range(0, len(data), 24)]
    d = pd.DataFrame(rows, columns=["s", "o", "c", "l", "h", "v"])
    d.index = pd.Timestamp(day, tz="UTC") + pd.to_timedelta(d.s, unit="s")
    d[["o", "c", "l", "h"]] /= div
    return d[["o", "h", "l", "c"]]

def duka(sym, div):
    days = [d for d in pd.date_range(START, pd.Timestamp.utcnow().normalize().tz_localize(None) - pd.Timedelta(days=1))
            if d.weekday() < 5]
    parts, t0 = [], time.time()
    with ThreadPoolExecutor(10) as ex:
        for k, p in enumerate(ex.map(lambda x: duka_day(sym, x, div), days)):
            parts.append(p)
            if k % 100 == 0: print(f"  {sym} {k}/{len(days)} days, {time.time()-t0:.0f}s", flush=True)
    parts = [p for p in parts if p is not None and len(p)]
    d = pd.concat(parts).sort_index()
    d = d[~d.index.duplicated()]
    return d.tz_convert("America/New_York")

def yahoo5(tk):
    import yfinance as yf
    d = yf.download(tk, period="60d", interval="5m", progress=False, auto_adjust=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d.rename(columns=str.lower)[["open", "high", "low", "close"]].dropna()
    d.columns = list("ohlc")
    d.index = (d.index.tz_convert("UTC") if d.index.tz else d.index.tz_localize("UTC")).tz_convert("America/New_York")
    return d

def to5(d):
    return d.resample("5min", label="left", closed="left").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()

def sim(bars, side, entry, stop, target, cost, start_i):
    """walk bars from start_i; returns R net of cost."""
    risk = (entry - stop) * side
    if risk <= 0: return None
    H, L, C = bars.h.values, bars.l.values, bars.c.values
    for j in range(start_i, len(bars)):
        hit_s = (L[j] <= stop) if side == 1 else (H[j] >= stop)
        hit_t = (H[j] >= target) if side == 1 else (L[j] <= target)
        if hit_s: return -1 - cost / risk
        if hit_t: return (target - entry) * side / risk - cost / risk
    return (C[-1] - entry) * side / risk - cost / risk

def day_trades(x, cost):
    """x = one NY day of 5-min bars."""
    t = x.index.strftime("%H:%M")
    ib = x[(t >= "09:30") & (t < "10:30")]
    if len(ib) < 10: return []
    H, L = ib.h.max(), ib.l.min(); M = (H + L) / 2; R = H - L
    if R <= 0: return []
    o, c = ib.o.iloc[0], ib.c.iloc[-1]
    trend = 1 if (c > o and c > M) else -1 if (c < o and c < M) else 0
    after = x[(t >= "10:30") & (t < "16:00")]
    if len(after) < 5: return []
    ta = after.index.strftime("%H:%M"); out = []
    hv, lv, cv, ov = after.h.values, after.l.values, after.c.values, after.o.values
    # A) continuation, limit at mid
    if trend:
        for j in range(len(after)):
            if ta[j] >= "15:00": break
            touched = lv[j] <= M if trend == 1 else hv[j] >= M
            if touched:
                tgt = H if trend == 1 else L
                for name, stp in (("A cont stop=IB extreme", L if trend == 1 else H),
                                  ("A cont stop=25% range", M - .25 * R if trend == 1 else M + .25 * R)):
                    r = sim(after, trend, M, stp, tgt, cost, j)
                    if r is not None: out.append((name, r))
                # placebo: fade the touch, same distances as the 25% version
                r = sim(after, -trend, M, M + .25 * R * trend, M - .5 * R * trend, cost, j)
                if r is not None: out.append(("A placebo (fade touch)", r))
                break
    # B) failed auction at both edges (first occurrence each)
    for side, edge in ((1, L), (-1, H)):
        broke, ext = False, None
        for j in range(len(after) - 1):
            if ta[j] >= "15:00": break
            if not broke:
                if (lv[j] < edge if side == 1 else hv[j] > edge):
                    broke, ext = True, lv[j] if side == 1 else hv[j]
                    if (cv[j] > edge if side == 1 else cv[j] < edge):
                        pass  # same bar reclaim counts below
                    else:
                        continue
                else:
                    continue
            ext = min(ext, lv[j]) if side == 1 else max(ext, hv[j])
            if (cv[j] > edge if side == 1 else cv[j] < edge):
                e = ov[j + 1]
                r = sim(after, side, e, ext - (0 if side == 1 else 0), M, cost, j + 1)
                if r is not None and ((M - e) * side > 0): out.append(("B failed auction", r))
                break
    return out

def stats(rs):
    rs = np.array(rs)
    if len(rs) == 0: return dict(n=0)
    w = rs[rs > 0].sum(); l = -rs[rs < 0].sum()
    return dict(n=len(rs), win=round((rs > 0).mean() * 100), avgR=round(rs.mean(), 3),
                PF=round(w / l, 2) if l else np.inf, totR=round(rs.sum(), 1))

def run(d5, cost, label):
    rows = []
    for day, x in d5.groupby(d5.index.date):
        for name, r in day_trades(x, cost):
            rows.append((pd.Timestamp(day), name, r))
    t = pd.DataFrame(rows, columns=["day", "setup", "R"])
    print(f"\n=== {label}: {d5.index[0].date()} .. {d5.index[-1].date()} ({t.day.nunique()} trade days) ===")
    for s, g in t.groupby("setup"):
        print(f"  {s:26s} ALL {stats(g.R)}")
        by = g.groupby(g.day.dt.year).R.apply(lambda r: f"{stats(r)['avgR']:+.2f}R n={len(r)} win {stats(r)['win']}%")
        print("       by year:", " | ".join(f"{y}: {v}" for y, v in by.items()))
        rec = g[g.day >= g.day.max() - pd.Timedelta(days=90)]
        print(f"       last 90 days: {stats(rec.R)}")
    return t

if __name__ == "__main__":
    for name, (dsym, div, cost, ytk) in SYMS.items():
        try:
            y = yahoo5(ytk)
            print(f"\n{name} yahoo {ytk} 5m: {len(y)} rows, last {y.index[-1]}", flush=True)
            run(y, cost, f"{name} Yahoo {ytk} 5m (newest 60 days)")
        except Exception as e:
            print(name, "yahoo failed:", repr(e)[:200])
    for name, (dsym, div, cost, ytk) in SYMS.items():
        try:
            d = duka(dsym, div)
            print(f"\n{name} dukascopy 1m: {len(d)} rows, median price {d.c.median():.1f}, last {d.index[-1]}", flush=True)
            run(to5(d), cost, f"{name} Dukascopy 5m")
        except Exception as e:
            print(name, "dukascopy failed:", repr(e)[:200])
