"""Win rate of each live strategy, same functions/costs as the original tests. 2008-now (BTC/ETH 2017-now)."""
exec(open("backtest/extend.py").read().split("rows = []\nfor s in")[0])
D = {s: get(s) for s in ("^GSPC", "^NDX", "^DJI", "^GDAXI")}
c = lambda s: MKTS[s][1]
T = {
    "drop US500": drop(D["^GSPC"], c("^GSPC")), "drop NAS100": drop(D["^NDX"], c("^NDX")),
    "keltner US500": keltner(D["^GSPC"], c("^GSPC")),
    "keltner_dax GER40": keltner(D["^GDAXI"], c("^GDAXI"), long_only=True),
    "rsi2 US500": rsi2(D["^GSPC"], c("^GSPC")), "rsi2 NAS100": rsi2(D["^NDX"], c("^NDX")),
    "d5 NAS100": d5(D["^NDX"], c("^NDX")),
    "tom US500": tom(D["^GSPC"], c("^GSPC")),
    "tt US30": tt(D["^DJI"], c("^DJI")), "tt NAS100": tt(D["^NDX"], c("^NDX")),
    "tt_dax GER40": tt(D["^GDAXI"], c("^GDAXI")),
}
for k, t in T.items():
    t = t[t.index >= "2008-01-01"]; a = t[t.index < "2022"]; b = t[t.index >= "2022"]
    print(f"{k:20s} n={len(t):4d} win {(t.ret>0).mean()*100:4.1f}%  (08-21 {(a.ret>0).mean()*100:4.1f}%, 22-now {(b.ret>0).mean()*100:4.1f}%)  avg win {t.ret[t.ret>0].mean()*100:+.2f}% avg loss {t.ret[t.ret<0].mean()*100:+.2f}%")
for s in ("BTC-USD", "ETH-USD"):
    d = yf.download(s, start="2016-01-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    cl = d.Close.dropna(); sma = cl.rolling(50).mean(); pos = (cl > sma).astype(int); out = []; inpos = False
    for i in range(50, len(cl)):
        if not inpos and pos.iloc[i] == 1: inpos, e, t0 = True, cl.iloc[i], cl.index[i]
        elif inpos and pos.iloc[i] == 0: inpos = False; out.append((t0, cl.iloc[i] / e - 1 - .0025))
    r = pd.Series([x[1] for x in out], index=[x[0] for x in out]); r = r[r.index >= "2017-01-01"]
    print(f"{'btc '+s:20s} n={len(r):4d} win {(r>0).mean()*100:4.1f}%  (17-21 {(r[r.index<'2022']>0).mean()*100:4.1f}%, 22-now {(r[r.index>='2022']>0).mean()*100:4.1f}%)  avg win {r[r>0].mean()*100:+.1f}% avg loss {r[r<0].mean()*100:+.1f}%")
