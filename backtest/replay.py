"""Replay the bot's own signal code day by day on Yahoo data, 2008 to today.
Each day the bot only sees the last 500 completed bars (like the live 2-year fetch)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "signals"))
import pandas as pd, numpy as np, yfinance as yf
import signals as S

COST = 0.0003   # ~3bp round trip (spread)
def get(sym):
    d = yf.download(sym, start="2006-06-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None)
    return d[["Open","High","Low","Close"]].dropna()

def walk(d, fn, start="2008-01-01"):
    """Collect closed trades from the bot's state function."""
    out = []; idx = d.index
    for k in range(idx.searchsorted(pd.Timestamp(start)), len(idx) - 1):
        s = fn(d.iloc[max(0, k - 499):k + 1])
        st = s["state"]; side = s.get("side", 1)
        if st == "exit":
            out.append((idx[k + 1], side * (d.Open.iloc[k + 1] / s["entry"] - 1) - COST))
        elif st in ("stopped", "closed"):
            out.append((idx[k], side * (s["px"] / s["entry"] - 1) - COST))
    return pd.Series(dict(out)).sort_index() if out else pd.Series(dtype=float)

def tt(d, start="2008-01-01"):
    sma = d.Close.rolling(S.SMA_LEN).mean(); out = []
    for k in range(len(d) - 2):
        if d.index[k] < pd.Timestamp(start) or d.index[k].dayofweek != 4: continue
        if d.Close.iloc[k] < sma.iloc[k] and d.index[k+1].dayofweek == 0 and d.index[k+2].dayofweek == 1:
            out.append((d.index[k+2], d.Close.iloc[k+2] / d.Open.iloc[k+1] - 1 - COST))
    return pd.Series(dict(out))

def stats(r, a, b):
    r = r[(r.index >= a) & (r.index < b)]
    yrs = (pd.Timestamp(min(b, str(pd.Timestamp.today().date()))) - pd.Timestamp(a)).days / 365.25
    if len(r) == 0: return dict(trades=0)
    eq = (1 + r).cumprod(); dd = (eq / eq.cummax() - 1).min()
    yr = r.groupby(r.index.year).sum()
    pf = r[r > 0].sum() / -r[r < 0].sum() if (r < 0).any() else np.inf
    return {"trades/yr": round(len(r)/yrs, 1), "win%": round((r > 0).mean()*100),
            "PF": round(pf, 2), "ret/yr%": round((eq.iloc[-1] ** (1/yrs) - 1)*100, 1),
            "maxDD%": round(dd*100, 1), "+yrs": f"{(yr>0).sum()}/{len(yr)}"}

def bh(d, a, b):
    c = d.Close[(d.index >= a) & (d.index < b)]
    yrs = (c.index[-1] - c.index[0]).days / 365.25
    return round(((c.iloc[-1]/c.iloc[0]) ** (1/yrs) - 1) * 100, 1), round((c/c.cummax()-1).min()*100, 1)

P = [("2008-01-01", "2022-01-01"), ("2022-01-01", "2099-01-01"), ("2008-01-01", "2099-01-01")]
data = {s: get(s) for s in ("^GSPC", "^NDX", "^DJI")}
for s, d in data.items(): print(s, d.index[0].date(), "->", d.index[-1].date(), len(d), "bars")
tests = [("IBS", "^GSPC", S.ibs_state), ("IBS", "^NDX", S.ibs_state),
         ("Turn of Month", "^GSPC", S.tom_state),
         ("RSI2", "^GSPC", S.rsi2_state), ("RSI2", "^NDX", S.rsi2_state),
         ("Keltner", "^GSPC", S.keltner_state)]
rows = []; monthly = {}
for name, sym, fn in tests:
    r = walk(data[sym], fn); monthly[f"{name} {sym}"] = r.groupby(r.index.to_period("M")).sum()
    for a, b in P: rows.append({"strategy": name, "mkt": sym, "period": f"{a[:4]}-{'now' if b > '2030' else int(b[:4])-1}", **stats(r, a, b)})
for sym in ("^DJI", "^NDX"):
    r = tt(data[sym]); monthly[f"TT {sym}"] = r.groupby(r.index.to_period("M")).sum()
    for a, b in P: rows.append({"strategy": "Turnaround Tue", "mkt": sym, "period": f"{a[:4]}-{'now' if b > '2030' else int(b[:4])-1}", **stats(r, a, b)})
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).to_string(index=False))
for sym in ("^GSPC", "^NDX"):
    for a, b in P: print("buy & hold", sym, a[:4], "ret/yr%, maxDD%:", bh(data[sym], a, b))
m = pd.DataFrame(monthly).fillna(0)
print("\nMonthly correlation 2022-now:\n", m[m.index >= pd.Period("2022-01")].corr().round(2).to_string())
book = m.mean(axis=1)
print("\nEqual-weight book of all, per year %:", (book.groupby(book.index.year).sum()*100).round(1).to_dict())
