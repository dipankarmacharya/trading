exec(open("backtest/qs8.py").read().split("# 1) Russell")[0])
exec(open("backtest/dax_more.py").read().split("main, grid, corr")[0])
import warnings; warnings.filterwarnings("ignore")
def mfi_from(etf, idx_sym, n):
    q = dl(etf, "1999-01-01"); ix = get(idx_sym).reindex(q.index).dropna(); q = q.reindex(ix.index)
    tp = (q.High + q.Low + q.Close) / 3; mf = tp * q.Volume
    pos = mf.where(tp > tp.shift(), 0).rolling(n).sum(); neg = mf.where(tp < tp.shift(), 0).rolling(n).sum()
    r = 100 - 100 / (1 + pos / neg.replace(0, np.nan)); r = r.where(neg > 0, 100.0).where((pos > 0) | (neg > 0), 50.0)
    return ix, r.values
def sim(d, sig, ex, cost, trend=True, maxd=10):
    O, L, C = d.Open.values, d.Low.values, d.Close.values; sma = d.Close.rolling(200).mean().values; out = []; i = 200; n = len(d)
    while i < n - 2:
        if not (sig[i] and (not trend or C[i] > sma[i])): i += 1; continue
        e = O[i + 1]; j = i + 1
        while True:
            if L[j] <= e * .95: px = min(O[j], e * .95); j += 1; break
            if ex[j] or j - i >= maxd or j >= n - 2: px = O[j + 1]; j += 1; break
            j += 1
        out.append((d.index[i], px / e - 1 - cost, j - i, 1)); i = j
    return trades_df(out)
rows = []
for etf, sym in (("QQQ", "^NDX"), ("SPY", "^GSPC"), ("DIA", "^DJI")):
    for n_ in (2, 3, 4):
        d, m = mfi_from(etf, sym, n_)
        for lo in (10, 20, 30):
            t = sim(d, m < lo, m > 80, 3e-4)
            book = [rsi2(d, 3e-4), drop(d, 3e-4), tt(d, 3e-4)] + ([keltner(d, 3e-4)] if sym == "^GSPC" else [])
            bdays = set().union(*[set(b.index) for b in book])
            bm = pd.concat([monthly(b) for b in book], axis=1).fillna(0).sum(axis=1)
            r = row(sym, f"MFI{n_}<{lo} exit>80 +trend", t, d)
            r["near book"] = f"{sum(any(abs((a-b).days)<=3 for b in bdays) for a in t.index)}/{len(t)}"
            r["corr"] = round(pd.concat([monthly(t), bm], axis=1).fillna(0).corr().iloc[0, 1], 2) if len(t) > 10 else None
            rows.append(r)
g = pd.DataFrame(rows); print(g.to_string(index=False))
ok = g[(g["PF|08-21"] > 1.2) & (g["PF|22-now"] > 1.2) & (g["PF-top5|08-21"] > 1.05) & (g["PF-top5|22-now"] > 1.05)]
print(f"\npass screen: {len(ok)}/{len(g)}"); print(ok[["mkt", "rule", "near book", "corr"]].to_string(index=False))
