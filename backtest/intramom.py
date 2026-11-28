"""Intraday time-series momentum (Gao et al. 2018 / Jin et al. 2019): first-hour return -> last-hour return.
Yahoo 1h bars, ~2 years. First = prev close -> close of first bar (incl. overnight gap); last = close of
second-to-last bar -> day close."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
COST = {"^GDAXI": 4e-4, "^GSPC": 3e-4, "^NDX": 3e-4, "GC=F": 3e-4, "^N225": 6e-4}
for sym, c in COST.items():
    d = yf.download(sym, period="730d", interval="1h", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d.dropna(subset=["Close"]); day = d.index.date
    g = d.groupby(day)
    rows = []
    prev_close = None
    for dt, x in g:
        if len(x) < 5: prev_close = x.Close.iloc[-1]; continue
        if prev_close is not None:
            first = x.Close.iloc[0] / prev_close - 1
            first_noov = x.Close.iloc[0] / x.Open.iloc[0] - 1
            last = x.Close.iloc[-1] / x.Close.iloc[-2] - 1
            mid = x.Close.iloc[-2] / x.Close.iloc[0] - 1
            rows.append((dt, first, first_noov, mid, last, x.index[0].strftime("%H:%M"), x.index[-1].strftime("%H:%M")))
        prev_close = x.Close.iloc[-1]
    t = pd.DataFrame(rows, columns=["d", "first", "first_noov", "mid", "last", "t0", "tL"]).set_index("d")
    t.index = pd.to_datetime(t.index)
    print(f"\n{sym}: {len(t)} days {t.index[0].date()}..{t.index[-1].date()} | first bar {t.t0.mode()[0]} last bar {t.tL.mode()[0]} (exchange time)")
    for f in ("first", "first_noov", "mid"):
        b = np.polyfit(t[f], t["last"], 1)[0]; r = np.corrcoef(t[f], t["last"])[0, 1]
        tstat = r * np.sqrt((len(t) - 2) / (1 - r * r))
        s = np.sign(t[f]) * t["last"] - c
        h = len(s) // 2
        print(f"  {f:10s}-> last: corr {r:+.3f} t={tstat:+.2f} | strategy avg {s.mean()*1e4:+.1f}bp/day after costs, "
              f"win {(s>0).mean()*100:.0f}%, 1st half {s.iloc[:h].mean()*1e4:+.1f}bp 2nd half {s.iloc[h:].mean()*1e4:+.1f}bp, "
              f"total {s.sum()*100:+.1f}% | avg |last| {t['last'].abs().mean()*1e4:.0f}bp")
    big = t["first"].abs() > t["first"].abs().quantile(.75)
    s = (np.sign(t["first"]) * t["last"] - c)[big]
    print(f"  only big first moves (top 25%): {big.sum()} days, avg {s.mean()*1e4:+.1f}bp, total {s.sum()*100:+.1f}%")
