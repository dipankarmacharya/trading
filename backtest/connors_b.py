"""Larry Connors %b strategy (Quantified Strategies version) + overlap with RSI(2)."""
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 220)
COST = 0.0003
def get(s):
    d = yf.download(s, start="2006-01-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None)
    d = d[["Open","High","Low","Close"]].dropna(); return d[(d.High > d.Low) | (d.index > "2010")]
def pctb(c, n=5, k=2):
    m = c.rolling(n).mean(); s = c.rolling(n).std(ddof=0); return (c - (m - k*s)) / (2*k*s)
def sim(d, entry_sig, exit_sig, mode="open", stop=None, maxd=None):
    O, L, C = d.Open.values, d.Low.values, d.Close.values; es, xs = entry_sig.values, exit_sig.values
    out = []; i = 250; n = len(d)
    while i < n - 2:
        if not es[i]: i += 1; continue
        e = C[i] if mode == "close" else O[i+1]; j = i + 1; px = None
        while True:
            if stop and L[j] <= e*(1-stop): px = min(O[j], e*(1-stop)); break
            if xs[j] or j >= n-2 or (maxd and j-i >= maxd):
                px = C[j] if mode == "close" else O[j+1]; break
            j += 1
        out.append((d.index[i], px/e-1-COST, j-i)); i = j + 1
    return pd.DataFrame(out, columns=["t","ret","days"]).set_index("t")
def stats(t, d, a, b):
    x = t[(t.index >= a) & (t.index < b)].ret; m = (d.index >= a) & (d.index < b)
    yrs = m.sum()/252
    if len(x) == 0: return {}
    eq = (1+x).cumprod(); yr = x.groupby(x.index.year).sum()
    pf = x[x>0].sum()/-x[x<0].sum() if (x<0).any() else np.inf
    return {"trades/yr": round(len(x)/yrs,1), "win%": round((x>0).mean()*100), "avg%": round(x.mean()*100,2),
            "PF": round(pf,2), "ret/yr%": round((eq.iloc[-1]**(1/yrs)-1)*100,1), "maxDD%": round((eq/eq.cummax()-1).min()*100,1),
            "+yrs": f"{(yr>0).sum()}/{len(yr)}"}
P = [("2008-01-01","2022-01-01","2008-21"),("2022-01-01","2100-01-01","2022-now")]
rows = []; overlap = []
for sym in ("^GSPC","^NDX","^DJI","^GDAXI","^FTSE","^N225"):
    d = get(sym); c = d.Close; b = pctb(c); sma = c.rolling(200).mean()
    ent = (b < 0.2) & (b.shift(1) < 0.2) & (b.shift(2) < 0.2) & (c > sma); ex = b > 0.8
    tests = {"%b paper (close in/out)": sim(d, ent, ex, "close"),
             "%b practical (open in/out)": sim(d, ent, ex, "open"),
             "%b practical + 5% stop": sim(d, ent, ex, "open", stop=0.05),
             "%b lookback 10": sim(d, ((lambda bb: (bb<0.2)&(bb.shift(1)<0.2)&(bb.shift(2)<0.2))(pctb(c,10))) & (c>sma), pctb(c,10)>0.8, "open")}
    # RSI(2) like the bot (open in/out, exit RSI2>50, 10 days, 5% stop)
    dd = c.diff(); au = dd.clip(lower=0).ewm(alpha=.5,adjust=False).mean(); ad = (-dd.clip(upper=0)).ewm(alpha=.5,adjust=False).mean()
    r2 = 100-100/(1+au/ad); rsi = sim(d, (r2<10)&(c>c.ewm(span=200,adjust=False).mean()), r2>50, "open", stop=0.05, maxd=10)
    tests["RSI(2) for comparison"] = rsi
    for name, t in tests.items():
        for a, bb, lab in P: rows.append({"mkt": sym, "rule": name, "period": lab, **stats(t, d, a, bb)})
    pb = tests["%b practical + 5% stop"]
    # overlap: %b entries within 3 days of an RSI2 entry
    near = sum(any(abs((x - y).days) <= 4 for y in rsi.index) for x in pb.index)
    mb = pb.ret.groupby(pb.index.to_period("M")).sum(); mr = rsi.ret.groupby(rsi.index.to_period("M")).sum()
    mm = pd.concat([mb, mr], axis=1).fillna(0)
    overlap.append(f"{sym}: {near}/{len(pb)} %b trades start within 4 days of an RSI(2) trade; monthly corr {mm.corr().iloc[0,1]:.2f}")
print(pd.DataFrame(rows).to_string(index=False)); print(); print("\n".join(overlap))
