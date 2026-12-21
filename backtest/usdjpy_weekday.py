"""USDJPY bot rule (range 01-04 UTC = 03-06 broker, close 16 UTC) split by weekday, FXCM 2015-2026."""
import numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
exec(open("backtest/daily_scan.py").read().split('if __name__')[0])
d = pd.read_csv("data/USDJPY.csv", index_col=0); d.index = pd.to_datetime(d.index, utc=True)
cost = max(d.spread.median() + .002, .015)
d = d[d.index.dayofweek < 5][["o", "h", "l", "c"]]
t = run(daylist(prep(d)), 1, 3, 16, cost)
t["dow"] = pd.to_datetime(t.day).dt.dayofweek; t["yr"] = pd.to_datetime(t.day).dt.year
print("all:", st(t.R), "years", t.yr.min(), "-", t.yr.max())
names = "Mon Tue Wed Thu Fri".split()
for k in range(5):
    g = t[t.dow == k].R; s = st(g)
    print(f"{names[k]}: n={s['n']} win={s['win']}% PF={s['pf']} avgR={s['avg']:+.3f} totalR={g.sum():+.1f}")
m, o = t[t.dow == 0].R, t[t.dow != 0].R
diff = m.mean() - o.mean(); se = np.sqrt(m.var() / len(m) + o.var() / len(o))
print(f"Monday minus other days: {diff:+.3f}R per trade, t={diff/se:+.2f}")
print("Monday PF by year:", {y: st(g.R)["pf"] for y, g in t[t.dow == 0].groupby("yr")})
print("Other days PF by year:", {y: st(g.R)["pf"] for y, g in t[t.dow != 0].groupby("yr")})
# bootstrap: how often does a random 'best weekday' look this good by luck
rng = np.random.default_rng(0); best = []
for _ in range(2000):
    sh = rng.permutation(t.R.values); best.append(max(sh[t.dow.values == k].mean() for k in range(5)) - sh.mean())
print(f"best-weekday edge by pure luck: median {np.median(best):+.3f}R, 95th pct {np.percentile(best,95):+.3f}R; Monday actual {m.mean()-t.R.mean():+.3f}R")
