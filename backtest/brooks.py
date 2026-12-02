"""Al Brooks, Trading Price Action: Trading Ranges (2012) - two ideas made mechanical, daily bars, 2008-now.
A) 'High 2 / Low 2': in a trend (EMA20 vs EMA50), buy the SECOND time a pullback bar trades above the prior bar's high
   (buy stop at prior bar high), stop = pullback low; targets: prior swing high, 1R, 2R; max 10 bars. Mirror for L2 shorts.
B) '80% of attempts to break out of a trading range fail': after a close above the prior 20-day high (or below the low),
   how often is it back inside within 5 days, and what does fading / following it earn?"""
exec(open("backtest/multi.py").read().split("data = {}")[0])
import yfinance as yf
M = {"^GSPC": ("SPX500", .0003), "^NDX": ("NAS100", .0003), "^DJI": ("US30", .0003), "^GDAXI": ("GER40", .0004),
     "GC=F": ("XAUUSD", .0003), "BTC-USD": ("BTCUSD", .002)}

def h2(d, cost, target="swing", sign=1, maxd=10):
    O, H, L, C = (d[k].values for k in ("Open", "High", "Low", "Close"))
    if sign == -1: O, H, L, C = -O, -L, -H, -C               # run L2 as H2 on the inverted chart
    e20 = pd.Series(C).ewm(span=20, adjust=False).mean().values; e50 = pd.Series(C).ewm(span=50, adjust=False).mean().values
    out = []; sh = H[0]; plow = np.inf; cnt = 0; i = 60; n = len(C)
    while i < n - 1:
        if H[i] >= sh: sh, plow, cnt = H[i], np.inf, 0; i += 1; continue
        trig = H[i - 1]; stop = min(plow, L[i - 1])
        if H[i] > trig: cnt += 1
        else: plow = min(plow, L[i]); i += 1; continue
        if not (cnt == 2 and e20[i - 1] > e50[i - 1] and e20[i - 1] > e20[i - 6]):
            plow = min(plow, L[i]); i += 1; continue
        e = max(O[i], trig); risk = e - stop
        if risk <= 0 or risk > 0.15 * abs(e): plow = min(plow, L[i]); i += 1; continue
        tp = sh if target == "swing" else e + (1 if target == "1R" else 2) * risk
        if tp <= e: tp = e + risk
        j = i; px = None
        if L[i] <= stop: px = stop                            # conservative: stopped on the entry bar
        else:
            j = i + 1
            while j < n and j - i <= maxd:
                if L[j] <= stop: px = min(O[j], stop); break
                if H[j] >= tp: px = max(O[j], tp); break
                j += 1
            if px is None: j = min(j, n - 1); px = C[j]
        r = (px - e) / abs(e) - cost
        out.append((d.index[i], r, j - i, sign)); sh, plow, cnt = max(sh, H[i]), np.inf, 0; i = j + 1
    return trades_df(out)

def pf(x): return x[x > 0].sum() / -x[x < 0].sum() if (x < 0).any() else np.inf
def rep(t, lab):
    t = t.astype({"ret": float}) if len(t) else t
    if len(t) < 15: print(f"  {lab:34s} n={len(t)}"); return
    a, b = t[t.index < "2022"], t[t.index >= "2022"]
    print(f"  {lab:34s} n={len(t):4d} win {(t.ret>0).mean()*100:3.0f}% avg {t.ret.mean()*100:+.3f}% PF {pf(t.ret):.2f} | 08-21 PF {pf(a.ret):.2f} | 22-now PF {pf(b.ret):.2f} | no top5 {pf(t.ret.drop(t.ret.nlargest(5).index)):.2f}")

D = {}
for s in M:
    d = get(s); D[s] = d[d.index >= "2007-06-01"]
print("=== A) High 2 (long, uptrend) / Low 2 (short, downtrend), daily ===")
for tgt in ("swing", "1R", "2R"):
    print(f"-- target {tgt}")
    allt = []
    for s, (nm, c) in M.items():
        tl = h2(D[s], c, tgt, 1); ts = h2(D[s], c, tgt, -1)
        tl = tl[tl.index >= "2008"]; ts = ts[ts.index >= "2008"]
        rep(tl, f"{nm} H2 long"); rep(ts, f"{nm} L2 short"); allt += [tl, ts]
    P = pd.concat([x for x in allt if len(x)]); P["ret"] = P.ret.astype(float); rep(P, "ALL pooled")

print("\n=== B) Range breakout: close beyond the prior 20-day high/low ===")
for s, (nm, c) in M.items():
    d = D[s]; C, H, L, O = d.Close, d.High, d.Low, d.Open
    hi20, lo20 = H.rolling(20).max().shift(1), L.rolling(20).min().shift(1)
    up = (C > hi20) & (d.index >= "2008"); dn = (C < lo20) & (d.index >= "2008")
    back_up = pd.Series([(C.iloc[i+1:i+6] < hi20.iloc[i]).any() if i + 6 < len(d) else np.nan for i in range(len(d))], index=d.index)
    back_dn = pd.Series([(C.iloc[i+1:i+6] > lo20.iloc[i]).any() if i + 6 < len(d) else np.nan for i in range(len(d))], index=d.index)
    f5 = O.shift(-6) / O.shift(-1) - 1                      # next open -> open 5 days later
    base = f5[d.index >= "2008"].mean()
    print(f"  {nm:7s} up-breaks n={up.sum():4d}: back inside within 5d {back_up[up].mean()*100:3.0f}% | next 5d {f5[up].mean()*100:+.2f}% (all days {base*100:+.2f}%)"
          f" || down-breaks n={dn.sum():4d}: back inside {back_dn[dn].mean()*100:3.0f}% | next 5d {f5[dn].mean()*100:+.2f}%")
