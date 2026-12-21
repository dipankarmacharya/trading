"""10 years of HOURLY index data (Dukascopy, slow polite download) -> tests never run on long index data:
A) range-breakout grid (same machine that found the USDJPY rule), strict 2-half + neighbour check
B) time-of-day drift windows (long or short), both halves significant, after costs."""
import lzma, struct, time, os, sys, urllib.request, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
exec(open("backtest/daily_scan.py").read().split('if __name__')[0])
SYMS = {"USATECHIDXUSD": "Nasdaq 100", "USA30IDXUSD": "Dow 30",
        "DEUIDXEUR": "DAX 40", "JPNIDXJPY": "Nikkei 225", "GBRIDXGBP": "FTSE 100"}
T_END = time.time() + 48 * 60
def month(sym, y, m):
    url = f"https://datafeed.dukascopy.com/datafeed/{sym}/{y}/{m-1:02d}/BID_candles_hour_1.bi5"
    for k in range(6):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read(); break
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(10 * (k + 1) if "429" in str(e) else 2)
    else: return "fail"
    if not raw: return None
    data = lzma.decompress(raw)
    rows = [struct.unpack(">5if", data[i:i+24]) for i in range(0, len(data), 24)]
    d = pd.DataFrame(rows, columns=["s", "o", "c", "l", "h", "v"])
    d.index = pd.Timestamp(year=y, month=m, day=1, tz="UTC") + pd.to_timedelta(d.s, unit="s")
    d[["o", "c", "l", "h"]] /= 1000
    return d[d.v > 0][["o", "h", "l", "c"]]
def get(sym):
    import glob
    fs = sorted(glob.glob(f"data/{sym}_*.csv"))
    if fs:
        d = pd.concat([pd.read_csv(f, index_col=0) for f in fs]); d.index = pd.to_datetime(d.index, utc=True)
        d = d.sort_index(); d = d[~d.index.duplicated()]
        print(f"{sym}: {len(d)} bars {d.index[0].date()}..{d.index[-1].date()} median price {d.c.median():.1f}", flush=True); return d
    now = pd.Timestamp.utcnow(); parts = []; fails = 0
    for y in range(2015, now.year + 1):
        for m in range(1, 13):
            if pd.Timestamp(year=y, month=m, day=1) > now.tz_localize(None) or time.time() > T_END: continue
            r = month(sym, y, m)
            if isinstance(r, str): fails += 1
            elif r is not None: parts.append(r)
            time.sleep(0.4)
    d = pd.concat(parts).sort_index(); d = d[~d.index.duplicated()]
    os.makedirs("data", exist_ok=True); d.to_csv(f)
    print(f"{sym}: {len(parts)} months ok, {fails} failed, {d.index[0].date()}..{d.index[-1].date()}, median price {d.c.median():.1f}", flush=True)
    return d
def tod(name, d, cost=.0002):
    d = d[d.index.dayofweek < 5]
    c = d.c; day = d.index.normalize(); hr = d.index.hour
    px = pd.DataFrame({"day": day, "hr": hr, "c": c.values, "o": d.o.values})
    op = px.pivot_table(index="day", columns="hr", values="o", aggfunc="first")
    mid = op.index[len(op) // 2]; res = []
    for h in range(24):
        for L in range(1, 7):
            if h + L > 23 or h not in op or (h + L) not in op: continue
            r = (op[h + L] / op[h] - 1).dropna()
            if len(r) < 500: continue
            for side in (1, -1):
                x = side * r - cost
                a, b = x[x.index < mid], x[x.index >= mid]
                ta = a.mean() / a.std() * np.sqrt(len(a)); tb = b.mean() / b.std() * np.sqrt(len(b))
                res.append((min(ta, tb), h, L, side, a.mean() * 100, b.mean() * 100, ta, tb, len(x)))
    res.sort(reverse=True)
    print(f"--- {name} time-of-day windows (net of {cost*100:.2f}% cost), best by weaker half; {len(res)} tested")
    for m_, h, L, side, ma, mb, ta, tb, n in res[:5]:
        flag = "PASS" if min(ta, tb) > 2.5 else "-"
        print(f"   {'LONG ' if side>0 else 'SHORT'} {h:02d}->{h+L:02d} UTC: 1st half {ma:+.3f}% t={ta:+.2f} | 2nd half {mb:+.3f}% t={tb:+.2f} n={n} {flag}")
for sym, name in SYMS.items():
    try:
        d = get(sym); d.attrs['weekdays_only'] = True
        if len(d) < 20000: print(name, "too little data", len(d)); continue
        scan(f"{name} range breakout", d, .0002, frac=True)
        tod(name, d)
    except Exception as e:
        print(name, "failed", repr(e)[:200], flush=True)
