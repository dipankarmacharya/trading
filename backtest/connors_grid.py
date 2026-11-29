exec(open("backtest/connors6.py").read().split("rows = []")[0])
rows = []
for s in ("^NDX", "^GSPC"):
    d = get(s); cost = MKTS[s][1]; H, L, C = d.High, d.Low, d.Close; tr = C > C.rolling(200).mean(); Cv = C.values
    base = rsi2(d, cost)
    for N in (4, 5, 6, 7, 8, 10):
        lo, hi = C.rolling(N).min(), C.rolling(N).max()
        for exN in (N, 5, 3):
            hx = C.rolling(exN).max().values
            t = generic(d, cost, (tr & (C <= lo)).values, lambda j, h=hx: Cv[j] >= h[j])
            r = row(s, f"doubleN entry {N}d-low exit {exN}d-high", t, d); r["corr RSI2"] = round(pd.concat([monthly(t), monthly(base)], axis=1).fillna(0).corr().iloc[0, 1], 2); rows.append(r)
    r2 = rsi(C, 2); r2v = r2.values
    for thr in (10, 20, 30):
        for days in (2, 3):
            cond = tr & (r2 < thr)
            for k in range(days): cond &= (r2.shift(k) < r2.shift(k + 1))
            for ex in (50, 70):
                t = generic(d, cost, cond.values, lambda j, e=ex: r2v[j] > e)
                r = row(s, f"R3-type RSI2<{thr} falling {days}d exit>{ex}", t, d); r["corr RSI2"] = round(pd.concat([monthly(t), monthly(base)], axis=1).fillna(0).corr().iloc[0, 1], 2); rows.append(r)
g = pd.DataFrame(rows)
ok = (g["PF|08-21"] > 1.25) & (g["PF|22-now"] > 1.25) & (g["PF-top5|08-21"] > 1.05) & (g["PF-top5|22-now"] > 1.05)
for s in ("NAS100", "US500"):
    for fam in ("doubleN", "R3-type"):
        x = g[(g.mkt == s) & g.rule.str.startswith(fam)]; o = ok[x.index]
        print(f"{s} {fam}: {o.sum()}/{len(x)} pass | median PF {x['PF|08-21'].median():.2f} -> {x['PF|22-now'].median():.2f} | median ret/yr {x['ret/yr%|08-21'].median():.1f} -> {x['ret/yr%|22-now'].median():.1f}")
print(g[g.mkt == "NAS100"].to_string(index=False))
