exec(open("backtest/dax_more.py").read().split("main, grid, corr = [], [], []")[0])
for s in ("^DJI", "^NDX", "^GDAXI"):
    d = get(s); cost = MKTS[s][1]; t = tt(d, cost)
    for a, b, lab in (("2021-09-26", "2026-09-27", "their window 21-26"), ("2008-01-01", "2021-09-26", "before"), ("2024-01-01", "2100-01-01", "2024-now")):
        x = t[(t.index >= a) & (t.index < b)].ret
        if len(x) < 5: continue
        s5 = x.sort_values(); pf = x[x > 0].sum() / -x[x < 0].sum(); pf5 = s5.iloc[:-5][s5.iloc[:-5] > 0].sum() / -x[x < 0].sum()
        e = (1 + x).cumprod(); h = len(x) // 2
        print(f"  {MKTS[s][0]:6s} {lab:20s} n={len(x):3d} PF {pf:.2f} -top5 {pf5:.2f} sum {x.sum()*100:+.1f}% DD {(e/e.cummax()-1).min()*100:.1f}% halves {x.iloc[:h].sum()*100:+.1f}/{x.iloc[h:].sum()*100:+.1f}%")
