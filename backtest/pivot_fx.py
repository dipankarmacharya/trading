"""Pivot points on FX with daily bars REBUILT from hourly data (UTC days) -> real opens. ~2y."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
def tst(t):
    pf = t[t > 0].sum() / -t[t < 0].sum(); return f"n={len(t)} avg {t.mean()*1e4:+.1f}bp win {(t>0).mean()*100:.0f}% PF {pf:.2f}"
for p, cost in (("EURUSD=X", 1.5e-4), ("JPY=X", 1.5e-4), ("GBPUSD=X", 2e-4)):
    h = yf.download(p, period="730d", interval="1h", auto_adjust=False, progress=False)
    if isinstance(h.columns, pd.MultiIndex): h.columns = h.columns.get_level_values(0)
    h.index = h.index.tz_convert("UTC")
    for start in (0, 22):        # day starting 00:00 UTC, or 22:00 UTC (broker day)
        hh = h.copy(); hh.index = hh.index + pd.Timedelta(hours=24 - start if start else 0)
        d = hh.resample("D").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
        d = d[d.index.weekday < 5]
        P = (d.High + d.Low + d.Close).shift() / 3; R = 2 * P - d.Low.shift(); S = 2 * P - d.High.shift(); O, H, L, C = d.Open, d.High, d.Low, d.Close
        lg = O > P
        r = pd.Series(np.where(lg, np.where(H >= R, R / O - 1, C / O - 1), np.where(L <= S, O / S - 1, O / C - 1)), d.index) - cost
        r = r[(R > O) & (S < O)].dropna()
        print(f"  {p:9s} day starts {start:02d}:00 UTC: {tst(r)}  (note: TP hit assumed if the day's range reached it, any order)")
d = yf.download("EURUSD=X", period="1mo", auto_adjust=False, progress=False)
if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
print("\nYahoo daily EURUSD sample (look at Open vs previous Close):"); print(d[["Open", "High", "Low", "Close"]].tail(6).round(5).to_string())
