"""Gold/BTC dual momentum deeper check vs the LIVE crypto rule (BTC+ETH 50/50, each above its 50d SMA, daily).
Daily returns; weekly decision on a chosen weekday close, applied from the next day. Costs: BTC/ETH 0.1-0.15%, gold 0.03% per switch."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
def dl(t):
    d = yf.download(t, start="2014-09-01", auto_adjust=True, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    c = d.Close.dropna(); c.index = pd.DatetimeIndex(c.index).tz_localize(None); return c
P = pd.DataFrame({"B": dl("BTC-USD"), "E": dl("ETH-USD"), "G": dl("GC=F")}).ffill().dropna(subset=["B", "G"])
R = P.pct_change().fillna(0); COST = {"B": 1e-3, "E": 1.5e-3, "G": 3e-4}
def S(x): return x.mean() / x.std() * np.sqrt(365) if x.std() > 0 else 0
def dd(x): e = (1 + x).cumprod(); return (e / e.cummax() - 1).min() * 100
def rep(x, lab):
    out = []
    for a, b in (("2016", "2018"), ("2018", "2022"), ("2022", "2100")):
        q = x[(x.index >= a) & (x.index < b)]; out.append(f"{a}-{b[2:] if b<'2100' else 'now'}: Sh {S(q):4.2f} {q.mean()*36500:5.0f}%/yr DD {dd(q):4.0f}%")
    print(f"  {lab:46s} | " + " | ".join(out))
def run(W):
    W = W.reindex(P.index).ffill().fillna(0); Wl = W.shift(1).fillna(0)
    cost = sum(W[c].diff().abs().shift(1).fillna(0) * COST[c] for c in W.columns)
    return (Wl * R[W.columns]).sum(axis=1) - cost
def dualmom(assets, lbs=(28, 56, 84), day="WED", volcap=None):
    dec = P[assets].resample(f"W-{day}").last()
    W = pd.DataFrame(0.0, dec.index, assets)
    for lb in lbs:
        m = P[assets].pct_change(lb).reindex(dec.index).fillna(-1)
        best = m.idxmax(axis=1); ok = m.max(axis=1) > 0
        for a in assets: W[a] += ((best == a) & ok) / len(lbs)
    if volcap:
        vol = R[assets].rolling(84).std().reindex(dec.index) * np.sqrt(365)
        W = W * (volcap / vol).clip(upper=1.0)
    return run(W)
live = 0.5 * run(pd.DataFrame({"B": (P.B > P.B.rolling(50).mean()).astype(float)})) + 0.5 * run(pd.DataFrame({"E": (P.E > P.E.rolling(50).mean()).astype(float)}).where(P.E.notna(), 0))
print("=== Gold/BTC dual momentum vs the LIVE crypto rule ===")
rep(live, "LIVE: BTC+ETH 50/50 above 50d SMA")
rep(R.G, "gold buy & hold")
for day in ("WED", "MON", "FRI"):
    rep(dualmom(["B", "G"], day=day), f"dual mom BTC/Gold, composite 4/8/12w, {day}")
for lbs in ((28,), (56,), (84,), (14, 28, 56)):
    rep(dualmom(["B", "G"], lbs=lbs), f"dual mom BTC/Gold, lookbacks {tuple(l//7 for l in lbs)}w")
rep(dualmom(["B", "E", "G"]), "dual mom BTC/ETH/Gold (pick best of 3)")
rep(dualmom(["B", "G"], volcap=0.20), "dual mom BTC/Gold, vol-capped 20%")
rep(dualmom(["B", "G"], volcap=0.40), "dual mom BTC/Gold, vol-capped 40%")
dm = dualmom(["B", "G"])
print(f"\n  corr(dual mom, live crypto) 2018+: {dm[dm.index>='2018'].corr(live[live.index>='2018']):.2f}")
W = dm.groupby(dm.index.year).apply(lambda x: (1 + x).prod() - 1) * 100; L = live.groupby(live.index.year).apply(lambda x: (1 + x).prod() - 1) * 100
print("  yearly % dual mom:", " ".join(f"{y}:{v:+.0f}" for y, v in W.items()))
print("  yearly % live     :", " ".join(f"{y}:{v:+.0f}" for y, v in L.items()))
# where does it make money? time share in BTC / gold / cash, and gold-leg contribution
dec = P[["B", "G"]].resample("W-WED").last(); share = {"B": 0, "G": 0}
for lb in (28, 56, 84):
    m = P[["B", "G"]].pct_change(lb).reindex(dec.index).fillna(-1); best = m.idxmax(axis=1); ok = m.max(axis=1) > 0
    for a in share: share[a] += (((best == a) & ok).astype(float) / 3)
print(f"  time in BTC {share['B'][share['B'].index>='2018'].mean()*100:.0f}% | gold {share['G'][share['G'].index>='2018'].mean()*100:.0f}% | cash {100-(share['B']+share['G'])[share['B'].index>='2018'].mean()*100:.0f}% (2018+)")
