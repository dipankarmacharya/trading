"""Larry Williams 'A Winning Futures Trading Strategy' (1989), ch.5: %R over 10 days.
Buy in bull markets when today's close is in the bottom 5% of the 10-day high-low range (his '%R above 95%');
short in bear markets when the close is in the top 5-10% (we use 5%). Bull/bear = close vs 200-day SMA.
Exits not given in the book: tested (a) close back above the range midpoint, (b) 5 days, (c) first up close; 5% stop; max 10 days.
Overlap check vs Double-5 / RSI(2) signal days."""
exec(open("backtest/extend.py").read().split("rows = []\nfor s in")[0])
M = {"^GSPC": ("SPX500", .0003), "^NDX": ("NAS100", .0003), "^DJI": ("US30", .0003), "^GDAXI": ("GER40", .0004),
     "GC=F": ("XAUUSD", .0003), "BTC-USD": ("BTCUSD", .002)}
def wr(d, cost, sign=1, exit_="mid", thr=.05, stop=.05, maxd=10):
    O, H, L, C = (d[k].values for k in ("Open", "High", "Low", "Close"))
    hh = pd.Series(H).rolling(10).max().values; ll = pd.Series(L).rolling(10).min().values
    sma = pd.Series(C).rolling(200).mean().values; n = len(C); out = []; i = 200
    while i < n - 2:
        rng = hh[i] - ll[i]
        if rng <= 0: i += 1; continue
        pos = (C[i] - ll[i]) / rng          # 0 = at the 10-day low, 1 = at the high
        sig = (sign == 1 and C[i] > sma[i] and pos <= thr) or (sign == -1 and C[i] < sma[i] and pos >= 1 - thr)
        if not sig: i += 1; continue
        e = O[i + 1]; j = i + 1; px = None
        while j < n - 1:
            if sign == 1 and L[j] <= e * (1 - stop): px = min(O[j], e * (1 - stop)); break
            if sign == -1 and H[j] >= e * (1 + stop): px = max(O[j], e * (1 + stop)); break
            mid = (pd.Series(H[max(0, j-9):j+1]).max() + pd.Series(L[max(0, j-9):j+1]).min()) / 2
            done = (exit_ == "mid" and ((sign == 1 and C[j] > mid) or (sign == -1 and C[j] < mid))) or \
                   (exit_ == "upclose" and ((sign == 1 and C[j] > C[j-1]) or (sign == -1 and C[j] < C[j-1]))) or \
                   (exit_ == "5d" and j - i >= 5) or j - i >= maxd
            if done: px = O[j + 1]; break
            j += 1
        if px is None: break
        out.append((d.index[i], sign * (px / e - 1) - cost, j - i, sign)); i = j + 1
    return trades_df(out)
def pf(x): return x[x > 0].sum() / -x[x < 0].sum() if (x < 0).any() else np.inf
def rep(t, lab):
    t = t[t.index >= "2008"]
    if len(t) < 15: print(f"  {lab:30s} n={len(t)}"); return
    a, b = t[t.index < "2022"], t[t.index >= "2022"]; yrs = (t.index[-1] - t.index[0]).days / 365
    print(f"  {lab:30s} n={len(t):4d} ({len(t)/yrs:3.0f}/yr) win {(t.ret>0).mean()*100:3.0f}% avg {t.ret.mean()*100:+.3f}% PF {pf(t.ret):.2f} | 08-21 {pf(a.ret):.2f} | 22-now {pf(b.ret):.2f} | no top5 {pf(t.ret.drop(t.ret.nlargest(5).index)):.2f}")
D = {s: get(s) for s in M}
for ex in ("mid", "upclose", "5d"):
    print(f"=== exit: {ex} ===")
    for s, (nm, c) in M.items():
        rep(wr(D[s], c, 1, ex), f"{nm} long (bull)"); rep(wr(D[s], c, -1, ex), f"{nm} short (bear)")
print("\n=== nearby threshold (exit mid, longs) ===")
for thr in (.0, .10, .20):
    for s, (nm, c) in list(M.items())[:5]: rep(wr(D[s], c, 1, "mid", thr), f"{nm} long thr {thr:.2f}")
print("\n=== overlap with what the bot already trades (signal days, longs) ===")
for s, nm in (("^NDX", "NAS100"), ("^GSPC", "SPX500")):
    w = set(wr(D[s], .0003, 1, "mid").index); d5s = set(d5(D[s], .0003).index); r2 = set(rsi2(D[s], .0003).index)
    print(f"  {nm}: %R signals {len(w)} | same day as Double-5 {len(w & d5s)} | same day as RSI(2) {len(w & r2)} | either {len(w & (d5s | r2))}")
