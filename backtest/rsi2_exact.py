"""Bot's exact RSI(2) logic (intraday take-profit at the RSI>50 price, 5% stop, 10-day close exit) vs Double-5 variants."""
exec(open("backtest/connors6.py").read().split("rows = []")[0])
import warnings; warnings.filterwarnings("ignore")
def rsi2_exact(df, cost, entry=10):
    c = df["Close"]; d = c.diff()
    au = d.clip(lower=0).ewm(alpha=0.5, adjust=False).mean(); ad = (-d.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
    rsi = 100 - 100 / (1 + au / ad); ema = c.ewm(span=200, adjust=False).mean(); tp = c + (ad - au).clip(lower=0)
    sig = (rsi < entry) & (c > ema); O, H, L, C = (df[k].values for k in ("Open", "High", "Low", "Close")); n, i = len(df), 200; out = []
    while i < n - 1:
        if not sig.iloc[i]: i += 1; continue
        e = O[i + 1]; stop = e * .95; j = i + 1; px = None
        while j < n:
            if L[j] <= stop: px = min(O[j], stop); break
            x = tp.iloc[j - 1]
            if H[j] >= x and (j > i + 1 or x > e): px = max(O[j], x) if j > i + 1 else x; break
            if j - i >= 10: px = C[j]; break
            j += 1
        if px is None: break
        out.append((df.index[i], px / e - 1 - cost, j - i, 1)); i = j + 1
    return trades_df(out)
def double_exact(df, cost, N=5, X=5, intraday=False):
    """buy next open after close at N-day low (above SMA200). exit: next open after close at X-day high (default),
    or intraday=True: limit at the prior X-day high close (sell if High reaches it)."""
    C = df.Close; tr = C > C.rolling(200).mean(); lo = C.rolling(N).min(); hi = C.rolling(X).max()
    sig = (tr & (C <= lo)).values; O, H, L, Cv = (df[k].values for k in ("Open", "High", "Low", "Close")); hv = hi.values
    n, i, out = len(df), 200, []
    while i < n - 2:
        if not sig[i]: i += 1; continue
        e = O[i + 1]; stop = e * .95; j = i + 1; px = None
        while j < n - 1:
            if L[j] <= stop: px = min(O[j], stop); break
            if intraday and H[j] >= hv[j - 1] and j > i + 1: px = max(O[j], hv[j - 1]); break
            if not intraday and Cv[j] >= hv[j]: px = O[j + 1]; break
            if j - i >= 10: px = O[j + 1]; break
            j += 1
        if px is None: break
        out.append((df.index[i], px / e - 1 - cost, j - i, 1)); i = j + 1
    return trades_df(out)
rows = []
for s in ("^GSPC", "^NDX"):
    d = get(s); cost = MKTS[s][1]
    for lab, t in (("BOT RSI(2) exact (intraday TP)", rsi2_exact(d, cost)),
                   ("Double-5 (exit next open)", double_exact(d, cost)),
                   ("Double-5 (intraday limit at 5d-high)", double_exact(d, cost, intraday=True)),
                   ("Double-4 (exit next open)", double_exact(d, cost, 4, 4))):
        rows.append(row(s, lab, t, d))
    a, b = monthly(rsi2_exact(d, cost)), monthly(double_exact(d, cost))
    print(s, "monthly corr RSI2 vs Double-5:", round(pd.concat([a, b], axis=1).fillna(0).corr().iloc[0, 1], 2))
print(pd.DataFrame(rows).to_string(index=False))
