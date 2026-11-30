"""Apply the PROVEN strategies to markets not yet covered: JP225, AUS200, HK50, UK100 (+ US30/NAS100 for ToM/drop/D5), gold, silver, oil."""
exec(open("backtest/dax_more.py").read().split("main, grid, corr = [], [], []")[0])
MKTS.update({"GC=F": ("XAUUSD", .0003), "SI=F": ("XAGUSD", .0008), "CL=F": ("USOIL", .0006)})
def d5(d, cost, stop=.05, maxd=10):
    c = d.Close.values; O = d.Open.values; L = d.Low.values; s200 = d.Close.rolling(200).mean().values
    lo5 = d.Close.rolling(5).min().values; hi5 = d.Close.rolling(5).max().values; n = len(c); out = []; i = 200
    while i < n - 2:
        if not (c[i] > s200[i] and c[i] <= lo5[i]): i += 1; continue
        e = O[i + 1]; j = i + 1; px = None
        while j < n - 1:
            if L[j] <= e * (1 - stop): px = min(O[j], e * (1 - stop)); break
            if c[j] >= hi5[j] or j - i >= maxd: px = O[j + 1]; break
            j += 1
        if px is None: break
        out.append((d.index[i], px / e - 1 - cost, j - i, 1)); i = j + 1
    return trades_df(out)
rows = []
for s in ("^N225", "^AXJO", "^HSI", "^FTSE", "^DJI", "^NDX", "GC=F", "SI=F", "CL=F"):
    d = get(s); cost = MKTS[s][1]
    fake = (d.Open == d.Close.shift()).mean()
    T = {"ToM 5/3": tom(d, cost), "Sharp drop": drop(d, cost), "TT": tt(d, cost), "RSI2": rsi2(d, cost), "Double-5": d5(d, cost),
         "Keltner long": keltner(d, cost, long_only=True)}
    if s in ("^DJI", "^NDX"): T = {k: T[k] for k in ("ToM 5/3", "Sharp drop", "Double-5")} if s == "^DJI" else {k: T[k] for k in ("ToM 5/3", "Sharp drop")}
    for k, t in T.items(): r = row(s, k, t, d); r["fake_open%"] = round(fake * 100); rows.append(r)
df = pd.DataFrame(rows); pd.set_option("display.width", 300); pd.set_option("display.max_columns", 30)
cols = ["mkt", "rule", "fake_open%"] + [c for c in df.columns if c.startswith(("n|", "tr/yr|", "PF|", "PF-top5|", "ret/yr%|", "DD%|"))]
print(df[cols].round(2).to_string(index=False))
