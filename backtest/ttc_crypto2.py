src = open("backtest/ttc_pa.py").read().split("for tf in")[0]
src = src.replace("def run(d, cost, rr=1.4, need_tests=2):", "def run(d, cost, rr=1.4, need_tests=2, zw=.3, fr=2):")
src = src.replace("ph = [i for i in range(2, n - 2) if H[i] > max(H[i-2], H[i-1], H[i+1], H[i+2])]",
                  "ph = [i for i in range(fr, n - fr) if H[i] > max(np.r_[H[i-fr:i], H[i+1:i+fr+1]])]")
src = src.replace("pl = [i for i in range(2, n - 2) if L[i] < min(L[i-2], L[i-1], L[i+1], L[i+2])]",
                  "pl = [i for i in range(fr, n - fr) if L[i] < min(np.r_[L[i-fr:i], L[i+1:i+fr+1]])]")
src = src.replace("p + 2 <= i]", "p + fr <= i]").replace("lvl + .3 * a and H[i] >= lvl - .3 * a", "lvl + zw * a and H[i] >= lvl - zw * a")
exec(src)
d = get("BTC-USD", "max"); c = 1e-3
rows = []
for nt in (1, 2, 3):
    for zw in (.2, .3, .5):
        for fr in (2, 3):
            for rr in (1.4, 2.0, 3.0):
                tr = run(d, c, rr, nt, zw, fr); r = {"tests": nt, "zone": zw, "fractal": fr, "RR": rr}
                for a, b, lab in (("2000", "2022", "to21"), ("2022", "2100", "22on")):
                    s = st(tr, a, b); r.update({f"n|{lab}": s.get("n"), f"avgR|{lab}": s.get("avgR")})
                rows.append(r)
g = pd.DataFrame(rows); print(g.to_string(index=False))
ok = g[(g["avgR|to21"] > 0) & (g["avgR|22on"] > 0)]
print(f"\nsettings positive in BOTH periods: {len(ok)}/{len(g)} | median avgR to21 {g['avgR|to21'].median():.2f}, 22on {g['avgR|22on'].median():.2f}")
# default system: compare with buy&hold-direction luck: same trades but random side
tr = run(d, c, 2.0)
print("\ndefault (2R) trades:", len(tr), "| avgR", round(tr.R.mean(), 2), "| t-stat", round(tr.R.mean() / tr.R.std() * np.sqrt(len(tr)), 2))
# overlap with the live Bitcoin trend strategy (close > 50-day SMA)
sma = d.Close.rolling(50).mean(); above = (d.Close > sma).reindex(tr.index)
lg = tr[tr.side == 1]; sh = tr[tr.side == -1]
print(f"longs: {len(lg)}, of which taken while BTC trend strategy was already long: {int(above.reindex(lg.index).sum())}")
print(f"shorts: {len(sh)}, avgR {sh.R.mean():.2f}, t {sh.R.mean()/sh.R.std()*np.sqrt(len(sh)):.2f}  (shorts add something the long-only trend rule can't)")
print("yearly R:", " ".join(f"{y}:{v:+.1f}" for y, v in tr.R.groupby(tr.index.year).sum().items()))
