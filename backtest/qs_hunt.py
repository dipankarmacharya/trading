"""QS hunt: 3x lower-high/lower-low, N-day low, Williams %R(2), Triple RSI, outside day - on US500/NAS100/US30/GER40.
Signal on the daily close, enter at the next open, exit at the open after the exit signal. Costs per round trip."""
exec(open("backtest/dax_more.py").read().split("main, grid, corr")[0])   # multi.py helpers + drop, tt, tom
import warnings; warnings.filterwarnings("ignore")

def generic(d, cost, entry, exit_fn, maxd=10, stop=.05):
    O, L, C = d.Open.values, d.Low.values, d.Close.values; n = len(d); out = []; i = 200
    while i < n - 2:
        if not entry[i]: i += 1; continue
        e = O[i + 1]; j = i + 1
        while True:
            if L[j] <= e * (1 - stop): px = min(O[j], e * (1 - stop)); j += 1; break
            if exit_fn(j) or j - i >= maxd or j >= n - 2: px = O[j + 1]; j += 1; break
            j += 1
        out.append((d.index[i], px / e - 1 - cost, j - i, 1)); i = j
    return trades_df(out)

def rsi(c, n):
    dd = c.diff(); au = dd.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); ad = (-dd.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + au / ad)

def strategies(d, cost):
    H, L, C = d.High, d.Low, d.Close; sma200 = C.rolling(200).mean(); trend = (C > sma200).values
    C_, H_ = C.values, H.values
    up_exit = lambda j: C_[j] > H_[j - 1]                       # close above yesterday's high
    out = {}
    lhll = (H < H.shift()) & (L < L.shift())
    lh3 = (lhll & lhll.shift(1) & lhll.shift(2)).values
    for hold in (1, 3, 5):
        out[f"3xLHLL hold{hold}d"] = generic(d, cost, lh3, lambda j: False, maxd=hold)
    out["3xLHLL exit>prevHigh"] = generic(d, cost, lh3, up_exit)
    out["3xLHLL +trend exit>prevHigh"] = generic(d, cost, lh3 & trend, up_exit)
    for N in (5, 10, 20):
        low_n = (C <= C.rolling(N).min()).values
        out[f"{N}d-low close, exit>prevHigh"] = generic(d, cost, low_n, up_exit)
        out[f"{N}d-low +trend, exit>prevHigh"] = generic(d, cost, low_n & trend, up_exit)
    wr = (-100 * (H.rolling(2).max() - C) / (H.rolling(2).max() - L.rolling(2).min())).values
    for lvl in (-90, -95):
        out[f"W%R2<{lvl} exit>-30"] = generic(d, cost, wr < lvl, lambda j, wr=wr: wr[j] > -30)
        out[f"W%R2<{lvl} +trend exit>-30"] = generic(d, cost, (wr < lvl) & trend, lambda j, wr=wr: wr[j] > -30)
    r5 = rsi(C, 5); r5v = r5.values
    trsi = ((r5 < 30) & (r5 < r5.shift()) & (r5.shift() < r5.shift(2)) & (r5.shift(2) < r5.shift(3)) & (r5.shift(3) < 60) & (C > sma200)).values
    out["TripleRSI exit RSI5>50"] = generic(d, cost, trsi, lambda j: r5v[j] > 50)
    ibs = ((C - L) / (H - L).replace(0, np.nan)).fillna(.5)
    outside = ((H > H.shift()) & (L < L.shift()) & (ibs < .25)).values
    out["OutsideDay weakclose exit>prevHigh"] = generic(d, cost, outside, up_exit)
    out["OutsideDay weakclose +trend"] = generic(d, cost, outside & trend, up_exit)
    return out

main, ov = [], []
for s in ("^GSPC", "^NDX", "^DJI", "^GDAXI"):
    d = get(s); cost = MKTS[s][1]
    if s == "^GDAXI":
        book = pd.concat([monthly(keltner(d, cost, long_only=True)), monthly(tt(d, cost))], axis=1).fillna(0).sum(axis=1)
        bdays = set(keltner(d, cost, long_only=True).index) | set(tt(d, cost).index)
    else:
        rs, kt, dr = rsi2(d, cost), keltner(d, cost), drop(d, cost)
        book = pd.concat([monthly(rs), monthly(kt), monthly(dr)], axis=1).fillna(0).sum(axis=1)
        bdays = set(rs.index) | set(kt.index) | set(dr.index)
    for k, t in strategies(d, cost).items():
        main.append(row(s, k, t, d))
        if len(t) > 10:
            near = sum(any(abs((x - y).days) <= 3 for y in bdays) for x in t.index)
            ov.append({"mkt": MKTS[s][0], "rule": k, "corr_vs_book": round(pd.concat([monthly(t), book], axis=1).fillna(0).corr().iloc[0, 1], 2),
                       "trades_near_book": f"{near}/{len(t)}"})
m = pd.DataFrame(main)
print("=== MAIN (before 2022 | 2022-now) ==="); print(m.to_string(index=False))
print("\n=== OVERLAP with the live book on the same market (US: RSI2+Keltner+Sharp drop; GER40: Keltner+TT) ===")
print(pd.DataFrame(ov).to_string(index=False))
ok = m[(m["PF|08-21"] > 1.2) & (m["PF|22-now"] > 1.2) & (m["PF-top5|08-21"] > 1.05) & (m["PF-top5|22-now"] > 1.05)]
print("\n=== PASS FIRST SCREEN (PF>1.2 both, PF-top5>1.05 both) ==="); print(ok.to_string(index=False))
