"""Deep check of Connors RSI(2) pullback on individual US MEGA-CAPS (already big in 2006 -> little survivorship bias).
Realistic: ONE position at a time (the lowest-RSI signal of the day), CFD cost 0.2% round trip + overnight financing
0.025%/day. Variants for robustness. Compare with random entries (same stocks, same exit)."""
import numpy as np, pandas as pd, yfinance as yf, warnings
warnings.filterwarnings("ignore")
MEGA = "AAPL MSFT AMZN GOOGL META NVDA TSLA NFLX AMD INTC CSCO ORCL IBM QCOM TXN ADBE CRM JPM BAC C GS MS WFC V MA AXP KO PEP MCD WMT COST HD NKE DIS PG JNJ PFE MRK ABT UNH XOM CVX BA CAT GE MMM T VZ".split()
x = yf.download(MEGA, start="2005-01-01", progress=False, auto_adjust=True, group_by="ticker")
D = {s: x[s].dropna() for s in MEGA if s in x.columns.get_level_values(0) and len(x[s].dropna()) > 500}
print("mega caps:", len(D), flush=True)
def rsi(c, n):
    dl = c.diff(); up = dl.clip(lower=0).ewm(alpha=1/n, adjust=False).mean(); dn = (-dl.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)
C = pd.DataFrame({s: d.Close for s, d in D.items()}); Lw = pd.DataFrame({s: d.Low for s, d in D.items()})
def run(th=5, exit_ma=5, trend=200, maxh=10, stop=None, cost=.002, fin=.00025, one=True, random=False, rng=None):
    R2 = C.apply(lambda c: rsi(c, 2)); smaT = C.rolling(trend).mean(); smaX = C.rolling(exit_ma).mean()
    sig = (R2 < th) & (C > smaT)
    dates = C.index; trades = []; i = 252; n = len(dates)
    vals = C.values; smx = smaX.values; low = Lw.values; R2v = R2.values; sg = sig.values; cols = C.columns
    open_pos = {}   # col -> (entry_i, price)
    busy_until = {}
    while i < n - 1:
        cand = np.where(sg[i])[0]
        if random: cand = rng.choice(np.where(~np.isnan(vals[i]))[0], len(cand), replace=False) if len(cand) else cand
        if one:
            if len(cand):
                k = cand[np.argmin(R2v[i, cand])] if not random else cand[0]
                e = vals[i, k]; j = i + 1; r = None
                while j < min(n, i + maxh + 1):
                    if stop and low[j, k] <= e * (1 - stop): r = -stop; break
                    if vals[j, k] > smx[j, k]: r = vals[j, k] / e - 1; break
                    j += 1
                if r is None: j = min(n - 1, i + maxh); r = vals[j, k] / e - 1
                trades.append((dates[i], cols[k], r - cost - fin * (j - i), j - i)); i = j; continue
            i += 1
        else:
            for k in cand:
                if busy_until.get(k, -1) >= i: continue
                e = vals[i, k]; j = i + 1; r = None
                while j < min(n, i + maxh + 1):
                    if stop and low[j, k] <= e * (1 - stop): r = -stop; break
                    if vals[j, k] > smx[j, k]: r = vals[j, k] / e - 1; break
                    j += 1
                if r is None: j = min(n - 1, i + maxh); r = vals[j, k] / e - 1
                trades.append((dates[i], cols[k], r - cost - fin * (j - i), j - i)); busy_until[k] = j
            i += 1
    return pd.DataFrame(trades, columns=["t", "s", "r", "days"])
def st(t):
    x = t.r.values
    if len(x) < 20: return f"n={len(x)}"
    w, l = x[x > 0].sum(), -x[x < 0].sum()
    return f"n={len(x):5d} win {np.mean(x>0)*100:3.0f}% avg {x.mean()*100:+.2f}% PF {w/l:4.2f}"
def eq(t):
    if t.empty: return ""
    e = (1 + t.r).cumprod(); yrs = (t.t.iloc[-1] - t.t.iloc[0]).days / 365
    return f"| one-at-a-time compounding: {(e.iloc[-1]**(1/yrs)-1)*100:5.1f}%/yr, max drawdown {((e/e.cummax())-1).min()*100:5.1f}%"
mid = pd.Timestamp("2016-01-01")
def show(lab, t):
    t = t.copy(); t["t"] = pd.to_datetime(t.t).dt.tz_localize(None)
    print(f"{lab:44s} 2006-15 {st(t[t.t<mid])} | 2016-26 {st(t[t.t>=mid])} {eq(t)}", flush=True)
    return t
base = show("MAIN: RSI2<5, >SMA200, exit >SMA5, 1 at a time", run())
print("  by year (%/trade):", base.groupby(base.t.dt.year).r.mean().mul(100).round(2).to_dict())
print("  last 12 months:", st(base[base.t >= base.t.max() - pd.Timedelta(days=365)]))
show("all signals (every stock, not 1 at a time)", run(one=False))
for th in (2, 10, 15): show(f"RSI2 < {th}", run(th=th))
show("exit > SMA3", run(exit_ma=3)); show("exit > SMA10", run(exit_ma=10))
show("trend filter SMA100", run(trend=100)); show("no trend filter (SMA1)", run(trend=1))
show("with 8% stop", run(stop=.08)); show("cost 0.4% + finance 0.04%/day", run(cost=.004, fin=.0004))
rng = np.random.default_rng(0)
for k in range(3): show("  RANDOM stock on signal days (placebo)", run(random=True, rng=rng))
