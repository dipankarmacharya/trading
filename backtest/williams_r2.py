"""Robustness for Larry Williams %R dip-buy on US30 and gold (XAUUSD). Long only, bull market = close > SMA(n).
Signal: close in bottom `thr` of the 10-day high-low range. Entry next open (or next close = late-entry check).
Exit: close back above the 10-day range midpoint (default), 5% stop, max 10 days."""
exec(open("backtest/extend.py").read().split("rows = []\nfor s in")[0])
D = {"US30": get("^DJI"), "XAUUSD": get("GC=F")}
COST = {"US30": .0003, "XAUUSD": .0003}

def wr(d, cost, thr=.10, sma_n=200, lb=10, exit_="mid", stop=.05, maxd=10, entry="open", rand=None):
    O, H, L, C = (d[k].values for k in ("Open", "High", "Low", "Close"))
    hh = pd.Series(H).rolling(lb).max().values; ll = pd.Series(L).rolling(lb).min().values
    sma = pd.Series(C).rolling(sma_n).mean().values; n = len(C); out = []; i = max(sma_n, 200)
    while i < n - 3:
        rng = hh[i] - ll[i]
        sig = rng > 0 and C[i] > sma[i] and (C[i] - ll[i]) / rng <= thr
        if rand is not None: sig = C[i] > sma[i] and rand[i]
        if not sig: i += 1; continue
        k = i + 1; e = O[k] if entry == "open" else C[k]; j = k if entry == "open" else k + 1; px = None
        while j < n - 1:
            if L[j] <= e * (1 - stop) and (entry == "open" or j > k): px = min(O[j], e * (1 - stop)); break
            mid = (hh[j] + ll[j]) / 2
            if (exit_ == "mid" and C[j] > mid) or (exit_ == "5d" and j - i >= 5) or (exit_ == "upclose" and C[j] > C[j-1]) or j - i >= maxd:
                px = O[j + 1]; break
            j += 1
        if px is None: break
        out.append((d.index[i], px / e - 1 - cost, j - i, 1)); i = j + 1
    t = trades_df(out); return t[t.index >= "2008"]

def pf(x): return x[x > 0].sum() / -x[x < 0].sum() if (x < 0).any() else np.inf
def rep(t, lab):
    if len(t) < 15: print(f"  {lab:40s} n={len(t)}"); return
    a, b = t[t.index < "2022"], t[t.index >= "2022"]; yrs = (t.index[-1] - t.index[0]).days / 365
    eq = (1 + t.ret).cumprod(); dd = (eq / eq.cummax() - 1).min()
    print(f"  {lab:40s} n={len(t):4d} ({len(t)/yrs:3.1f}/yr) win {(t.ret>0).mean()*100:3.0f}% avg {t.ret.mean()*100:+.3f}% PF {pf(t.ret):.2f} | 08-21 {pf(a.ret):.2f} | 22-now {pf(b.ret):.2f} | no top5 {pf(t.ret.drop(t.ret.nlargest(5).index)):.2f} | DD {dd*100:5.1f}% | {((eq.iloc[-1])**(1/yrs)-1)*100:+.1f}%/yr")

for m, d in D.items():
    c = COST[m]
    print(f"\n################ {m} ################")
    base = wr(d, c); rep(base, "DEFAULT thr .10, SMA200, exit mid")
    print("  -- thresholds"); [rep(wr(d, c, thr=x), f"thr {x:.2f}") for x in (.05, .15, .20, .25)]
    print("  -- trend filter"); [rep(wr(d, c, sma_n=x), f"SMA{x}") for x in (100, 150, 250)]
    print("  -- lookback"); [rep(wr(d, c, lb=x), f"range lookback {x}d") for x in (5, 7, 15, 20)]
    print("  -- exits"); [rep(wr(d, c, exit_=x), f"exit {x}") for x in ("upclose", "5d")]
    print("  -- costs"); [rep(wr(d, c * x), f"costs x{x}") for x in (2, 3)]
    print("  -- late entry (next CLOSE instead of next open)"); rep(wr(d, c, entry="close"), "enter at next close")
    print("  -- by year (sum of %):", " ".join(f"{y}:{v*100:+.1f}" for y, v in base.ret.groupby(base.index.year).sum().items()))
    # placebo: random bull-market days, same exit logic, matched trade count roughly
    rng = np.random.default_rng(7); prob = len(base) / max(1, (d.Close > d.Close.rolling(200).mean()).loc["2008":].sum())
    pl = [wr(d, c, rand=rng.random(len(d)) < prob * 1.0).ret.mean() for _ in range(30)]
    print(f"  -- placebo (random bull-market days, same exits, 30 runs): real avg {base.ret.mean()*100:+.3f}% vs random {np.mean(pl)*100:+.3f}% (max {np.max(pl)*100:+.3f}%)")

# overlap with Turnaround Tuesday on US30 (same holding days)
tt_us30 = tt(D["US30"], .0003); tt_us30 = tt_us30[tt_us30.index >= "2008"]
w = wr(D["US30"], .0003)
mw = w.ret.groupby(w.index.to_period("M")).sum(); mt = tt_us30.ret.groupby(tt_us30.index.to_period("M")).sum()
j = pd.concat([mw, mt], axis=1).fillna(0); print(f"\nmonthly correlation US30 %R vs US30 Turnaround Tuesday: {j.corr().iloc[0,1]:.2f}")
g = wr(D["XAUUSD"], .0003); mg = g.ret.groupby(g.index.to_period("M")).sum()
j2 = pd.concat([mw, mg], axis=1).fillna(0); print(f"monthly correlation US30 %R vs gold %R: {j2.corr().iloc[0,1]:.2f}")
