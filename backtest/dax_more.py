"""Sharp drop, Turnaround Tuesday, Turn of the Month on GER40 (+EU50, FRA40 check, US500 baseline)."""
exec(open("backtest/multi.py").read().split("data = {}")[0])

def drop(d, cost, K=2.5, n=25, ibs_max=0.3):
    h, l, c = d.High, d.Low, d.Close; rng = h - l
    band = h.rolling(10).max() - K * rng.rolling(n).mean()
    ibs = ((c - l) / rng.replace(0, np.nan)).fillna(.5)
    sig = ((c < band) & (ibs < ibs_max)).values; O = d.Open.values; out = []; i = 30
    while i < len(d) - 2:
        if not sig[i]: i += 1; continue
        j = i + 1
        while j < len(d) - 2 and sig[j]: j += 1          # hold while signals repeat
        out.append((d.index[i], O[j + 1] / O[i + 1] - 1 - cost, j + 1 - i, 1)); i = j + 1
    return trades_df(out)

def tt(d, cost, sma=25, exit_="tue_close", stop=.05, filt=True):
    c = d.Close; s = c.rolling(sma).mean(); out = []; idx = d.index
    for k in range(sma, len(d) - 3):
        if idx[k].dayofweek != 4 or (filt and not c.iloc[k] < s.iloc[k]): continue
        m = k + 1
        if idx[m].dayofweek != 0: continue                # Monday must trade
        e = d.Open.iloc[m]
        if exit_ == "tue_close":
            t = m + 1
            if idx[t].dayofweek != 1: continue
            lo = d.Low.iloc[m:t + 1].min(); px = e * (1 - stop) if lo <= e * (1 - stop) else c.iloc[t]
        elif exit_ == "tue_open":
            t = m + 1; lo = d.Low.iloc[m]; px = e * (1 - stop) if lo <= e * (1 - stop) else d.Open.iloc[t]
        else:  # wed_open
            t = m + 2; lo = d.Low.iloc[m:t].min(); px = e * (1 - stop) if lo <= e * (1 - stop) else d.Open.iloc[t]
        out.append((idx[k], px / e - 1 - cost, t - m + 1, 1))
    return trades_df(out)

def tom(d, cost, enter=5, exit_=3, stop=.05):
    idx = d.index; ym = idx.to_period("M"); s = pd.Series(1, index=idx)
    from_end = s[::-1].groupby(ym[::-1]).cumsum()[::-1].values; from_start = s.groupby(ym).cumsum().values
    O, L = d.Open.values, d.Low.values; out = []; i = 0
    while i < len(d) - 2:
        if from_end[i] != enter: i += 1; continue
        e = O[i + 1]; j = i + 1; px = None
        while j < len(d) - 1:
            if L[j] <= e * (1 - stop): px = min(O[j], e * (1 - stop)); break
            if ym[j] != ym[i] and from_start[j] == exit_: px = O[j + 1]; break   # in the new month
            j += 1
        if px is None: break
        out.append((idx[i], px / e - 1 - cost, j - i, 1)); i = j + 1
    return trades_df(out)

main, grid, corr = [], [], []
dax_kelt = None
for s in ("^GSPC", "^GDAXI", "^STOXX50E", "^FCHI"):
    d = get(s); cost = MKTS[s][1]
    T = {"Sharp drop": drop(d, cost), "TT (Tue close)": tt(d, cost), "TT no filter": tt(d, cost, filt=False),
         "ToM 5/3": tom(d, cost), "Keltner long only": keltner(d, cost, long_only=True)}
    if s == "^GDAXI": dax = d; dax_kelt = T["Keltner long only"]; dax_T = T
    for k, t in T.items(): main.append(row(s, k, t, d))
    if s in ("^GDAXI", "^STOXX50E"):
        for K in (2.0, 2.5, 3.0):
            for n in (20, 25, 30):
                for ib in (.2, .3, .4): grid.append(row(s, f"drop K{K} n{n} ibs{ib}", drop(d, cost, K, n, ib), d))
        for sm in (10, 20, 25, 50):
            for ex in ("tue_close", "tue_open", "wed_open"): grid.append(row(s, f"TT sma{sm} {ex}", tt(d, cost, sm, ex), d))
        for en in (3, 4, 5, 6, 7):
            for ex in (1, 2, 3, 4, 5): grid.append(row(s, f"ToM {en}/{ex}", tom(d, cost, en, ex), d))

us = get("^GSPC"); book = pd.concat([monthly(rsi2(us, .0003)), monthly(keltner(us, .0003)), monthly(drop(us, .0003)), monthly(tom(us, .0003))], axis=1).fillna(0).sum(axis=1)
for k, t in dax_T.items():
    if len(t) > 5:
        corr.append({"GER40 rule": k, "corr_vs_US_book": round(pd.concat([monthly(t), book], axis=1).fillna(0).corr().iloc[0, 1], 2),
                     "corr_vs_GER40_Keltner": round(pd.concat([monthly(t), monthly(dax_kelt)], axis=1).fillna(0).corr().iloc[0, 1], 2),
                     "yearly%": " ".join(f"{v:+.0f}" for v in (t.ret.groupby(t.index.year).sum() * 100).loc[2008:].values)})
ustt = pd.concat([monthly(tt(get("^DJI"), .0003)), monthly(tt(get("^NDX"), .0003))], axis=1).fillna(0).sum(axis=1)
dtt = dax_T["TT (Tue close)"]
print("GER40 TT vs US TT (US30+NAS100) monthly corr:", round(pd.concat([monthly(dtt), ustt], axis=1).fillna(0).corr().iloc[0, 1], 2))
wk = lambda t: set((t.index + pd.Timedelta(days=3)).to_period("W"))
print("weeks with a GER40 TT trade that also had a US30 TT trade:", len(wk(dtt) & wk(tt(get("^DJI"), .0003))), "/", len(wk(dtt)))
print("GER40 TT stop hits:", int((dtt.ret <= -.05).sum()), "| worst trade %:", round(dtt.ret.min()*100, 1), "| avg trade %:", round(dtt.ret.mean()*100, 2))
print("=== MAIN (before 2022 | 2022-now) ==="); print(pd.DataFrame(main).to_string(index=False))
print("\n=== CORRELATION ==="); print(pd.DataFrame(corr).to_string(index=False))
g = pd.DataFrame(grid)
for m in ("GER40", "EU50"):
    for fam in ("drop", "TT", "ToM"):
        x = g[(g.mkt == m) & g.rule.str.startswith(fam)]
        print(f"\n{m} {fam}: {len(x)} settings | PF>1.1 both: {((x['PF|08-21']>1.1)&(x['PF|22-now']>1.1)).sum()} | "
              f"PF-top5>1 both: {((x['PF-top5|08-21']>1)&(x['PF-top5|22-now']>1)).sum()} | median PF {x['PF|08-21'].median():.2f} -> {x['PF|22-now'].median():.2f}")
print(g[g.mkt == "GER40"].to_string(index=False))
