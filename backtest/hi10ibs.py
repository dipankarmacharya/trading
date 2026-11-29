"""QS: high > prior 10-day high AND IBS < 0.15 -> buy; exit close > yesterday's high (next open). 4 indices, grid, overlap."""
exec(open("backtest/qs_hunt.py").read().split("main, ov = []")[0])
import warnings; warnings.filterwarnings("ignore")
rows = []
for s in ("^GSPC", "^NDX", "^DJI", "^GDAXI"):
    d = get(s); cost = MKTS[s][1]; H, L, C = d.High, d.Low, d.Close; Cv, Hv = C.values, H.values
    ibs = ((C - L) / (H - L).replace(0, np.nan)).fillna(.5); tr = C > C.rolling(200).mean()
    if s == "^GDAXI": book = [keltner(d, cost, long_only=True), tt(d, cost)]
    else: book = [rsi2(d, cost), drop(d, cost), tt(d, cost)] + ([keltner(d, cost)] if s == "^GSPC" else [])
    bdays = set().union(*[set(b.index) for b in book]); bm = pd.concat([monthly(b) for b in book], axis=1).fillna(0).sum(axis=1)
    for N in (5, 10, 20):
        for lvl in (.1, .15, .25):
            for trend in (False, True):
                sig = (H > H.shift().rolling(N).max()) & (ibs < lvl) & (tr if trend else True)
                t = generic(d, cost, sig.values, lambda j: Cv[j] > Hv[j - 1])
                r = row(s, f"high>{N}d-high & IBS<{lvl}{' +trend' if trend else ''}", t, d)
                if len(t) > 10:
                    r["near book"] = f"{sum(any(abs((a-b).days)<=3 for b in bdays) for a in t.index)}/{len(t)}"
                    r["corr"] = round(pd.concat([monthly(t), bm], axis=1).fillna(0).corr().iloc[0, 1], 2)
                rows.append(r)
g = pd.DataFrame(rows)
ok = (g["PF|08-21"] > 1.2) & (g["PF|22-now"] > 1.2) & (g["PF-top5|08-21"] > 1.05) & (g["PF-top5|22-now"] > 1.05)
for m in g.mkt.unique():
    x = g[g.mkt == m]; print(f"{m}: {ok[x.index].sum()}/{len(x)} pass | median PF {x['PF|08-21'].median():.2f} -> {x['PF|22-now'].median():.2f}")
print(g[g.rule.str.contains("10d-high & IBS<0.15")].to_string(index=False))
print("\nPASSING:"); print(g[ok].to_string(index=False))
