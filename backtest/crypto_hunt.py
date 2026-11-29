"""Crypto hunt: (A) breakout trend vs SMA50, (B) short-term mean reversion, (C) short-term momentum, (D) ETH/BTC rotation,
(E) volatility-targeted trend, (F) BTC hour-of-day returns (hourly, ~2y). Daily close entries act next day (lag 1). Costs per switch."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250)
def daily(t):
    d = yf.download(t, period="max", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d.dropna(subset=["Close"])
COST = {"BTC-USD": 1e-3, "ETH-USD": 1.5e-3, "SOL-USD": 2e-3}
D = {t: daily(t) for t in COST}
def run_pos(c, pos, cost):
    pos = pos.astype(float).shift(1).fillna(0); r = c.pct_change().fillna(0)
    return pos * r - pos.diff().abs().fillna(0) * cost
def stats(x, a, b):
    x = x[(x.index >= a) & (x.index < b)]
    if len(x) < 200: return "n/a"
    e = (1 + x).cumprod(); sh = x.mean() / x.std() * np.sqrt(365) if x.std() > 0 else 0
    return f"Sharpe {sh:5.2f} ret {((e.iloc[-1])**(365/len(x))-1)*100:5.0f}%/yr DD {(e/e.cummax()-1).min()*100:4.0f}%"
def show(lab, x):
    print(f"  {lab:46s} | to-2021: {stats(x,'2015','2022')} | 2022-now: {stats(x,'2022','2100')}")
def trades(c, entry, hold=None, exit_fn=None, cost=1e-3, stop=.1):
    """event strategy: enter next open~close proxy (use next close), exit after `hold` days or exit_fn; returns per-trade list"""
    v = c.values; out = []; i = 200
    while i < len(v) - 2:
        if not entry[i]: i += 1; continue
        e = v[i + 1]; j = i + 1
        while j < len(v) - 1:
            if v[j] <= e * (1 - stop): break
            if (hold and j - (i + 1) >= hold) or (exit_fn and exit_fn(j)): break
            j += 1
        out.append((c.index[i], v[j] / e - 1 - cost)); i = j
    return pd.Series(dict(out), dtype=float)
def tstats(t, a, b):
    x = t[(t.index >= a) & (t.index < b)]
    if len(x) < 8: return f"n={len(x)}"
    pf = x[x > 0].sum() / -x[x < 0].sum() if (x < 0).any() else 99
    return f"n={len(x):3d} avg {x.mean()*100:+.2f}% win {(x>0).mean()*100:.0f}% PF {pf:.2f}"

for t, d in D.items():
    c, cost = d.Close, COST[t]
    print(f"\n==================== {t} ====================")
    print("(A) trend variants")
    sma50 = run_pos(c, c > c.rolling(50).mean(), cost); show("SMA50 (live rule)", sma50); show("buy & hold", c.pct_change().fillna(0))
    for n in (20, 55):
        hi, lo = c.rolling(n).max(), c.rolling(n // 2).min(); pos = pd.Series(np.nan, index=c.index)
        pos[c >= hi] = 1; pos[c <= lo] = 0; pos = pos.ffill().fillna(0)
        x = run_pos(c, pos, cost); show(f"Donchian {n}/{n//2} breakout", x)
        print(f"      corr with SMA50 (2022+): {pd.concat([x, sma50], axis=1)[x.index >= '2022'].corr().iloc[0,1]:.2f}")
    for a_, b_ in ((20, 100), (10, 50)):
        show(f"SMA{a_} > SMA{b_} cross", run_pos(c, c.rolling(a_).mean() > c.rolling(b_).mean(), cost))
    vol = c.pct_change().rolling(30).std() * np.sqrt(365); w = (0.6 / vol).clip(upper=1.0)        # (E) vol target 60%/yr
    show("(E) SMA50 + vol target 60% (size 0-100%)", run_pos(c, (c > c.rolling(50).mean()) * w, cost))
    print("(B) short-term mean reversion (above 200d SMA), exits next days")
    tr = (c > c.rolling(200).mean()).values; r = c.pct_change()
    for lab, sig in (("RSI2<10", None), ("3 down days", ((r < 0) & (r.shift() < 0) & (r.shift(2) < 0)).values),
                     ("day < -7%", (r < -.07).values)):
        if sig is None:
            dd = c.diff(); au = dd.clip(lower=0).ewm(alpha=.5, adjust=False).mean(); ad = (-dd.clip(upper=0)).ewm(alpha=.5, adjust=False).mean()
            sig = ((100 - 100 / (1 + au / ad)) < 10).values
        for hold in (3, 7):
            t_ = trades(c, sig & tr, hold=hold, cost=cost)
            print(f"  {lab:12s} hold {hold}d: to-2021 {tstats(t_,'2015','2022')} | 2022-now {tstats(t_,'2022','2100')}")
    print("(C) short-term momentum: close at N-day high -> hold")
    for n in (10, 20):
        sig = (c >= c.rolling(n).max()).values
        for hold in (5, 10):
            t_ = trades(c, sig, hold=hold, cost=cost)
            print(f"  {n}d high hold {hold}d: to-2021 {tstats(t_,'2015','2022')} | 2022-now {tstats(t_,'2022','2100')}")

print("\n==================== (D) ETH/BTC rotation within the crypto slot ====================")
b, e = D["BTC-USD"].Close, D["ETH-USD"].Close; idx = b.index.intersection(e.index); b, e = b[idx], e[idx]; ratio = e / b
rb, re_ = b.pct_change().fillna(0), e.pct_change().fillna(0)
in_b, in_e = (b > b.rolling(50).mean()), (e > e.rolling(50).mean())
eth_strong = ratio > ratio.rolling(50).mean()
base = 0.5 * run_pos(b, in_b, 1e-3) + 0.5 * run_pos(e, in_e, 1.5e-3)                      # the live 50/50
pick_e = (eth_strong & in_e); pick_b = (~eth_strong & in_b)
rot = run_pos(e, pick_e, 1.5e-3) + run_pos(b, pick_b, 1e-3)
show("live: BTC+ETH trend 50/50", base); show("rotation: hold the stronger coin (if in trend)", rot)

print("\n==================== (F) BTC hour-of-day (UTC), hourly ~2y ====================")
h = yf.download("BTC-USD", period="730d", interval="1h", auto_adjust=False, progress=False)
if isinstance(h.columns, pd.MultiIndex): h.columns = h.columns.get_level_values(0)
hr = h.Close.pct_change().dropna(); hr.index = hr.index.tz_convert("UTC"); half = hr.index[len(hr) // 2]
tab = pd.DataFrame({"1st year": hr[hr.index < half].groupby(hr[hr.index < half].index.hour).mean() * 1e4,
                    "2nd year": hr[hr.index >= half].groupby(hr[hr.index >= half].index.hour).mean() * 1e4})
tab["t (all)"] = hr.groupby(hr.index.hour).apply(lambda x: x.mean() / x.std() * np.sqrt(len(x)))
print(tab.round(1).to_string())
print("hours positive in BOTH years with t>2:", list(tab[(tab['1st year'] > 0) & (tab['2nd year'] > 0) & (tab['t (all)'] > 2)].index))
