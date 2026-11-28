"""Daily trend-following test across FX, commodities and crypto (Yahoo data, up to today).
Signal on the daily close, position held from the next day (LAG=1). Costs: spread per trade + swap per day held."""
import pandas as pd, numpy as np, yfinance as yf
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 50)
# symbol: (MT5-ish name, long_only, spread per round trip, swap %/yr while holding)
M = {"BTC-USD": ("BTCUSD", False, 0.0010, 10), "ETH-USD": ("ETHUSD", False, 0.0015, 10),
     "GC=F": ("XAUUSD", False, 0.0003, 3), "SI=F": ("XAGUSD", False, 0.0006, 3), "CL=F": ("USOIL", False, 0.0008, 3),
     "EURUSD=X": ("EURUSD", False, 0.0001, 2), "GBPUSD=X": ("GBPUSD", False, 0.00015, 2), "USDJPY=X": ("USDJPY", False, 0.00015, 2),
     "AUDUSD=X": ("AUDUSD", False, 0.00015, 2), "USDCAD=X": ("USDCAD", False, 0.0002, 2), "USDCHF=X": ("USDCHF", False, 0.0002, 2),
     "NZDUSD=X": ("NZDUSD", False, 0.0002, 2)}
def get(s):
    d = yf.download(s, start="2004-01-01", auto_adjust=True, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    c = d["Close"].dropna(); c.index = pd.DatetimeIndex(c.index).tz_localize(None)
    r = c.pct_change(); c = c[(r.abs() < 0.25) | r.isna()]          # drop obvious bad ticks
    return c
def rules(c):
    out = {}
    for n in (50, 100, 200): out[f"above SMA{n}"] = np.sign(c - c.rolling(n).mean())
    for f, s in ((20, 100), (50, 200)): out[f"SMA{f}/{s} cross"] = np.sign(c.rolling(f).mean() - c.rolling(s).mean())
    for n, x in ((20, 10), (55, 20)):                                 # Donchian (turtle) breakout
        hi, lo = c.rolling(n).max().shift(1), c.rolling(n).min().shift(1)
        xh, xl = c.rolling(x).max().shift(1), c.rolling(x).min().shift(1)
        p = pd.Series(np.nan, index=c.index); cur = 0
        for t in range(len(c)):
            v = c.iloc[t]
            if v > hi.iloc[t]: cur = 1
            elif v < lo.iloc[t]: cur = -1
            elif cur == 1 and v < xl.iloc[t]: cur = 0
            elif cur == -1 and v > xh.iloc[t]: cur = 0
            p.iloc[t] = cur
        out[f"Donchian {n}/{x}"] = p
    for m in (3, 6, 12): out[f"{m}m momentum"] = np.sign(c / c.shift(21 * m) - 1)
    return out
def run(c, pos, long_only, spread, swap, lag=1):
    if long_only: pos = pos.clip(lower=0)
    pos = pos.shift(lag).fillna(0)
    r = c.pct_change().fillna(0)
    days = c.index.to_series().diff().dt.days.fillna(1)
    net = pos * r - pos.diff().abs().fillna(0) * spread / 2 - pos.abs() * swap / 100 * days / 365
    return net, (pos.diff().abs() > 0).sum()
def st(net, a, b):
    x = net[(net.index >= a) & (net.index < b)]
    if len(x) < 100: return np.nan, np.nan, np.nan
    yrs = (x.index[-1] - x.index[0]).days / 365.25; ann = len(x) / yrs
    sh = x.mean() / x.std() * np.sqrt(ann); eq = (1 + x).cumprod()
    return round(sh, 2), round((eq.iloc[-1] ** (1 / yrs) - 1) * 100, 1), round((eq / eq.cummax() - 1).min() * 100)
data = {s: get(s) for s in M}
for s, c in data.items(): print(f"{M[s][0]:8s} {c.index[0].date()} -> {c.index[-1].date()}")
rows, books = [], {}
for s, (name, lo, sp, sw) in M.items():
    c = data[s]; first = c.index[0]
    start = str(max(first + pd.Timedelta(days=400), pd.Timestamp("2005-01-01")).date())
    bh = c.pct_change().fillna(0) - sw / 100 / 365 * c.index.to_series().diff().dt.days.fillna(1)
    nets = {}
    for rn, p in rules(c).items():
        net, n = run(c, p, lo, sp, sw); nets[rn] = net
        yrs = (c.index[-1] - pd.Timestamp(start)).days / 365.25
        rows.append(dict(mkt=name, rule=rn, **{"Sharpe to 2021": st(net, start, "2022-01-01")[0],
                    "Sharpe 2022-now": st(net, "2022-01-01", "2100")[0],
                    "ret/yr all": st(net, start, "2100")[1], "maxDD all": st(net, start, "2100")[2],
                    "trades/yr": round(n / ((c.index[-1]-first).days/365.25), 1)}))
        # robustness: one extra day late
        rows[-1]["Sharpe all, 1 day late"] = st(run(c, p, lo, sp, sw, lag=2)[0], start, "2100")[0]
    avg = pd.DataFrame(nets).mean(axis=1); books[name] = avg
    rows.append(dict(mkt=name, rule="== AVERAGE OF ALL RULES", **{"Sharpe to 2021": st(avg, start, "2022-01-01")[0],
                "Sharpe 2022-now": st(avg, "2022-01-01", "2100")[0], "ret/yr all": st(avg, start, "2100")[1],
                "maxDD all": st(avg, start, "2100")[2]}))
    rows.append(dict(mkt=name, rule="   buy & hold", **{"Sharpe to 2021": st(bh, start, "2022-01-01")[0],
                "Sharpe 2022-now": st(bh, "2022-01-01", "2100")[0], "ret/yr all": st(bh, start, "2100")[1],
                "maxDD all": st(bh, start, "2100")[2]}))
T = pd.DataFrame(rows); print(T.to_string(index=False))
# Long-only versions for crypto and gold (no shorting)
print("\nLONG-ONLY (no shorts):")
for s in ("BTC-USD", "ETH-USD", "GC=F"):
    name, lo, sp, sw = M[s]; c = data[s]; start = str((c.index[0] + pd.Timedelta(days=400)).date())
    for rn, p in rules(c).items():
        net, n = run(c, p, True, sp, sw)
        print(f"{name:7s} {rn:16s} to2021 {st(net,start,'2022-01-01')[0]:>5}  2022-now {st(net,'2022-01-01','2100')[0]:>5}  ret/yr {st(net,start,'2100')[1]:>6}  maxDD {st(net,start,'2100')[2]:>5}")
# Portfolio: each market's rule-average scaled to equal volatility (10%/yr each), then averaged
B = pd.DataFrame(books)
def port(cols):
    x = B[cols].copy()
    vol = x.rolling(252, min_periods=126).std().shift(1) * np.sqrt(252)
    x = (x * (0.10 / vol)).clip(-0.2, 0.2).mean(axis=1).dropna()
    x = x[x.index >= "2006-01-01"]
    return x
fx = [M[s][0] for s in M if s.endswith("=X")]; com = ["XAUUSD", "XAGUSD", "USOIL"]
for nm, cols in (("FX only", fx), ("FX + metals + oil", fx + com), ("Everything incl crypto", list(B.columns))):
    x = port(cols); yr = x.groupby(x.index.year).sum()
    print(f"\nPORTFOLIO {nm}: Sharpe to2021 {st(x,'2006','2022-01-01')[0]}, 2022-now {st(x,'2022-01-01','2100')[0]}, "
          f"ret/yr {st(x,'2006','2100')[1]}%, maxDD {st(x,'2006','2100')[2]}%, +years {(yr>0).sum()}/{len(yr)}")
    print("  per year %:", (yr * 100).round(1).to_dict())
