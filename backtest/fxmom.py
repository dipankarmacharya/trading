"""Currency momentum (Menkhoff et al. 2012 style) on 9 USD crosses, spot only (Elev8 is swap-free).
Signal at month-end close, trade at the next day's close, hold one month."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250)
# yahoo ticker, invert? (to get "currency vs USD"), round-trip cost
U = {"EUR": ("EURUSD=X", False, 1.5e-4), "GBP": ("GBPUSD=X", False, 2e-4), "AUD": ("AUDUSD=X", False, 2e-4),
     "NZD": ("NZDUSD=X", False, 3e-4), "JPY": ("JPY=X", True, 1.5e-4), "CAD": ("CAD=X", True, 2e-4),
     "CHF": ("CHF=X", True, 2e-4), "SEK": ("SEK=X", True, 5e-4), "NOK": ("NOK=X", True, 5e-4)}
px = {}
for k, (t, inv, _) in U.items():
    d = yf.download(t, start="2003-01-01", auto_adjust=False, progress=False)["Close"]
    s = (d.iloc[:, 0] if isinstance(d, pd.DataFrame) else d).dropna(); s.index = pd.DatetimeIndex(s.index).tz_localize(None)
    s = s[(s > 0)]; s = 1 / s if inv else s
    r = s.pct_change(); s = s[r.abs().fillna(0) < 0.15]          # drop bad ticks
    px[k] = s
P = pd.DataFrame(px).ffill().dropna(); print("data", P.index[0].date(), "->", P.index[-1].date(), P.shape)
cost = pd.Series({k: v[2] for k, v in U.items()})
daily = P.pct_change().fillna(0)
me = P.groupby(P.index.to_period("M")).tail(1).index          # month-end dates

def run(L=3, k=3, mode="xs", hold=1):
    """xs: long top-k / short bottom-k by L-month return. ts: long if own L-month return > 0, else short."""
    w = pd.DataFrame(0.0, index=P.index, columns=P.columns)
    for i in range(L, len(me) - 1):
        if (i - L) % hold: continue
        past = P.loc[me[i]] / P.loc[me[i - L]] - 1
        if mode == "xs":
            r = past.rank(); n = len(r)
            wt = pd.Series(0.0, index=P.columns); wt[r > n - k] = 1 / (2 * k); wt[r <= k] = -1 / (2 * k)
        else:
            wt = np.sign(past) / len(past)
        start = P.index[P.index.get_loc(me[i]) + 1]                # trade next day's close
        end = me[min(i + hold, len(me) - 1)]
        w.loc[start:end] = wt.values
    w = w.shift(1).fillna(0)                                        # weights apply from the day after entry
    turn = w.diff().abs().fillna(0)
    ret = (w * daily).sum(axis=1) - (turn * cost).sum(axis=1)
    return ret[ret.index >= P.index[0] + pd.DateOffset(months=L + 1)]

def st(r, a, b):
    x = r[(r.index >= a) & (r.index < b)]
    if len(x) < 50: return {}
    yrs = len(x) / 260; eq = (1 + x).cumprod(); m = x.groupby(x.index.to_period("M")).sum(); y = x.groupby(x.index.year).sum()
    pf = m[m > 0].sum() / -m[m < 0].sum()
    return {"ret/yr%": round((eq.iloc[-1] ** (1 / yrs) - 1) * 100, 1), "vol%": round(x.std() * np.sqrt(260) * 100, 1),
            "Sharpe": round(x.mean() / x.std() * np.sqrt(260), 2), "monthPF": round(pf, 2),
            "DD%": round((eq / eq.cummax() - 1).min() * 100, 1), "+yrs": f"{(y > 0).sum()}/{len(y)}"}
rows = []
for mode in ("xs", "ts"):
    for L in (1, 3, 6, 9, 12):
        for k in ((2, 3) if mode == "xs" else (0,)):
            for hold in (1, 3):
                r = run(L, k, mode, hold); row = {"mode": mode, "L": L, "k": k, "hold": hold}
                for a, b, lab in (("2004-01-01", "2022-01-01", "04-21"), ("2022-01-01", "2100-01-01", "22-now")):
                    row.update({f"{kk}|{lab}": v for kk, v in st(r, a, b).items()})
                rows.append(row)
g = pd.DataFrame(rows); print(g.to_string(index=False))
for mode in ("xs", "ts"):
    x = g[g["mode"] == mode]
    print(f"\n{mode}: {len(x)} settings | Sharpe>0.3 both periods: {((x['Sharpe|04-21']>.3)&(x['Sharpe|22-now']>.3)).sum()} | "
          f"positive both: {((x['ret/yr%|04-21']>0)&(x['ret/yr%|22-now']>0)).sum()} | median Sharpe {x['Sharpe|04-21'].median():.2f} -> {x['Sharpe|22-now'].median():.2f}")
best = run(3, 3, "xs", 1)
print("\nxs L3 k3 yearly %:", " ".join(f"{d}:{v*100:+.1f}" for d, v in best.groupby(best.index.year).sum().items()))
ts = run(12, 0, "ts", 1)
print("ts L12 yearly %:", " ".join(f"{d}:{v*100:+.1f}" for d, v in ts.groupby(ts.index.year).sum().items()))
