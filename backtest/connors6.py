"""Connors 6 (QS versions) vs the bot's RSI(2), on US500 and NAS100. Next-open entries/exits, 5% stop, 10-day max."""
exec(open("backtest/qs_hunt.py").read().split("main, ov = []")[0])
import warnings; warnings.filterwarnings("ignore")
def six(d, cost):
    H, L, C = d.High, d.Low, d.Close; sma200 = C.rolling(200).mean(); tr = (C > sma200)
    Cv, Hv = C.values, H.values; up_exit = lambda j: Cv[j] > Hv[j - 1]; out = {}
    lo5, hi5 = C.rolling(5).min(), C.rolling(5).max()
    out["double5 (5d low -> 5d high)"] = generic(d, cost, (tr & (C <= lo5)).values, lambda j, h=hi5.values: Cv[j] >= h[j])
    for N in (7,):
        lo, hi = C.rolling(N).min(), C.rolling(N).max()
        out["double7 (Connors original)"] = generic(d, cost, (tr & (C <= lo)).values, lambda j, h=hi.values: Cv[j] >= h[j])
    down = (C < C.shift()).astype(int).rolling(5).sum()
    out["4 of 5 days down, <SMA5"] = generic(d, cost, (tr & (C < C.rolling(5).mean()) & (down >= 4)).values, up_exit)
    mid = C.rolling(5).mean(); sd = C.rolling(5).std(); pb = (C - (mid - 2 * sd)) / (4 * sd)
    out["%b<0.2 x3 days"] = generic(d, cost, (tr & (pb < .2) & (pb.shift() < .2) & (pb.shift(2) < .2)).values, up_exit)
    r2 = rsi(C, 2); r2v = r2.values
    out["R3 (RSI2 falls 3d, <20)"] = generic(d, cost, (tr & (r2 < 20) & (r2 < r2.shift()) & (r2.shift() < r2.shift(2)) & (r2.shift(2) < r2.shift(3))).values, lambda j: r2v[j] > 70)
    r5 = rsi(C, 5); r5v = r5.values
    out["RSI5<30 exit>50"] = generic(d, cost, (tr & (r5 < 30)).values, lambda j: r5v[j] > 50)
    lhll = (H < H.shift()) & (L < L.shift())
    out["3-day lower high+low"] = generic(d, cost, (tr & lhll & lhll.shift(1) & lhll.shift(2)).values, up_exit)
    return out
rows = []
for s in ("^GSPC", "^NDX"):
    d = get(s); cost = MKTS[s][1]
    base = rsi2(d, cost); rows.append(row(s, "** BOT RSI(2) **", base, d))
    for k, t in six(d, cost).items():
        r = row(s, k, t, d)
        r["corr_vs_RSI2"] = round(pd.concat([monthly(t), monthly(base)], axis=1).fillna(0).corr().iloc[0, 1], 2)
        rows.append(r)
print(pd.DataFrame(rows).drop(columns=[c for c in ("ret/yr%|08-21", "ret/yr%|22-now") if False]).to_string(index=False))
