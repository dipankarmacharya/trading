import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
M = {"US500": ("^GSPC", 3e-4), "NAS100": ("^NDX", 3e-4), "GER40": ("^GDAXI", 4e-4), "XAUUSD": ("GC=F", 3e-4),
     "USDJPY": ("JPY=X", 1.5e-4), "EURUSD": ("EURUSD=X", 1.5e-4), "BTCUSD": ("BTC-USD", 1e-3)}
def S(x): return x.mean() / x.std() * np.sqrt(252) if x.std() > 0 else 0
for k, (t, cost) in M.items():
    d = yf.download(t, start="2005-01-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    c = d.Close.dropna(); c.index = pd.DatetimeIndex(c.index).tz_localize(None); r = c.pct_change().fillna(0)
    up = (c.ewm(span=9, adjust=False).mean() > c.ewm(span=21, adjust=False).mean())
    out = []
    for lab, pos in (("long only", up.astype(float)), ("long+short", up.astype(float) * 2 - 1), ("buy & hold", pd.Series(1.0, c.index))):
        p = pos.shift(1).fillna(0); x = p * r - p.diff().abs().fillna(0) * cost / 2
        a, b = x[(x.index >= "2008") & (x.index < "2022")], x[x.index >= "2022"]
        out.append(f"{lab}: {S(a):+.2f}/{S(b):+.2f}")
    print(f"{k:7s} Sharpe 08-21/22-now | " + " | ".join(out) + f" | switches/yr {up.astype(int).diff().abs().sum()/ (len(c)/252):.0f}")
