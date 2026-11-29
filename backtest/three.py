"""1) Month-end FX rebalancing flows  2) DAX overnight drift  3) Gold (GLD) calendar effects."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250); pd.set_option("display.max_rows", 300)
def dl(t, start="2003-01-01"):
    d = yf.download(t, start=start, auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d.dropna(subset=["Close"])
def st(r, lab=""):
    """r: Series of per-trade returns indexed by date."""
    out = {}
    for a, b, p in (("2000", "2022", "pre22"), ("2022", "2100", "22on")):
        x = r[(r.index >= a) & (r.index < b)]
        if len(x) < 10: continue
        yrs = max((x.index[-1] - x.index[0]).days / 365.25, 1); eq = (1 + x).cumprod(); y = x.groupby(x.index.year).sum()
        pf = x[x > 0].sum() / -x[x < 0].sum() if (x < 0).any() else 99
        out.update({f"n|{p}": len(x), f"bp|{p}": round(x.mean() * 1e4, 1), f"t|{p}": round(x.mean() / x.std() * np.sqrt(len(x)), 2),
                    f"PF|{p}": round(pf, 2), f"ret/yr|{p}": round((eq.iloc[-1] ** (1 / yrs) - 1) * 100, 1),
                    f"DD|{p}": round((eq / eq.cummax() - 1).min() * 100, 1), f"+yrs|{p}": f"{(y > 0).sum()}/{len(y)}"})
    return {"test": lab, **out}

# ---------------------------------------------------------------- 1) month-end FX
print("=== 1) MONTH-END FX REBALANCING ===")
FX = {"EURUSD": ("EURUSD=X", 1), "GBPUSD": ("GBPUSD=X", 1), "AUDUSD": ("AUDUSD=X", 1),
      "USDJPY": ("JPY=X", -1), "USDCHF": ("CHF=X", -1), "USDCAD": ("CAD=X", -1)}   # sign: +1 if pair rises when USD falls
fx = {k: dl(v[0])["Close"] for k, v in FX.items()}
spx = dl("^GSPC")["Close"]; stoxx = dl("^STOXX50E")["Close"]; eur = fx["EURUSD"]
rows = []
for k_days in (2, 3, 4, 5):
    for sig_name in ("US equity MTD", "US minus Europe(USD) MTD"):
        trades = {p: [] for p in FX}
        for p, (t, usdsign) in FX.items():
            s = fx[p][fx[p] > 0]; s = s[s.pct_change().abs().fillna(0) < .1]
            idx = s.index; ym = idx.to_period("M")
            for m in ym.unique():
                days = idx[ym == m]
                if len(days) < 12: continue
                e_day, x_day = days[-1 - k_days], days[-1]
                prev_end = idx[idx < days[0]]
                if len(prev_end) == 0: continue
                p0 = prev_end[-1]
                us = spx.asof(e_day) / spx.asof(p0) - 1
                if sig_name.startswith("US minus"):
                    eu = (stoxx.asof(e_day) * eur.asof(e_day)) / (stoxx.asof(p0) * eur.asof(p0)) - 1; sig = us - eu
                else: sig = us
                # hypothesis (Melvin & Prins 2015): US equities outperformed -> foreign hedgers sell USD into month-end
                usd_dir = -np.sign(sig)                       # -1 = short USD
                pair_dir = -usd_dir * usdsign                 # long pair if short USD and pair rises when USD falls
                r = pair_dir * (s.loc[x_day] / s.loc[e_day] - 1) - 2e-4
                trades[p].append((x_day, r))
        allr = pd.concat([pd.Series(dict(v)) for v in trades.values()], axis=1).mean(axis=1).sort_index()   # basket, equal weight
        rows.append(st(allr, f"basket k={k_days} {sig_name}"))
        if k_days == 3 and sig_name == "US equity MTD":
            for p in FX: rows.append(st(pd.Series(dict(trades[p])).sort_index(), f"  {p} k=3 US MTD"))
print(pd.DataFrame(rows).to_string(index=False))

# ---------------------------------------------------------------- 2) DAX overnight
print("\n=== 2) DAX OVERNIGHT (cash close -> next cash open), 4bp cost ===")
d = dl("^GDAXI", "2005-01-01"); d = d[(d.Open > 0) & (d.High > d.Low)]
print("share of days with Open == previous Close (fake opens):", round((d.Open == d.Close.shift()).mean(), 3))
on = (d.Open / d.Close.shift() - 1).dropna(); intr = (d.Close / d.Open - 1)
sma = d.Close.rolling(200).mean().shift(1)
rows = [st(on - 4e-4, "overnight every night"), st(intr - 4e-4, "intraday (open->close) every day"),
        st((on - 4e-4)[(d.Close.shift() > sma).reindex(on.index).fillna(False)], "overnight, only above 200d SMA"),
        st((on - 4e-4)[(d.Close.shift() < sma).reindex(on.index).fillna(False)], "overnight, only below 200d SMA")]
prevret = d.Close.pct_change().shift(1).reindex(on.index)
rows.append(st((on - 4e-4)[prevret < 0], "overnight after a down day"))
rows.append(st((on - 4e-4)[prevret > 0], "overnight after an up day"))
for wd, n in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri"]):
    rows.append(st((on - 4e-4)[on.index.dayofweek == wd], f"overnight into {n} open"))
print(pd.DataFrame(rows).to_string(index=False))
print("gross overnight bp/day:", round(on.mean() * 1e4, 2), "| gross intraday bp/day:", round(intr.mean() * 1e4, 2))

# ---------------------------------------------------------------- 3) Gold calendar (GLD)
print("\n=== 3) GOLD (GLD) CALENDAR, 3bp cost ===")
g = dl("GLD", "2005-01-01"); c = g.Close; r1 = c.pct_change().dropna()
idx = c.index; ym = idx.to_period("M"); s = pd.Series(1, index=idx)
from_end = s[::-1].groupby(ym[::-1]).cumsum()[::-1]; from_start = s.groupby(ym).cumsum()
rows = []
for en in (1, 2, 3, 4, 5):
    for ex in (1, 2, 3, 4, 5):
        tr = []
        for i in range(len(idx) - 10):
            if from_end.iloc[i] != en + 1: continue          # enter at close of the (en+1)-th last day
            j = i + 1
            while j < len(idx) and not (ym[j] != ym[i] and from_start.iloc[j] == ex): j += 1
            if j >= len(idx): break
            tr.append((idx[j], c.iloc[j] / c.iloc[i] - 1 - 3e-4))
        rows.append(st(pd.Series(dict(tr)), f"ToM enter {en}d before, exit day {ex}"))
for wd, n in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri"]):
    rows.append(st(r1[r1.index.dayofweek == wd] - 3e-4, f"hold {n} (close->close)"))
gon = (g.Open / c.shift() - 1).dropna(); gin = (c / g.Open - 1)
rows.append(st(gon - 3e-4, "GLD overnight (US close->US open)")); rows.append(st(gin - 3e-4, "GLD US day session"))
bh = r1.copy(); rows.append(st(bh, "buy & hold daily (no cost)"))
print(pd.DataFrame(rows).to_string(index=False))
