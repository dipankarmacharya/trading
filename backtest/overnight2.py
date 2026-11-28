import numpy as np, pandas as pd, yfinance as yf
COST = 0.0003
def get(s):
    d = yf.download(s, start="2006-01-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d[["Open","High","Low","Close"]].dropna()
for sym in ("^GSPC", "^NDX"):
    d = get(sym); O, H, L, C = d.Open, d.High, d.Low, d.Close
    ibs = ((C - L)/(H - L)).where(H > L, 0.5)
    band = H.rolling(10).max() - 2.5*(H - L).rolling(25).mean()
    sig = (C < band) & (ibs < 0.3) & (d.index >= "2008-01-01")
    r = (O.shift(-2)/O.shift(-1) - 1 - COST)[sig].dropna()
    print(f"\n{sym} last data {d.index[-1].date()}")
    y = r.groupby(r.index.year).agg(trades="count", total=lambda x: round(x.sum()*100,1), win=lambda x: round((x>0).mean()*100),
                                     pf=lambda x: round(x[x>0].sum()/max(-x[x<0].sum(),1e-9),2))
    print(y.loc[2018:].to_string())
    last = r[r.index >= d.index[-1] - pd.Timedelta(days=365)]
    print(f"last 12 months: {len(last)} trades, total {last.sum()*100:+.1f}%, win {(last>0).mean()*100:.0f}%")
    print("last 8 signals:", [(str(t.date()), f"{v*100:+.2f}%") for t, v in r.tail(8).items()])
    print("buy&hold per year same period:", {k: round(v*100,1) for k, v in C.resample('YE').last().pct_change().loc['2018':].items().__iter__() and {i.year: x for i, x in C.resample('YE').last().pct_change().loc['2018':].items()}.items()})
