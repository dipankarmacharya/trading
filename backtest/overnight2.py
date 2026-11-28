import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 220)
COST = 0.0003
def get(s):
    d = yf.download(s, start="2006-01-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d[["Open","High","Low","Close"]].dropna()
def summ(name, r, d):
    out = []
    for a, b, lab in (("2008","2022","2008-21"), ("2022","2100","2022-now")):
        x = r[(r.index >= a) & (r.index < b)]; yrs = ((d.index >= a) & (d.index < b)).sum()/252
        if len(x) < 3: continue
        yr = x.groupby(x.index.year).sum(); eq = (1+x).cumprod(); pf = x[x>0].sum()/-x[x<0].sum()
        out.append(dict(strategy=name, period=lab, trades_yr=round(len(x)/yrs,1), avg=f"{x.mean()*100:+.2f}%",
            win=f"{(x>0).mean()*100:.0f}%", PF=round(pf,2), t=round(x.mean()/x.std()*np.sqrt(len(x)),2),
            ret_yr=f"{(eq.iloc[-1]**(1/yrs)-1)*100:+.1f}%", maxDD=f"{(eq/eq.cummax()-1).min()*100:.0f}%", pos_yrs=f"{(yr>0).sum()}/{len(yr)}"))
    return out
rows = []; ov = []
for sym in ("SPY", "^GSPC", "^NDX", "^DJI"):
    d = get(sym); O, H, L, C = d.Open, d.High, d.Low, d.Close
    atr = (H - L).rolling(25).mean(); band = H.rolling(10).max() - 2.5*atr
    ibs = ((C - L)/(H - L)).where(H > L, 0.5)
    s1 = (C < band) & (ibs < 0.3); s2 = (C < C.shift()) & (C.shift() < C.shift(2)) & (C.shift(2) < C.shift(3))
    # RSI2 entries (bot rule) for overlap
    dd = C.diff(); au = dd.clip(lower=0).ewm(alpha=.5,adjust=False).mean(); ad = (-dd.clip(upper=0)).ewm(alpha=.5,adjust=False).mean()
    rsi_sig = ((100-100/(1+au/ad)) < 10) & (C > C.ewm(span=200,adjust=False).mean())
    for nm, sig in (("S1 ATR band + IBS", s1), ("S2 3 down closes", s2)):
        sig = sig & (d.index >= "2007-06-01")
        paper = (C.shift(-1)/C - 1 - COST)[sig].dropna()                  # close -> next close
        prac = (O.shift(-2)/O.shift(-1) - 1 - COST)[sig].dropna()         # next open -> following open
        prac2 = (C.shift(-1)/O.shift(-1) - 1 - COST)[sig].dropna()        # next open -> next close (2:45am exit)
        rows += summ(f"{nm} {sym} paper: close->next close", paper, d)
        rows += summ(f"{nm} {sym} practical: next open->open after", prac, d)
        if sym != "SPY": rows += summ(f"{nm} {sym} next open->same-day close", prac2, d)
        near = sum(rsi_sig[(rsi_sig.index >= t - pd.Timedelta(days=4)) & (rsi_sig.index <= t)].any() for t in paper.index)
        ov.append(f"{nm} {sym}: {near}/{len(paper)} signals within 4 days of an RSI(2) signal")
print(pd.DataFrame(rows).to_string(index=False)); print("\n".join(ov))
