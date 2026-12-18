"""Download one Dukascopy symbol, hourly, 2016 -> now, to data/<SYM>.csv (run once per symbol in parallel jobs)."""
import sys, os, lzma, struct, time, urllib.request
import pandas as pd
from concurrent.futures import ThreadPoolExecutor
SYM, DIV = sys.argv[1], int(sys.argv[2])

def month(ym):
    y, m = ym
    url = f"https://datafeed.dukascopy.com/datafeed/{SYM}/{y}/{m-1:02d}/BID_candles_hour_1.bi5"
    for k in range(10):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            raw = urllib.request.urlopen(req, timeout=40).read(); break
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(min(30, 2 * 2 ** k))
    else:
        return None
    if not raw: return None
    data = lzma.decompress(raw)
    rows = [struct.unpack(">5if", data[i:i+24]) for i in range(0, len(data), 24)]
    d = pd.DataFrame(rows, columns=["s", "o", "c", "l", "h", "v"])
    d.index = pd.Timestamp(year=y, month=m, day=1, tz="UTC") + pd.to_timedelta(d.s, unit="s")
    d[["o", "c", "l", "h"]] /= DIV
    return d[d.v > 0][["o", "h", "l", "c"]]

now = pd.Timestamp.utcnow()
months = [(y, m) for y in range(2016, now.year + 1) for m in range(1, 13)
          if pd.Timestamp(year=y, month=m, day=1, tz="UTC") <= now]
t0 = time.time()
with ThreadPoolExecutor(2) as ex:
    parts = list(ex.map(month, months))
ok = [p for p in parts if p is not None and len(p)]
miss = [f"{y}-{m:02d}" for (y, m), p in zip(months, parts) if p is None or not len(p)]
d = pd.concat(ok).sort_index(); d = d[~d.index.duplicated()]
os.makedirs("data", exist_ok=True); d.to_csv(f"data/{SYM}.csv")
print(f"{SYM}: {len(ok)}/{len(months)} months, missing {miss}, {time.time()-t0:.0f}s")
