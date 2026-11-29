"""Overnight hunt: crypto turn-of-month (out of sample after Aug 2021), crypto day-of-week, crypto trend (BTC rule on other coins),
FX fixes (Gotobi USDJPY into Tokyo 9:55 fix; USD into/after London 4pm fix) on Yahoo hourly data (~2 years)."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250)
def daily(t):
    d = yf.download(t, period="max", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d.dropna(subset=["Close"])
def tstat(x): return x.mean() / x.std() * np.sqrt(len(x)) if len(x) > 2 and x.std() > 0 else np.nan

print("=== 1) CRYPTO TURN OF THE MONTH (paper sample Aug 2015-Aug 2021; out of sample Sep 2021-now) ===")
for t in ("BTC-USD", "ETH-USD", "LTC-USD", "XRP-USD", "SOL-USD"):
    d = daily(t); r = d.Close.pct_change().dropna(); ym = r.index.to_period("M"); dom = r.index.day
    dim = r.index.days_in_month
    for lastk, firstn in ((1, 3), (2, 3), (3, 4)):
        win = (dom > dim - lastk) | (dom <= firstn)
        line = f"  {t:8s} last{lastk}+first{firstn}:"
        for a, b, lab in (("2015-08", "2021-09", "paper era"), ("2021-09", "2100", "OUT OF SAMPLE")):
            m = (r.index >= a) & (r.index < b)
            if m.sum() < 200: continue
            i, o = r[m & win], r[m & ~win]
            diff = i.mean() - o.mean(); se = np.sqrt(i.var() / len(i) + o.var() / len(o))
            line += f" | {lab}: in {i.mean()*1e4:+.0f}bp/d vs other {o.mean()*1e4:+.0f}bp/d (t={diff/se:+.1f})"
        print(line)

print("\n=== 2) CRYPTO DAY OF WEEK (UTC calendar days), mean bp/day and t vs other days ===")
for t in ("BTC-USD", "ETH-USD"):
    d = daily(t); r = d.Close.pct_change().dropna()
    for a, b, lab in (("2014", "2021-09", "to Aug-21"), ("2021-09", "2100", "Sep-21 on")):
        x = r[(r.index >= a) & (r.index < b)]
        s = " ".join(f"{n}:{x[x.index.dayofweek==k].mean()*1e4:+.0f}({tstat(x[x.index.dayofweek==k]-x.mean()):+.1f})" for k, n in enumerate("MTWTFSS"))
        print(f"  {t} {lab}: {s}")

print("\n=== 3) BTC TREND RULE (close > 50d SMA, daily) ON OTHER COINS; correlation with BTC trend ===")
def trend(c, n=50, cost=1.5e-3):
    pos = (c > c.rolling(n).mean()).astype(float).shift(1).fillna(0); r = c.pct_change().fillna(0)
    return pos * r - pos.diff().abs().fillna(0) * cost
btc = daily("BTC-USD").Close; bt = trend(btc, cost=1e-3)
for t in ("BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "LTC-USD", "BNB-USD"):
    c = daily(t).Close; s = trend(c, cost=1e-3 if t == "BTC-USD" else 2e-3); bh = c.pct_change().fillna(0)
    line = f"  {t:8s}"
    for a, b, lab in (("2015", "2022", "to-21"), ("2022", "2100", "22-now")):
        x, y = s[(s.index >= a) & (s.index < b)], bh[(bh.index >= a) & (bh.index < b)]
        if len(x) < 300: continue
        sh = lambda z: z.mean() / z.std() * np.sqrt(365); dd = lambda z: ((1 + z).cumprod() / (1 + z).cumprod().cummax() - 1).min() * 100
        line += f" | {lab}: trend Sharpe {sh(x):.2f} DD {dd(x):.0f}% vs hold Sharpe {sh(y):.2f} DD {dd(y):.0f}%"
    j = pd.concat([s, bt], axis=1).dropna(); j = j[j.index >= "2022"]
    print(line + f" | corr w/ BTC trend (2022+) {j.corr().iloc[0,1]:.2f}")
j = pd.concat([bt.rename("btc"), trend(daily("ETH-USD").Close, cost=2e-3).rename("eth")], axis=1).dropna(); j = j[j.index >= "2018"]
for lab, z in (("BTC trend alone", j.btc), ("BTC+ETH trend 50/50", j.mean(axis=1))):
    for a, b, p in (("2018", "2022", "18-21"), ("2022", "2100", "22-now")):
        x = z[(z.index >= a) & (z.index < b)]; e = (1 + x).cumprod()
        print(f"    {lab:20s} {p}: Sharpe {x.mean()/x.std()*np.sqrt(365):.2f} maxDD {(e/e.cummax()-1).min()*100:.0f}% ret {((e.iloc[-1])**(365/len(x))-1)*100:.0f}%/yr")

print("\n=== 4) FX FIXES (Yahoo hourly, ~2 years). Returns in bp of the pair, cost 1.5-2bp round trip ===")
def hourly(t):
    d = yf.download(t, period="730d", interval="1h", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d.dropna(subset=["Close"]); d.index = d.index.tz_convert("UTC"); return d
uj = hourly("JPY=X")
tk = uj.index.tz_convert("Asia/Tokyo")
# Tokyo pre-fix window: open of the 07:00 JST bar -> close of the 09:00 JST bar (ends 10:00; fix is 09:55)
rows = []
for date, g in uj.groupby(tk.date):
    gt = g.index.tz_convert("Asia/Tokyo"); h = gt.hour
    a, b, c_ = g[h == 7], g[h == 9], g[h == 11]
    if len(a) == 0 or len(b) == 0: continue
    pre = b.Close.iloc[0] / a.Open.iloc[0] - 1
    post = (c_.Close.iloc[0] / b.Close.iloc[0] - 1) if len(c_) else np.nan
    dd = pd.Timestamp(date)
    gotobi = dd.day % 5 == 0 or dd.day == dd.days_in_month and dd.days_in_month == 31 and False
    rows.append((dd, pre, post, dd.day % 5 == 0, dd.dayofweek))
T = pd.DataFrame(rows, columns=["d", "pre", "post", "gotobi", "dow"]).set_index("d"); T = T[T.dow < 5]
for lab, m in (("Gotobi days", T.gotobi), ("other weekdays", ~T.gotobi)):
    x = T.pre[m]; y = T.post[m].dropna()
    print(f"  USDJPY 07:00->10:00 JST ({lab}): n={len(x)} avg {x.mean()*1e4:+.1f}bp t={tstat(x):+.1f} win {(x>0).mean()*100:.0f}% "
          f"| after fix 10:00->12:00: {y.mean()*1e4:+.1f}bp t={tstat(y):+.1f}")
half = T.index[len(T) // 2]
for lab, m in (("1st year", T.index < half), ("2nd year", T.index >= half)):
    x = T.pre[m & T.gotobi]; print(f"    Gotobi pre-fix {lab}: n={len(x)} avg {x.mean()*1e4:+.1f}bp t={tstat(x):+.1f}")
# London 4pm fix: USD strength pre (15:00->16:00 London) and reversal post (16:00->17:00), in USD terms
for t, usd_base in (("EURUSD=X", False), ("GBPUSD=X", False), ("AUDUSD=X", False), ("JPY=X", True)):
    g = hourly(t); ldn = g.index.tz_convert("Europe/London"); out = []
    for date, x in g.groupby(ldn.date):
        h = x.index.tz_convert("Europe/London").hour
        p15, p16, p17 = x[h == 15], x[h == 16], x[h == 17]
        if len(p15) and len(p16) and len(p17):
            pre = p16.Open.iloc[0] / p15.Open.iloc[0] - 1; post = p17.Open.iloc[0] / p16.Open.iloc[0] - 1
            s = 1 if usd_base else -1; out.append((date, s * pre, s * post))
    o = pd.DataFrame(out, columns=["d", "usd_pre", "usd_post"])
    print(f"  London fix {t:9s}: USD 15:00->16:00 {o.usd_pre.mean()*1e4:+.1f}bp (t={tstat(o.usd_pre):+.1f}) | USD 16:00->17:00 {o.usd_post.mean()*1e4:+.1f}bp (t={tstat(o.usd_post):+.1f}) | n={len(o)}")
