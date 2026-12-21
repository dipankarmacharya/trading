"""Gold 175h channel breakout on Dukascopy XAUUSD 2016+ ; long vs short, per year, placebo."""
import numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
exec(open("backtest/atr_candle_gold.py").read().split("def backtest")[0])
exec(open("backtest/gold_channel.py").read().split("for tk in")[0].split("def get")[0])
src = open("backtest/gold_channel.py").read(); exec(src[src.index("def sim"):src.index("for tk in")])
try:
    d = duka()
except Exception as e:
    print("duka failed", e); d = yahoo()
d = d.rename(columns={"o": "Open", "h": "High", "l": "Low", "c": "Close"})
print("data", d.index[0], "->", d.index[-1], len(d))
t, sig = sim(d)
side = {d.index[i]: s for i, s in sig if i < len(d)}
t["side"] = t.t.map(side); t["yr"] = t.t.dt.year
st(t.r, "175h channel, all"); st(t.r[t.side > 0], "  long only"); st(t.r[t.side < 0], "  short only")
for y, g in t.groupby("yr"): st(g.r, f"  {y}")
for N in (100, 150, 200, 250): st(sim(d, N=N)[0].r, f"  N={N}")
rng = np.random.default_rng(1); pfs = []
for k in range(200):
    ent = sorted((int(i), int(rng.choice([-1, 1]))) for i in rng.choice(np.arange(200, len(d) - 2), len(sig), replace=False))
    rr = sim(d, entries=ent)[0].r.values; pfs.append(rr[rr > 0].sum() / -rr[rr < 0].sum())
rr = t.r.values; real = rr[rr > 0].sum() / -rr[rr < 0].sum()
print(f"random entries (random side): median PF {np.median(pfs):.2f}; real beats {np.mean(np.array(pfs) < real)*100:.0f}%")
pfl = []
for k in range(200):
    ent = sorted((int(i), 1) for i in rng.choice(np.arange(200, len(d) - 2), len(sig), replace=False))
    rr = sim(d, entries=ent)[0].r.values; pfl.append(rr[rr > 0].sum() / -rr[rr < 0].sum())
print(f"random LONG entries: median PF {np.median(pfl):.2f}")
