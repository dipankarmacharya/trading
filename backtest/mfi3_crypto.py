"""tradingstrategyguides 'Day Trading Crypto': 5-min chart, MFI(3) with levels 100/0. Weekdays only.
Skip the first two MFI=100 readings of the (UTC) day; price at the 2nd reading must be >= the 1st (we allow -0.1%).
Buy on the 3rd (or later) MFI=100 reading if the candle is bullish, closes in the top 25% of its range and has small wicks.
Stop = low of the day; exit after 60 minutes (12 bars). Binance 5m BTCUSDT/ETHUSDT, 2021-now."""
import json, time, urllib.request, numpy as np, pandas as pd
def kl(sym, start="2021-01-01"):
    out, t = [], int(pd.Timestamp(start).timestamp() * 1000); end = int(time.time() * 1000)
    while t < end:
        for _ in range(3):
            try: r = json.loads(urllib.request.urlopen(f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=5m&startTime={t}&limit=1000", timeout=30).read()); break
            except Exception: time.sleep(2); r = []
        if not r: break
        out += r; t = r[-1][0] + 1
    d = pd.DataFrame(out).iloc[:, :6].astype(float); d.index = pd.to_datetime(d[0], unit="ms"); return d.iloc[:, 1:6].set_axis(list("ohlcv"), axis=1)
def run(d, cost, later=True, rand=None):
    tp = (d.h + d.l + d.c) / 3; mf = tp * d.v; up = tp > tp.shift(1); dn = tp < tp.shift(1)
    pos = mf.where(up, 0).rolling(3).sum(); neg = mf.where(dn, 0).rolling(3).sum()
    mfi100 = ((neg == 0) & (pos > 0)).values
    O, H, L, C = d.o.values, d.h.values, d.l.values, d.c.values; idx = d.index; n = len(d)
    day = idx.normalize(); out = []; i = 1; cur = None
    while i < n - 13:
        if day[i] != cur: cur, cnt, first, second, dlow = day[i], 0, None, None, L[i]
        dlow = min(dlow, L[i])
        if idx[i].dayofweek >= 5: i += 1; continue
        if rand is not None:
            if rand[i]:
                e, stop = C[i], dlow; j = i + 1; px = None
                while j <= i + 12:
                    if L[j] <= stop: px = min(O[j], stop); break
                    j += 1
                out.append((idx[i], (px if px is not None else C[i + 12]) / e - 1 - cost)); i += 13; continue
            i += 1; continue
        if mfi100[i]:
            cnt += 1
            if cnt == 1: first = C[i]
            elif cnt == 2: second = C[i]
            elif (cnt == 3 or (later and cnt > 3)) and second >= first * 0.999:
                rng = H[i] - L[i]
                if rng > 0 and C[i] > O[i] and (C[i] - L[i]) / rng >= 0.75 and (H[i] - C[i]) / rng <= 0.15:
                    e, stop = C[i], dlow; j = i + 1; px = None
                    while j <= i + 12:
                        if L[j] <= stop: px = min(O[j], stop); break
                        j += 1
                    out.append((idx[i], (px if px is not None else C[i + 12]) / e - 1 - cost)); i += 13; continue
        i += 1
    return pd.Series(dict(out), dtype=float)
pf = lambda s: s[s > 0].sum() / -s[s < 0].sum() if (s < 0).any() else np.inf
for sym in ("BTCUSDT", "ETHUSDT"):
    d = kl(sym); print(f"\n{sym}: {len(d)} bars {d.index[0].date()} -> {d.index[-1].date()}")
    for cost in (0.0, .0005, .0010):
        for later in (False, True):
            s = run(d, cost, later); a, b = s[s.index < "2023"], s[s.index >= "2023"]
            print(f"  cost {cost*100:.2f}% {'3rd+later' if later else '3rd only '}: n={len(s):5d} win {(s>0).mean()*100:3.0f}% avg {s.mean()*100:+.3f}% PF {pf(s):.2f} | 2021-22 {pf(a):.2f} | 2023+ {pf(b):.2f}")
    s = run(d, .0005, True); rng = np.random.default_rng(1); p = len(s) / (len(d) * 5 / 7)
    pl = [run(d, .0005, rand=rng.random(len(d)) < p).mean() for _ in range(3)]
    print(f"  placebo (random weekday 5m bars, same stop/60-min exit, cost 0.05%): real avg {s.mean()*100:+.3f}% vs random {np.mean(pl)*100:+.3f}%")
