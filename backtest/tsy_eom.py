"""End-of-month Treasury returns (Hartley & Schwarz 2019). Buy close of day T-t, sell close of last day T."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250)
COST = 2e-4
def dl(t):
    d = yf.download(t, start="2002-08-01", auto_adjust=True, progress=False)["Close"]
    s = (d.iloc[:, 0] if isinstance(d, pd.DataFrame) else d).dropna(); s.index = pd.DatetimeIndex(s.index).tz_localize(None); return s
spx = dl("^GSPC")
for t in ("IEF", "TLT", "ZN=F", "ZB=F"):
    c = dl(t); r = c.pct_change().dropna(); idx = r.index; ym = idx.to_period("M"); one = pd.Series(1, index=idx)
    fe = one[::-1].groupby(ym[::-1]).cumsum()[::-1]   # 1 = last trading day of month
    print(f"\n=== {t} {idx[0].date()}..{idx[-1].date()} | all-days mean {r.mean()*1e4:+.2f}bp/day ===")
    for tdays in (1, 2, 3, 4, 5):
        win = fe <= tdays
        per = r[win].groupby(ym[win]).apply(lambda x: (1 + x).prod() - 1) - COST
        per.index = per.index.to_timestamp("M")
        line = f"last {tdays}d:"
        for a, b, lab in (("2002", "2019", "2002-18 (paper era)"), ("2019", "2100", "2019-now (out of sample)"), ("2022", "2100", "2022-now")):
            x = per[(per.index >= a) & (per.index < b)]
            if len(x) < 12: continue
            other = r[~win & (idx >= a) & (idx < b)].mean() * tdays
            sh = x.mean() / x.std() * np.sqrt(12); pf = x[x > 0].sum() / -x[x < 0].sum()
            y = x.groupby(x.index.year).sum()
            line += (f" | {lab}: {x.mean()*1e4:+.1f}bp/mo (other days same length {other*1e4:+.1f}) "
                     f"t={x.mean()/x.std()*np.sqrt(len(x)):+.2f} Sharpe {sh:.2f} PF {pf:.2f} +yrs {(y>0).sum()}/{len(y)} win {(x>0).mean()*100:.0f}%")
        print(line)
    # placebo: 3-day windows ending k days before month end
    win3 = (fe <= 3)
    pl = []
    for shift in range(3, 18):
        w = (fe > shift) & (fe <= shift + 3)
        pl.append(r[w & (idx >= "2019")].mean() * 3e4)
    print(f"  2019-now placebo 3-day windows elsewhere in month: mean {np.mean(pl):+.1f}bp, max {np.max(pl):+.1f}bp; real last-3d {r[win3 & (idx >= '2019')].mean()*3e4:+.1f}bp")
    # correlation of the last-3-day trade with the S&P over the same days, and in bad equity months
    per = r[win3].groupby(ym[win3]).apply(lambda x: (1 + x).prod() - 1)
    spm = spx.pct_change().reindex(idx).fillna(0)
    spw = spm[win3].groupby(ym[win3]).apply(lambda x: (1 + x).prod() - 1)
    sp_month = spx.resample("ME").last().pct_change(); sp_month.index = sp_month.index.to_period("M")
    j = pd.concat([per.rename("tsy"), spw.rename("spx_same_days"), sp_month.rename("spx_month")], axis=1).dropna()
    print(f"  corr with S&P same days {j.tsy.corr(j.spx_same_days):+.2f} | avg tsy trade in the worst 10% S&P months "
          f"{j.tsy[j.spx_month < j.spx_month.quantile(.1)].mean()*1e4:+.1f}bp vs all {j.tsy.mean()*1e4:+.1f}bp")
