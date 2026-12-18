"""Download FXCM hourly candles (bid + ask) 2015 -> now for many pairs into data/<PAIR>.csv (UTC)."""
import gzip, io, os, time, urllib.request
import pandas as pd
from concurrent.futures import ThreadPoolExecutor
import sys
PAIRS = sys.argv[1:] or ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF", "EURJPY", "GBPJPY",
         "AUDJPY", "NZDJPY", "CADJPY", "CHFJPY", "EURGBP", "EURCHF", "EURAUD", "GBPCHF", "AUDNZD", "AUDCAD", "EURCAD", "GBPAUD"]
now = pd.Timestamp.utcnow()
DEADLINE = time.time() + 25 * 60
ERR = []
def week(args):
    p, y, w = args
    if time.time() > DEADLINE: return None
    url = f"https://candledata.fxcorporate.com/H1/{p}/{y}/{w}.csv.gz"
    for k in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "curl/8.5.0", "Accept": "*/*"})
            raw = urllib.request.urlopen(req, timeout=20).read()
            return pd.read_csv(io.BytesIO(gzip.decompress(raw)))
        except Exception as e:
            if "404" in str(e): return None
            if not ERR: ERR.append(repr(e)[:150]); print(p, y, w, "first error:", ERR[0], flush=True)
            time.sleep(1 + k)
    return None
os.makedirs("data", exist_ok=True)
for p in PAIRS:
    t0 = time.time()
    jobs = [(p, y, w) for y in range(2015, now.year + 1) for w in range(1, 54)]
    with ThreadPoolExecutor(6) as ex:
        parts = [x for x in ex.map(week, jobs) if x is not None and len(x)]
    if not parts: print(p, "no data"); continue
    d = pd.concat(parts)
    d.index = pd.to_datetime(d.DateTime, format="%m/%d/%Y %H:%M:%S.%f", utc=True)
    d = d.sort_index(); d = d[~d.index.duplicated()]
    out = pd.DataFrame({"o": d.BidOpen, "h": d.BidHigh, "l": d.BidLow, "c": d.BidClose,
                        "spread": d.AskClose - d.BidClose})
    out.to_csv(f"data/{p}.csv")
    print(f"{p}: {len(parts)} weeks, {len(out)} bars, {out.index[0].date()} .. {out.index[-1].date()}, "
          f"median spread {out.spread.median():.5g}, {time.time()-t0:.0f}s", flush=True)
