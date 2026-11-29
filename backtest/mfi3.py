exec(open("backtest/mfi2.py").read().split("rows = []")[0])
d, m2 = mfi_from("QQQ", "^NDX", 2)
q = dl("QQQ", "1999-01-01").reindex(d.index); tp = ((q.High + q.Low + q.Close) / 3).values
C = d.Close.values; cost = 3e-4
base = sim(d, m2 < 20, m2 > 80, cost)
# 1) Is it just '2 down days'? Same exit, price-only versions
two_tp_down = np.r_[False, False, (tp[2:] < tp[1:-1]) & (tp[1:-1] < tp[:-2])]
two_c_down = np.r_[False, False, (C[2:] < C[1:-1]) & (C[1:-1] < C[:-2])]
print("=== 1) volume vs price-only ===")
print("share of MFI2<20 signals that are just '2 lower typical prices':", round((two_tp_down & (m2 < 20)).sum() / max((m2 < 20).sum(), 1), 2))
for name, sig in (("MFI2<20 (volume)", m2 < 20), ("2 lower typical prices", two_tp_down), ("2 lower closes", two_c_down)):
    print(row("^NDX", name, sim(d, sig, m2 > 80, cost), d))
# random-day placebo: same number of entries, same trend filter + exit
rng = np.random.default_rng(0); sma = d.Close.rolling(200).mean().values; ok = np.where(C > sma)[0]; pfs = []
for k in range(200):
    pick = np.zeros(len(d), bool); pick[rng.choice(ok, size=int((m2 < 20).sum() * 0.75), replace=False)] = True
    t = sim(d, pick, m2 > 80, cost); x = t.ret; pfs.append(x[x > 0].sum() / -x[x < 0].sum())
x = base.ret; pf = x[x > 0].sum() / -x[x < 0].sum()
print(f"placebo (random entry days, same filter/exit): PF median {np.median(pfs):.2f}, 95th pct {np.percentile(pfs,95):.2f}; real MFI PF {pf:.2f}")

# 2) portfolio effect on the Nasdaq book (each strategy = 1 unit, daily mark-to-market approximated by trade returns on exit day)
def daily_pos(t):
    s = pd.Series(0.0, index=d.index)
    for ts, r_ in t.ret.items():
        i = d.index.get_loc(ts); n_ = int(t.loc[ts, "days"]) if np.ndim(t.loc[ts, "days"]) == 0 else int(t.loc[ts, "days"].iloc[0])
        s.iloc[i + 1:i + 1 + n_] = 1
    return s
book = {"RSI2": rsi2(d, cost), "Drop": drop(d, cost), "TT": tt(d, cost)}
pos_book = sum(daily_pos(t) for t in book.values()); pos_m = daily_pos(base)
print("\n=== 2) stacking ===")
print(f"days MFI holds NAS100: {int(pos_m.sum())} | of those, days the book ALSO holds NAS100: {int(((pos_m > 0) & (pos_book > 0)).sum())} "
      f"({((pos_m > 0) & (pos_book > 0)).sum() / pos_m.sum() * 100:.0f}%)")
def eq(trs):
    r = pd.concat([t.ret for t in trs]).groupby(level=0).sum().reindex(d.index).fillna(0); return r
for lab, trs in (("book (RSI2+Drop+TT)", list(book.values())), ("book + MFI", list(book.values()) + [base])):
    for a, b, p in (("2008", "2022", "08-21"), ("2022", "2100", "22-now")):
        r = eq(trs); r = r[(r.index >= a) & (r.index < b)]; e = (1 + r).cumprod()
        mo = r.resample("ME").sum()
        print(f"  {lab:22s} {p}: total {(e.iloc[-1]-1)*100:+.0f}%  maxDD {(e/e.cummax()-1).min()*100:.0f}%  monthly Sharpe {mo.mean()/mo.std()*np.sqrt(12):.2f}")
# 3) recent signals for a sanity check
print("\n=== 3) last 8 MFI trades ==="); print(base.tail(8))
print("current MFI2:", round(m2[-1], 1), "| NDX above 200d:", bool(C[-1] > sma[-1]))
