"""Daily range-breakout scan, the USDJPY family, across many markets.
Rule: range = high/low of hours [S, S+L) UTC. After the range, buy stop at the high, sell stop at
the low; first fill cancels the other; stop = other side of the range; exit at hour E UTC.
Same-bar fill + stop = loss. Results in R (1R = range size), net of round-trip cost.
Robustness: first half (in-sample) vs second half (out-of-sample); a config must be good in both,
and its neighbours (S +/- 1 hour) must be positive too. Benchmark: USDJPY S=1 L=3 E=16 (the bot,
broker 03-06 in winter).
Data: Yahoo 1h (forex + gold, ~2 years), Binance 1h (crypto, 2019 -> now)."""
import json, time, urllib.request, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")

FX = {  # ticker: round-trip cost in price units
    "USDJPY=X": 0.018, "EURJPY=X": 0.025, "GBPJPY=X": 0.035, "AUDJPY=X": 0.025, "CADJPY=X": 0.03,
    "EURUSD=X": 0.00012, "GBPUSD=X": 0.00018, "AUDUSD=X": 0.00015, "NZDUSD=X": 0.0002,
    "USDCAD=X": 0.0002, "USDCHF=X": 0.0002, "EURGBP=X": 0.00015, "GC=F": 0.40,
}
CRYPTO = {"BTCUSDT": 0.0005, "ETHUSDT": 0.0008, "SOLUSDT": 0.0012, "XRPUSDT": 0.0012}  # cost as fraction of price

def yahoo(tk):
    import yfinance as yf
    d = yf.download(tk, period="730d", interval="1h", progress=False, auto_adjust=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d.rename(columns=str.lower)[["open", "high", "low", "close"]].dropna()
    d.columns = list("ohlc")
    d.index = d.index.tz_convert("UTC") if d.index.tz is not None else d.index.tz_localize("UTC")
    return d

def binance(sym, start="2019-01-01"):
    t0 = int(pd.Timestamp(start, tz="UTC").timestamp() * 1000); rows = []
    while True:
        url = f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1h&startTime={t0}&limit=1000"
        for k in range(5):
            try: chunk = json.loads(urllib.request.urlopen(url, timeout=30).read()); break
            except Exception: time.sleep(2 + k)
        else: break
        if not chunk: break
        rows += chunk; t0 = chunk[-1][0] + 3600_000
        if len(chunk) < 1000: break
    d = pd.DataFrame([r[:5] for r in rows], columns=["t", "o", "h", "l", "c"]).astype(float)
    d.index = pd.to_datetime(d.t, unit="ms", utc=True)
    return d[["o", "h", "l", "c"]]

def prep(d):
    d = d.copy(); d["day"] = d.index.normalize(); d["hr"] = d.index.hour
    d = d[d.index.dayofweek < 5] if d.attrs.get("weekdays_only") else d
    return d

def daylist(d):
    return [(day, x.hr.values, x.o.values, x.h.values, x.l.values, x.c.values) for day, x in d.groupby("day")]

def run(days, S, L, E, cost, frac_cost=False):
    """returns DataFrame of trades: day, R"""
    out = []
    for day, hr, O_, H_, L_, C_ in days:
        m = (hr >= S) & (hr < S + L)
        if m.sum() < L: continue
        hi, lo = H_[m].max(), L_[m].min(); R = hi - lo
        if R <= 0: continue
        a = (hr >= S + L) & (hr < E)
        if not a.any(): continue
        H, Lw, C, O = H_[a], L_[a], C_[a], O_[a]
        c = cost * (hi + lo) / 2 if frac_cost else cost
        side = 0; res = None
        for k in range(len(H)):
            if side == 0:
                up, dn = H[k] >= hi, Lw[k] <= lo
                if up and dn: res = -1 - c / R; break
                if up: side, e = 1, max(hi, O[k])
                elif dn: side, e = -1, min(lo, O[k])
                else: continue
                if (side == 1 and Lw[k] <= lo) or (side == -1 and H[k] >= hi):
                    res = (lo - e if side == 1 else e - hi) / R - c / R; break
                continue
            if side == 1 and Lw[k] <= lo: res = (lo - e) / R - c / R; break
            if side == -1 and H[k] >= hi: res = (e - hi) / R - c / R; break
        if res is None:
            if side == 0: continue
            res = (C[-1] - e) * side / R - c / R
        out.append((day, res))
    return pd.DataFrame(out, columns=["day", "R"])

def st(r):
    r = np.asarray(r)
    if len(r) == 0: return dict(n=0, win=0, pf=0, avg=0)
    w, l = r[r > 0].sum(), -r[r < 0].sum()
    return dict(n=len(r), win=round(100 * (r > 0).mean()), pf=round(w / l, 2) if l else 9.99, avg=round(r.mean(), 3))

def maxstreak(r):
    m = c = 0
    for v in r:
        c = c + 1 if v < 0 else 0; m = max(m, c)
    return m

def scan(name, d, cost, frac=False):
    d = prep(d)
    mid = d.day.iloc[0] + (d.day.iloc[-1] - d.day.iloc[0]) / 2
    res = {}; days = daylist(d)
    for S in range(0, 10):
        for L in (2, 3, 4):
            for E in (12, 16, 20):
                if S + L >= E: continue
                t = run(days, S, L, E, cost, frac)
                if len(t) < 100: continue
                a, b = st(t.R[t.day < mid]), st(t.R[t.day >= mid])
                res[(S, L, E)] = (a, b, t)
    good = []
    for (S, L, E), (a, b, t) in res.items():
        if a["pf"] < 1.15 or b["pf"] < 1.15: continue
        nb = [res.get((S + k, L, E)) for k in (-1, 1)]
        nb_ok = all(x is not None and st(x[2].R)["pf"] > 1.0 for x in nb)
        good.append(((S, L, E), a, b, st(t.R), nb_ok, maxstreak(t.R.values), t))
    good.sort(key=lambda g: -min(g[1]["pf"], g[2]["pf"]))
    print(f"\n=== {name}: {d.index[0].date()} .. {d.index[-1].date()}, {len(res)} configs tested, "
          f"{len(good)} pass both halves (PF>=1.15), {sum(g[4] for g in good)} also with stable neighbours", flush=True)
    for (S, L, E), a, b, al, nb, ms, t in good[:6]:
        last = t[t.day >= t.day.max() - pd.Timedelta(days=90)]
        print(f"  range {S:02d}-{S+L:02d} UTC, exit {E}:00 | 1st half PF {a['pf']} win {a['win']}% n={a['n']} | "
              f"2nd half PF {b['pf']} win {b['win']}% n={b['n']} | all avg {al['avg']:+.3f}R | "
              f"neighbours {'OK' if nb else 'weak'} | worst losing streak {ms} | last 90d {st(last.R)}")
    return res

if __name__ == "__main__":
    for tk, cost in FX.items():
        try:
            d = yahoo(tk); d.attrs["weekdays_only"] = True
            res = scan(tk, d, cost)
            if tk == "USDJPY=X" and (1, 3, 16) in res:
                a, b, t = res[(1, 3, 16)]
                print(f"  BENCHMARK (bot rule) 01-04 UTC exit 16: 1st half {a} | 2nd half {b} | all {st(t.R)}")
        except Exception as e:
            print(tk, "failed:", repr(e)[:150], flush=True)
    for sym, cost in CRYPTO.items():
        try:
            d = binance(sym)
            for label, dd in (("all days", d), ("weekdays", d[d.index.dayofweek < 5])):
                scan(f"{sym} ({label})", dd, cost, frac=True)
        except Exception as e:
            print(sym, "failed:", repr(e)[:150], flush=True)
