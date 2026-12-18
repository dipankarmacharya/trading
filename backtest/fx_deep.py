"""10-year re-check + search for small-risk daily strategies.
Data: Dukascopy hourly bid candles 2016 -> now (sequential, retried) for forex + gold; Binance for BTC.
Part 1  verify the 18 Dec candidates on 10 years of spot data (USDJPY bot rule, gold Asian range, GBPUSD).
Part 2  range-breakout rescan on 10 years: fit 2016-2020, test 2021-2026.
Part 3  time-of-day effect: hold a pair from hour A to hour B every weekday (direction fixed by
        2016-2020), tested on 2021-2026 net of spread.
Part 4  BTC weekday range with double costs.
All hours UTC."""
import lzma, struct, time, urllib.request, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
exec(open("backtest/daily_scan.py").read().split('if __name__')[0])   # run(), daylist(), st(), prep(), binance()

PAIRS = {}   # filled from data/: pair -> (pip multiplier, round-trip cost, None)
import glob, os
for f in sorted(glob.glob("data/*.csv")):
    sym = os.path.basename(f)[:-4]
    sp = pd.read_csv(f, usecols=["spread"]).spread.median()
    pipm = 100 if sym.endswith("JPY") else 10000
    floor = {"EURUSD": 1.2, "USDJPY": 1.5, "GBPUSD": 1.6, "AUDUSD": 1.4, "USDCAD": 1.8, "USDCHF": 1.8,
             "NZDUSD": 1.8, "EURGBP": 1.6, "EURJPY": 2.2, "EURCHF": 2.0, "AUDJPY": 2.2, "GBPJPY": 3.0}.get(sym, 2.5)
    PAIRS[sym] = (1000 if sym.endswith("JPY") else 100000, max(sp + 0.2 / pipm, floor / pipm), None)   # retail-like spread + slippage, round trip
SPLIT = pd.Timestamp("2021-01-01", tz="UTC")

def duka_month(sym, y, m, div):
    url = f"https://datafeed.dukascopy.com/datafeed/{sym}/{y}/{m-1:02d}/BID_candles_hour_1.bi5"
    for k in range(8):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            raw = urllib.request.urlopen(req, timeout=40).read(); break
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(min(60, 3 * 2 ** k))
    else:
        return None
    if not raw: return None
    data = lzma.decompress(raw)
    rows = [struct.unpack(">5if", data[i:i+24]) for i in range(0, len(data), 24)]
    d = pd.DataFrame(rows, columns=["s", "o", "c", "l", "h", "v"])
    d.index = pd.Timestamp(year=y, month=m, day=1, tz="UTC") + pd.to_timedelta(d.s, unit="s")
    d[["o", "c", "l", "h"]] /= div
    return d[d.v > 0][["o", "h", "l", "c"]]

def duka(sym, div):
    d = pd.read_csv(f"data/{sym}.csv", index_col=0)
    d.index = pd.to_datetime(d.index, utc=True)
    d = d[["o", "h", "l", "c"]]
    return d[d.index.dayofweek < 5]

def yearly(t):
    return " | ".join(f"{y}: PF {st(r)['pf']} {r.sum():+.0f}R" for y, r in t.groupby(t.day.dt.year).R)

DATA = {}
for sym, (div, cost, usd) in PAIRS.items():
    try: DATA[sym] = duka(sym, div)
    except Exception as e: print(sym, "download failed", repr(e)[:120], flush=True)

print("costs used (round trip):", {k: round(v[1], 5) for k, v in PAIRS.items()})
import os
ONLY3 = os.environ.get("ONLY3")
print("\n######## PART 1: 10-year check of the 18 Dec candidates (spot data)", flush=True)
for name, sym, S, L, E in () if ONLY3 else (("USDJPY bot rule", "USDJPY", 1, 3, 16), ("Gold Asian range", "XAUUSD", 1, 2, 16),
                           ("Gold 01-04 exit 16", "XAUUSD", 1, 3, 16), ("GBPUSD London range", "GBPUSD", 4, 3, 20)):
    if sym == "XAUUSD":
        g = yahoo("GC=F"); g = g[g.index.dayofweek < 5]; d = prep(g); cst = 0.40
    elif sym in DATA:
        d = prep(DATA[sym]); cst = PAIRS[sym][1]
    else: continue
    t = run(daylist(d), S, L, E, cst)
    a, b = t[t.day < SPLIT], t[t.day >= SPLIT]
    print(f"{name} ({S:02d}-{S+L:02d} UTC, exit {E}): ALL {st(t.R)} | 2016-20 {st(a.R)} | 2021-26 {st(b.R)}")
    print("   ", yearly(t))

print("\n######## PART 2: range-breakout rescan, fit 2016-2020 / test 2021-2026", flush=True)
for sym, d0 in ({} if ONLY3 else DATA).items():
    cost = PAIRS[sym][1]; d = prep(d0); days = daylist(d); rows = []
    for S in range(0, 10):
        for L in (2, 3, 4):
            for E in (12, 16, 20):
                if S + L >= E: continue
                t = run(days, S, L, E, cost)
                if len(t) < 300: continue
                rows.append(((S, L, E), st(t.R[t.day < SPLIT]), st(t.R[t.day >= SPLIT]), t))
    ok = [r for r in rows if r[1]["pf"] >= 1.15 and r[2]["pf"] >= 1.15]
    ok.sort(key=lambda r: -min(r[1]["pf"], r[2]["pf"]))
    print(f"{sym}: {len(rows)} settings, {len(ok)} pass both periods")
    for (S, L, E), a, b, t in ok[:3]:
        rec = t[t.day >= t.day.max() - pd.Timedelta(days=365)]
        print(f"   {S:02d}-{S+L:02d} exit {E}: 2016-20 PF {a['pf']} win {a['win']}% | 2021-26 PF {b['pf']} win {b['win']}% | last year {st(rec.R)}")
        print("      ", yearly(t))

print("\n######## PART 3: time-of-day effect (hold from hour A to hour B, weekdays)", flush=True)
for sym, d in DATA.items():
    cost = PAIRS[sym][1]
    o = d.o.copy(); df = pd.DataFrame({"o": o, "day": o.index.normalize(), "hr": o.index.hour})
    piv = df.pivot_table(index="day", columns="hr", values="o", aggfunc="first")
    res = []
    for A in range(24):
        for n in range(1, 13):
            B = A + n
            if B > 20: continue          # avoid the 21-22 UTC rollover, when spreads widen and the bid dips
            r = (piv[B] - piv[A]).dropna()
            if len(r) < 1000: continue
            ins, oos = r[r.index < SPLIT], r[r.index >= SPLIT]
            sgn = np.sign(ins.mean())
            if sgn == 0: continue
            ins_n = sgn * ins - cost; oos_n = sgn * oos - cost
            t_in = ins_n.mean() / (ins_n.std() / np.sqrt(len(ins_n)))
            res.append((t_in, A, B, sgn, ins_n, oos_n))
    res.sort(key=lambda x: -x[0])
    print(f"{sym}: best 4 windows chosen on 2016-20 (after costs), then tested on 2021-26:")
    for t_in, A, B, sgn, ins_n, oos_n in res[:4]:
        t_out = oos_n.mean() / (oos_n.std() / np.sqrt(len(oos_n)))
        pf = oos_n[oos_n > 0].sum() / -oos_n[oos_n < 0].sum()
        yrs = oos_n.groupby(oos_n.index.year).sum()
        unit = "pips" if PAIRS[sym][0] == 100000 else ("pips" if PAIRS[sym][0] == 1000 and sym != "XAUUSD" else "$")
        mult = 10000 if PAIRS[sym][0] == 100000 else (100 if sym != "XAUUSD" else 1)
        print(f"   {'BUY ' if sgn > 0 else 'SELL'} {A:02d}:00->{B:02d}:00 UTC | 2016-20 t={t_in:.1f} | 2021-26 avg {oos_n.mean()*mult:+.2f} {unit}/day, "
              f"t={t_out:.1f}, win {100*(oos_n>0).mean():.0f}%, PF {pf:.2f}, years + {int((yrs>0).sum())}/{len(yrs)}")

print("\n######## PART 4: BTC weekday range, normal vs double costs", flush=True)
try:
    if ONLY3: raise SystemExit
    b = binance("BTCUSDT"); b = prep(b[b.index.dayofweek < 5]); days = daylist(b)
    for E in (16, 20):
        for c in (0.0005, 0.001, 0.0015):
            t = run(days, 2, 4, E, c, True)
            print(f"BTC 02-06 exit {E}, cost {c*100:.2f}%: {st(t.R)} | {yearly(t)}")
except Exception as e:
    print("btc failed", repr(e)[:120])
