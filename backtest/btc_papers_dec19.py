"""SSRN 4148816 (5/30 SMA cross + triple barrier TP6% SL2% 3 days) and SSRN 3486715 (BTC day-of-week)
on Binance BTCUSDT daily, 2017-08 .. now."""
import json, time, urllib.request
import numpy as np, pandas as pd

def klines(sym="BTCUSDT"):
    t0 = int(pd.Timestamp("2017-08-01", tz="UTC").timestamp() * 1000); rows = []
    while True:
        url = f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1d&startTime={t0}&limit=1000"
        for k in range(5):
            try: ch = json.loads(urllib.request.urlopen(url, timeout=30).read()); break
            except Exception: time.sleep(2 + k)
        else: break
        if not ch: break
        rows += ch; t0 = ch[-1][0] + 86400_000
        if len(ch) < 1000: break
    d = pd.DataFrame([r[:5] for r in rows], columns=["t", "o", "h", "l", "c"]).astype(float)
    d.index = pd.to_datetime(d.t, unit="ms", utc=True)
    return d[["o", "h", "l", "c"]]

def stats(r, name):
    r = np.asarray(r)
    if len(r) == 0: print(f"{name:52s} no trades"); return
    w, l = r[r > 0].sum(), -r[r < 0].sum()
    pf = w / l if l > 0 else np.inf
    t = r.mean() / r.std(ddof=1) * np.sqrt(len(r)) if len(r) > 2 else np.nan
    print(f"{name:52s} n={len(r):4d} win={np.mean(r>0)*100:5.1f}% avg={r.mean()*100:+.3f}% PF={pf:5.2f} t={t:+.2f} tot={r.sum()*100:+.1f}%")

def barrier(d, entries, tp=.06, sl=.02, h=3, cost=.0012):
    """entries: list of (i, side) ; enter at open of bar i; exit on tp/sl intraday (sl first if both), else close of bar i+h-1"""
    o, hi, lo, c = d.o.values, d.h.values, d.l.values, d.c.values
    out, busy = [], -1
    for i, s in entries:
        if i <= busy or i >= len(d): continue
        e = o[i]; ret = None
        for j in range(i, min(i + h, len(d))):
            up, dn = hi[j] / e - 1, lo[j] / e - 1
            if s > 0:
                if dn <= -sl: ret = -sl; break
                if up >= tp: ret = tp; break
            else:
                if up >= sl: ret = -sl; break
                if dn <= -tp: ret = tp; break
        if ret is None:
            j = min(i + h, len(d)) - 1; ret = s * (c[j] / e - 1)
        out.append((d.index[i], ret - cost)); busy = j
    return pd.DataFrame(out, columns=["day", "r"]).set_index("day").r

def main():
    d = klines(); print("BTC daily", d.index[0].date(), "->", d.index[-1].date(), len(d), "bars")
    f, s = d.c.rolling(5).mean(), d.c.rolling(30).mean()
    x = np.sign(f - s); cross = x.ne(x.shift()) & x.shift().notna() & x.notna()
    sig = [(i + 1, int(x.iloc[i])) for i in np.where(cross.values)[0]]  # act next open
    print("\n=== SSRN 4148816: SMA5/30 cross, TP 6% / SL 2% / 3 days ===")
    for cost in (.0012, .0025):
        r = barrier(d, sig, cost=cost)
        stats(r, f"both sides cost {cost*100:.2f}%")
    r = barrier(d, sig, cost=.0012)
    side = pd.Series({d.index[i]: sd for i, sd in sig if i < len(d)})
    stats(r[side.reindex(r.index) > 0], "long only")
    stats(r[side.reindex(r.index) < 0], "short only")
    stats(r[r.index < "2022-01-01"], "2017-2021")
    stats(r[r.index >= "2022-01-01"], "2022-2026")
    for y, g in r.groupby(r.index.year): stats(g, f"  {y}")
    # placebo: random entry days, random side, same barriers
    rng = np.random.default_rng(1); pf = []
    for k in range(300):
        ent = sorted((int(i), int(rng.choice([-1, 1]))) for i in rng.choice(np.arange(31, len(d) - 3), len(sig), replace=False))
        rr = barrier(d, ent).values; pf.append(rr[rr > 0].sum() / -rr[rr < 0].sum())
    real = r.values; rp = real[real > 0].sum() / -real[real < 0].sum()
    print(f"placebo random entries: median PF {np.median(pf):.2f}, real beats {np.mean(np.array(pf) < rp)*100:.0f}% of placebos")
    # classic always-in crossover baseline
    pos = x.shift(1)  # position held during bar
    dr = d.c.pct_change() * pos - cross.shift(1).fillna(False).astype(float) * .0012
    print(f"always-in 5/30 cross: total {dr.sum()*100:+.0f}%, 2022+ {dr[dr.index>='2022-01-01'].sum()*100:+.0f}%  | buy&hold 2022+ {(d.c.iloc[-1]/d.c[d.index>='2022-01-01'].iloc[0]-1)*100:+.0f}%")

    print("\n=== SSRN 3486715 / Monday effect: BTC daily return by weekday (UTC close-to-close) ===")
    ret = d.c.pct_change().dropna()
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for lab, rr in (("2017-2021", ret[ret.index < "2022-01-01"]), ("2022-2026", ret[ret.index >= "2022-01-01"])):
        print(lab)
        for k in range(7):
            g = rr[rr.index.dayofweek == k]
            print(f"  {names[k]} avg {g.mean()*100:+.3f}% t={g.mean()/g.std()*np.sqrt(len(g)):+.2f} n={len(g)}")
    for k in range(7):
        g = ret[ret.index.dayofweek == k] - .0012
        stats(g[g.index < "2022-01-01"].values, f"long only on {names[k]} (cost .12%) 2017-21")
        stats(g[g.index >= "2022-01-01"].values, f"long only on {names[k]} (cost .12%) 2022-26")
    wk = ret[ret.index.dayofweek >= 5]; print(f"weekend (Sat+Sun) avg {wk.mean()*100:+.3f}%, weekdays {ret[ret.index.dayofweek<5].mean()*100:+.3f}%")

main()
