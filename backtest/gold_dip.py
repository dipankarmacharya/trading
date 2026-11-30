"""Gold Keltner-long and Double-5: robustness. Placebo = random entries with the same holding lengths (keeps gold's drift).
Nearby settings, overlap between the two, yearly, 2015-21 slice, and the cost at 0.06%."""
exec(open("backtest/extend.py").read().split("rows = []")[0])
d = get("GC=F"); cost = .0003; idx = d.index; O = d.Open.values; n = len(d)
K = keltner(d, cost, long_only=True); D = d5(d, cost)
def placebo(t, a="2008"):
    t = t[t.index >= a]; rng = np.random.default_rng(0); start = idx.searchsorted(pd.Timestamp(a)); vals = []
    for _ in range(500):
        ks = rng.integers(start, n - 15, len(t)); vals.append(np.mean([O[min(k + 1 + h, n - 1)] / O[k + 1] - 1 - cost for k, h in zip(ks, t.days.values)]))
    return t.ret.mean(), np.mean(vals), np.mean(np.array(vals) < t.ret.mean())
for name, t in (("Keltner long", K), ("Double-5", D)):
    print(f"\n=== GOLD {name} ===")
    for a, b in (("2008", "2015"), ("2015", "2022"), ("2022", "2100")):
        x = t[(t.index >= a) & (t.index < b)].ret; pf = x[x > 0].sum() / -x[x < 0].sum()
        print(f"  {a}-{b[2:] if b<'2100' else 'now'}: n={len(x):3d} avg {x.mean()*1e4:+5.0f}bp win {(x>0).mean()*100:.0f}% PF {pf:.2f} avg hold {t[(t.index>=a)&(t.index<b)].days.mean():.1f}d")
    real, pl, beat = placebo(t); print(f"  PLACEBO 2008+: real {real*1e4:+.0f}bp/trade vs random same-hold {pl*1e4:+.0f}bp -> beats {beat*100:.0f}% of 500")
    real, pl, beat = placebo(t, "2022"); print(f"  PLACEBO 2022+: real {real*1e4:+.0f}bp vs random {pl*1e4:+.0f}bp -> beats {beat*100:.0f}%")
    y = t.ret.groupby(t.index.year).sum() * 100; print("  yearly %:", " ".join(f"{k}:{v:+.0f}" for k, v in y.items() if k >= 2008))
    x = t[t.index >= "2022"].ret - .0003; print(f"  2022+ at 0.06% cost: PF {x[x>0].sum()/-x[x<0].sum():.2f}")
print("\n=== nearby settings ===")
for T_ in (20, 30, 40):
    for st in (3.0, 4.0, 5.0):
        t = keltner(d, cost, T=T_, stops={1: st, -1: 1.0}, long_only=True)
        f = lambda a, b: (lambda x: f"{x[x>0].sum()/-x[x<0].sum():.2f}")(t[(t.index >= a) & (t.index < b)].ret)
        print(f"  Keltner T={T_} stop={st}ATR: PF 08-21 {f('2008','2022')} | 22-now {f('2022','2100')} | n/yr {len(t[t.index>='2008'])/18.9:.0f}")
for mx in (5, 10, 15):
    for sp in (.03, .05, .08):
        t = d5(d, cost, stop=sp, maxd=mx); f = lambda a, b: (lambda x: f"{x[x>0].sum()/-x[x<0].sum():.2f}")(t[(t.index >= a) & (t.index < b)].ret)
        print(f"  Double-5 maxdays={mx} stop={sp*100:.0f}%: PF 08-21 {f('2008','2022')} | 22-now {f('2022','2100')}")
def held(t):
    m = np.zeros(n, bool)
    for dt, r in t.iterrows(): k = idx.get_loc(dt); m[k + 1:k + 1 + int(r.days)] = True
    return m
hk, hd = held(K), held(D)
print(f"\n=== overlap: days in Keltner {hk.mean()*100:.0f}% | in Double-5 {hd.mean()*100:.0f}% | both {(hk&hd).mean()*100:.0f}% | D5 trades starting while Keltner open: "
      f"{np.mean([hk[idx.get_loc(t_)+1] for t_ in D.index])*100:.0f}%")
gr = d.Close.pct_change().fillna(0).values
for a in ("2008", "2022"):
    m = idx >= pd.Timestamp(a); f = lambda x: x[m].mean() / x[m].std() * np.sqrt(252)
    print(f"  daily Sharpe {a}+: Keltner {f(hk*gr):.2f} | D5 {f(hd*gr):.2f} | either (max 1 unit) {f((hk|hd)*gr):.2f} | gold buy&hold {f(gr):.2f}")
