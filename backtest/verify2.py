import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
def dl(t, **k):
    d = yf.download(t, auto_adjust=False, progress=False, **k)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    return d.dropna(subset=["Close"])
def tst(t):
    if len(t) < 8: return f"n={len(t)}"
    pf = t[t > 0].sum() / -t[t < 0].sum(); return f"n={len(t):4d} avg {t.mean()*1e4:+6.1f}bp win {(t>0).mean()*100:3.0f}% PF {pf:4.2f}"

print("=== (4) S&P -> AUDJPY with REAL timing (hourly ~2y): S&P close known at its last bar, then hold AUDJPY 24h ===")
s = dl("^GSPC", period="730d", interval="1h"); s.index = s.index.tz_convert("UTC")
for p in ["AUDJPY=X", "AUDUSD=X", "EURUSD=X"]:
    f = dl(p, period="730d", interval="1h"); f.index = f.index.tz_convert("UTC"); fc = f.Close
    rows = []; days = sorted(set(s.index.date)); prevc = None
    for d in days:
        g = s[s.index.date == d]
        if prevc is not None and len(g) > 3:
            sr = g.Close.iloc[-1] / prevc - 1; t0 = g.index[-1] + pd.Timedelta(hours=1)   # bar end = close time
            for lag in (0, 1):
                a = fc[fc.index >= t0 + pd.Timedelta(hours=lag)]; b = fc[fc.index >= t0 + pd.Timedelta(hours=24 + lag)]
                if len(a) and len(b): rows.append((d, lag, sr, b.iloc[0] / a.iloc[0] - 1))
        prevc = g.Close.iloc[-1] if len(g) else prevc
    z = pd.DataFrame(rows, columns=["d", "lag", "s", "f"])
    for lag in (0, 1):
        q = z[z.lag == lag]; x = np.sign(q.s) * q.f - 3e-4
        print(f"  {p} start {lag}h after US close: corr {q.s.corr(q.f):+.3f} | after SPX>+1% {q.f[q.s>.01].mean()*1e4:+.1f}bp, <-1% {q.f[q.s<-.01].mean()*1e4:+.1f}bp | follow-sign {tst(x)}")
d = dl("AUDJPY=X", period="10d", interval="1h"); print("  Yahoo AUDJPY daily bar boundaries check (hourly UTC head):", d.index[:3].tolist())

print("\n=== (5) CRYPTO VOLATILITY BREAKOUT: deeper checks ===")
for t, cost in (("BTC-USD", 1e-3), ("ETH-USD", 1.5e-3)):
    d = dl(t, start="2014-01-01"); d.index = pd.DatetimeIndex(d.index).tz_localize(None)
    rg = (d.High - d.Low).shift()
    for k in (0.5, 0.7):
        ent = d.Open + k * rg; hit = d.High >= ent; tr = (d.Close / ent - 1 - cost)[hit]
        post = tr[tr.index >= "2022"]
        print(f"\n  {t} k={k}: yearly avg bp/trade (n):", " ".join(f"{y}:{v.mean()*1e4:+.0f}({len(v)})" for y, v in tr.groupby(tr.index.year)))
        po = post.sort_values(); print(f"    2022-now {tst(post)} | without top 5: PF {po.iloc[:-5][po.iloc[:-5]>0].sum()/-po[po<0].sum():.2f} | at 0.2% cost: {tst(post - .001)}")
        print(f"    2024-now {tst(tr[tr.index>='2024'])}")
        # placebo: same number of days, buy at OPEN on random days, sell at close
        oc = (d.Close / d.Open - 1 - cost)[d.index >= "2022"]; rng = np.random.default_rng(0)
        pl = [oc.sample(len(post), random_state=int(rng.integers(1e9))).mean() for _ in range(500)]
        print(f"    placebo random-day open->close avg {np.mean(pl)*1e4:+.1f}bp; strategy beats {np.mean(np.array(pl) < post.mean())*100:.0f}% of 500 placebos")
        # "up day" placebo: does just buying any day that ends up green-ish explain it? compare to buying at open+k*range on SHORT side mirror
        se = d.Open - k * rg; sh_ = (se / d.Close - 1 - cost)[(d.Low <= se) & (d.index >= "2022")]
        print(f"    mirror SHORT breakout (sell at open - k x range) 2022-now: {tst(sh_)}")
    # hourly fill check (~2y): enter when an hourly bar's high crosses the level, fill at max(level, bar open), exit at 00:00 UTC
    h = dl(t, period="730d", interval="1h"); h.index = h.index.tz_convert("UTC")
    dd = d.copy(); dd.index = dd.index.tz_localize("UTC")
    for k in (0.5, 0.7):
        res_h, res_d = [], []
        for day, g in h.groupby(h.index.floor("D")):
            if day not in dd.index or len(g) < 20: continue
            i = dd.index.get_loc(day)
            if i == 0: continue
            lvl = g.Open.iloc[0] + k * (dd.High.iloc[i-1] - dd.Low.iloc[i-1])
            x = g[g.High >= lvl]
            if len(x):
                fill = max(lvl, x.Open.iloc[0]); res_h.append(g.Close.iloc[-1] / fill - 1 - cost)
            if dd.High.iloc[i] >= dd.Open.iloc[i] + k * (dd.High.iloc[i-1] - dd.Low.iloc[i-1]):
                res_d.append(dd.Close.iloc[i] / (dd.Open.iloc[i] + k * (dd.High.iloc[i-1] - dd.Low.iloc[i-1])) - 1 - cost)
        print(f"  {t} k={k} last ~2y  hourly-realistic: {tst(pd.Series(res_h))} | daily approx same period: {tst(pd.Series(res_d))}")
