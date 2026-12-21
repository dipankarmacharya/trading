"""Download one Dukascopy symbol, hourly, years Y0..Y1 -> data/<SYM>_<Y0>.csv (polite, 429-aware)."""
import sys, time, os, lzma, struct, urllib.request, pandas as pd
sym, y0, y1 = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
T_END = time.time() + 52 * 60
def month(y, m):
    url = f"https://datafeed.dukascopy.com/datafeed/{sym}/{y}/{m-1:02d}/BID_candles_hour_1.bi5"
    for k in range(6):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read(); break
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(8 * (k + 1) if "429" in str(e) else 2)
    else: return "fail"
    if not raw: return None
    data = lzma.decompress(raw)
    rows = [struct.unpack(">5if", data[i:i+24]) for i in range(0, len(data), 24)]
    d = pd.DataFrame(rows, columns=["s", "o", "c", "l", "h", "v"])
    d.index = pd.Timestamp(year=y, month=m, day=1, tz="UTC") + pd.to_timedelta(d.s, unit="s")
    d[["o", "c", "l", "h"]] /= 1000
    return d[d.v > 0][["o", "h", "l", "c"]]
now = pd.Timestamp.utcnow().tz_localize(None); parts = []; fails = []
for y in range(y0, y1 + 1):
    for m in range(1, 13):
        if pd.Timestamp(year=y, month=m, day=1) > now or time.time() > T_END: continue
        r = month(y, m)
        if isinstance(r, str): fails.append(f"{y}-{m}")
        elif r is not None: parts.append(r)
        time.sleep(0.3)
os.makedirs("data", exist_ok=True)
if parts:
    d = pd.concat(parts).sort_index(); d = d[~d.index.duplicated()]; d.to_csv(f"data/{sym}_{y0}.csv")
    print(sym, y0, y1, "months", len(parts), "failed", fails, d.index[0], d.index[-1])
else: print(sym, y0, y1, "NO DATA", fails)
