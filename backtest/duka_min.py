"""Download Dukascopy 1-minute BID candles for one symbol, years Y0..Y1 (US trading hours kept) -> data/<SYM>_m1_<Y0>.csv"""
import sys, time, os, lzma, struct, urllib.request, pandas as pd
from concurrent.futures import ThreadPoolExecutor
sym, y0, y1 = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
T_END = time.time() + 75 * 60
def day(ts):
    if time.time() > T_END: return "fail"
    url = f"https://datafeed.dukascopy.com/datafeed/{sym}/{ts.year}/{ts.month-1:02d}/{ts.day:02d}/BID_candles_min_1.bi5"
    for k in range(7):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read(); break
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(6 * (k + 1) if "429" in str(e) else 2)
    else: return "fail"
    if not raw: return None
    data = lzma.decompress(raw)
    rows = [struct.unpack(">5if", data[i:i+24]) for i in range(0, len(data), 24)]
    d = pd.DataFrame(rows, columns=["s", "o", "c", "l", "h", "v"])
    d.index = ts.tz_localize("UTC") + pd.to_timedelta(d.s, unit="s")
    d[["o", "c", "l", "h"]] /= 1000
    d = d[(d.index.hour >= 13) & (d.index.hour < 21)]
    return d[["o", "h", "l", "c"]]
days = [t for t in pd.bdate_range(f"{y0}-01-01", min(pd.Timestamp(f"{y1}-12-31"), pd.Timestamp.utcnow().tz_localize(None).normalize() - pd.Timedelta(days=1)))]
with ThreadPoolExecutor(3) as ex:
    res = list(ex.map(day, days))
parts = [r for r in res if isinstance(r, pd.DataFrame) and len(r)]
fails = sum(isinstance(r, str) for r in res)
os.makedirs("data", exist_ok=True)
if parts:
    d = pd.concat(parts).sort_index(); d = d[~d.index.duplicated()]; d.to_csv(f"data/{sym}_m1_{y0}.csv")
    print(sym, y0, y1, "days", len(parts), "failed", fails, d.index[0], d.index[-1])
else: print(sym, y0, y1, "NO DATA, failed", fails)
