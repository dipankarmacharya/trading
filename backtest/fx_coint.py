"""Landi & Lemishko (SSRN 5068086): cointegration FX pairs trading, walk-forward. 7 USD crosses as X/USD, log prices.
Every 21 days: on the past 257 days run Engle-Granger (OLS + ADF t-stat on residuals, no lags) for all 21 pairs; trade
pairs with t < crit. Spread = log y - b log x; z vs training mean/std. Entry |z|>1 (long spread if z<-1). Exit A: hold while |z|>1;
exit B: hold until z crosses 0 (or window ends). Equal weight across open pairs. Cost 1.5bp per leg per change."""
import warnings, itertools; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
T = {"EUR": ("EURUSD=X", 0), "GBP": ("GBPUSD=X", 0), "JPY": ("JPY=X", 1), "CHF": ("CHF=X", 1), "CAD": ("CAD=X", 1), "AUD": ("AUDUSD=X", 0), "NZD": ("NZDUSD=X", 0)}
px = {}
for k, (t, inv) in T.items():
    d = yf.download(t, start="2006-01-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    c = d.Close.dropna(); c.index = pd.DatetimeIndex(c.index).tz_localize(None); px[k] = 1 / c if inv else c
P = np.log(pd.DataFrame(px).dropna()); R = P.diff().fillna(0); n = len(P)
def eg(y, x):
    X = np.c_[np.ones(len(x)), x]; a, b = np.linalg.lstsq(X, y, rcond=None)[0]; e = y - a - b * x
    de, el = np.diff(e), e[:-1]; g = (el @ de) / (el @ el); res = de - g * el
    se = np.sqrt((res @ res) / (len(de) - 1) / (el @ el)); return g / se, b, e
def run(crit=-3.34, entry=1.0, mode="A", cost=1.5e-4, train=257, test=21):
    daily = np.zeros(n); i = train; trades = 0
    while i < n - 1:
        tr = P.iloc[i - train:i]; te_idx = range(i, min(i + test, n - 1)); pos_list = []
        for a, b_ in itertools.combinations(P.columns, 2):
            t, beta, e = eg(tr[a].values, tr[b_].values)
            if t > crit: continue
            mu, sd = e.mean(), e.std(); pos = 0; prev = 0; pnl = np.zeros(n)
            for j in te_idx:                                   # signal at close j, earns return j+1
                z = (P[a].iloc[j] - beta * P[b_].iloc[j] - mu) / sd
                if mode == "A": pos = -np.sign(z) if abs(z) > entry else 0
                else:
                    if pos == 0 and abs(z) > entry: pos = -np.sign(z)
                    elif pos != 0 and np.sign(z) == pos: pos = 0      # z crossed 0
                gross = pos * (R[a].iloc[j + 1] - beta * R[b_].iloc[j + 1]) / (1 + abs(beta))
                pnl[j + 1] = gross - abs(pos - prev) * cost * 2 / 1; trades += abs(pos - prev) > 0; prev = pos
            pnl[min(i + test, n - 1)] -= abs(prev) * cost * 2      # flat at window end
            pos_list.append(pnl)
        if pos_list: daily += np.mean(pos_list, axis=0)          # equal weight across selected pairs
        i += test
    return pd.Series(daily, P.index), trades
def S(x): return x.mean() / x.std() * np.sqrt(252) if x.std() > 0 else 0
for mode in ("A", "B"):
    for entry in (1.0, 1.5, 2.0):
        for cost in (0, 1.5e-4):
            x, ntr = run(entry=entry, mode=mode, cost=cost)
            a, b = x[(x.index >= "2008") & (x.index < "2022")], x[x.index >= "2022"]
            e = (1 + x[x.index >= "2008"]).cumprod()
            print(f"  exit {mode} entry |z|>{entry} cost {cost*1e4:.1f}bp/leg: Sharpe 08-21 {S(a):+.2f} | 22-now {S(b):+.2f} | "
                  f"ret/yr {x[x.index>='2008'].mean()*25200:+.1f}% vol {x[x.index>='2008'].std()*np.sqrt(252)*100:.1f}% | trades/yr {ntr/((n-257)/252):.0f}")
