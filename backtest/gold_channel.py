"""danielbuilds.ai #2: gold 175-hour channel breakout. Close above 175h high -> buy (below low -> sell) next bar open.
Stop 0.5%, target 1%, trailing stop 0.5% behind best price once +0.5% reached. Yahoo GC=F 1h (~2 years)."""
import numpy as np, pandas as pd, yfinance as yf, warnings
warnings.filterwarnings("ignore")
def get(tk):
    d = yf.download(tk, period="730d", interval="1h", progress=False, auto_adjust=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    return d[["Open", "High", "Low", "Close"]].dropna()
def sim(d, N=175, sl=.005, tp=.01, trail_from=.005, cost=.0002, entries=None):
    O, H, L, C = (d[c].values for c in ("Open", "High", "Low", "Close"))
    hi = pd.Series(H).rolling(N).max().shift(1).values; lo = pd.Series(L).rolling(N).min().shift(1).values
    up = C > hi; dn = C < lo
    sig = []
    for i in range(N + 1, len(d) - 1):
        if up[i] and not up[i - 1]: sig.append((i + 1, 1))
        elif dn[i] and not dn[i - 1]: sig.append((i + 1, -1))
    if entries is not None: sig = entries
    out = []; busy = -1
    for i, s in sig:
        if i <= busy or i >= len(d): continue
        e = O[i]; stop = e * (1 - s * sl); tgt = e * (1 + s * tp); best = e; r = None
        for j in range(i, len(d)):
            adverse = L[j] if s > 0 else H[j]; fav = H[j] if s > 0 else L[j]
            if (s > 0 and adverse <= stop) or (s < 0 and adverse >= stop): r = s * (stop / e - 1); break
            if (s > 0 and fav >= tgt) or (s < 0 and fav <= tgt): r = tp; break
            best = max(best, fav) if s > 0 else min(best, fav)
            if s * (best / e - 1) >= trail_from:
                ns = best * (1 - s * sl); stop = max(stop, ns) if s > 0 else min(stop, ns)
        if r is None: r = s * (C[-1] / e - 1); j = len(d) - 1
        out.append((d.index[i], r - cost)); busy = j
    return pd.DataFrame(out, columns=["t", "r"]), sig
def st(r, name):
    r = np.asarray(r); w, l = r[r > 0].sum(), -r[r < 0].sum()
    print(f"{name:40s} n={len(r):4d} win={np.mean(r>0)*100:4.0f}% PF={w/l:5.2f} avg={r.mean()*100:+.3f}% total={r.sum()*100:+.1f}%")
for tk in ("GC=F",):
    d = get(tk); print(tk, d.index[0], "->", d.index[-1], len(d), "bars")
    t, sig = sim(d); st(t.r, "175h channel, as in reel")
    st(t.r[t.r.index < len(t)//2] if False else t.r.iloc[:len(t)//2], "  first half"); st(t.r.iloc[len(t)//2:], "  second half")
    for N in (100, 150, 200, 250): st(sim(d, N=N)[0].r, f"  N={N} (robustness)")
    rng = np.random.default_rng(1); pfs = []
    for k in range(300):
        ent = sorted((int(i), int(rng.choice([-1, 1]))) for i in rng.choice(np.arange(200, len(d) - 2), len(sig), replace=False))
        rr = sim(d, entries=ent)[0].r.values; pfs.append(rr[rr > 0].sum() / -rr[rr < 0].sum())
    rr = t.r.values; real = rr[rr > 0].sum() / -rr[rr < 0].sum()
    print(f"random entries, same exits: median PF {np.median(pfs):.2f}; real beats {np.mean(np.array(pfs) < real)*100:.0f}%")
