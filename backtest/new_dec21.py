"""A) Gotobi effect on USDJPY (FXCM hourly 2015-2026): yen weakens into the 9:55 JST (00:55 UTC) Tokyo fix
on days 5,10,15,20,25 and month-end (weekend -> preceding business day).
B) Index calendar effects on S&P 500 / DAX daily (Yahoo, 1995-2026): options-expiry week, Santa Claus rally."""
import numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")

def tstat(x): x = np.asarray(x); return x.mean() / x.std(ddof=1) * np.sqrt(len(x)) if len(x) > 2 else np.nan
def pf(x): x = np.asarray(x); l = -x[x < 0].sum(); return x[x > 0].sum() / l if l else np.nan

# ---------- A: gotobi ----------
d = pd.read_csv("data/USDJPY.csv", index_col=0); d.index = pd.to_datetime(d.index, utc=True)
d = d[["o", "h", "l", "c"]]
bdays = pd.bdate_range(d.index.min().date(), d.index.max().date())
gotobi = set()
for y in range(d.index.min().year, d.index.max().year + 1):
    for m in range(1, 13):
        mb = bdays[(bdays.year == y) & (bdays.month == m)]
        if len(mb) == 0: continue
        for day in (5, 10, 15, 20, 25):
            t = pd.Timestamp(y, m, day)
            prev = mb[mb <= t]
            if len(prev): gotobi.add(prev[-1].date())
        gotobi.add(mb[-1].date())
bars = {}
for t, r in d.iterrows(): bars[t] = r
def px(ts, col="o"):
    return d[col].get(ts, np.nan)
rows = []
for day in bdays:
    T = pd.Timestamp(day, tz="UTC")
    p = {h: px(T + pd.Timedelta(hours=h)) for h in (-3, -2, -1, 0, 1, 2, 3, 6)}
    if any(np.isnan(v) for v in p.values()): continue
    rows.append(dict(day=day, g=day.date() in gotobi, y=day.year,
                     pre=(p[1] - p[-2]) * 100, pre1=(p[1] - p[0]) * 100,   # pips (JPY pip = 0.01)
                     post=(p[3] - p[1]) * 100, post6=(p[6] - p[1]) * 100))
t = pd.DataFrame(rows)
print(f"=== A) GOTOBI on USDJPY, {t.day.min().date()} -> {t.day.max().date()}, {t.g.sum()} gotobi days vs {(~t.g).sum()} others ===")
for col, lab in (("pre", "22:00->01:00 UTC (into fix)"), ("pre1", "00:00->01:00 UTC (last hour)"), ("post", "01:00->03:00 UTC (after fix)"), ("post6", "01:00->06:00 UTC")):
    a, b = t[t.g][col], t[~t.g][col]
    print(f"{lab:30s} gotobi avg {a.mean():+.2f} pips (t={tstat(a):+.2f}) | other days {b.mean():+.2f} (t={tstat(b):+.2f})")
for lab, sub in (("2015-2020", t[t.y <= 2020]), ("2021-2026", t[t.y > 2020])):
    a = sub[sub.g].pre
    print(f"  into-fix on gotobi, {lab}: avg {a.mean():+.2f} pips t={tstat(a):+.2f}")
cost = 1.5
tr = t[t.g].pre - cost
print(f"TRADE: buy USDJPY 22:00 UTC (3:45am NPT) on gotobi eve, sell 01:00 UTC (6:45am NPT), cost {cost} pips:"
      f" n={len(tr)} win={np.mean(tr>0)*100:.0f}% PF={pf(tr):.2f} avg={tr.mean():+.2f} pips")
tr2 = t[t.g].pre1 - cost
print(f"TRADE last hour only 00->01 UTC: n={len(tr2)} win={np.mean(tr2>0)*100:.0f}% PF={pf(tr2):.2f} avg={tr2.mean():+.2f} pips")
tr3 = -t[t.g].post - cost
print(f"TRADE sell after fix 01->03 UTC: n={len(tr3)} win={np.mean(tr3>0)*100:.0f}% PF={pf(tr3):.2f} avg={tr3.mean():+.2f} pips")
print("into-fix gotobi avg by year (pips):", t[t.g].groupby("y").pre.mean().round(1).to_dict())

# ---------- B: index calendar ----------
import yfinance as yf
print("\n=== B) INDEX CALENDAR EFFECTS (daily close-to-close) ===")
for tk, name in (("^GSPC", "S&P 500"), ("^GDAXI", "DAX")):
    x = yf.download(tk, start="1995-01-01", progress=False, auto_adjust=False)
    if isinstance(x.columns, pd.MultiIndex): x.columns = x.columns.get_level_values(0)
    c = x.Close.dropna(); r = c.pct_change().dropna() * 100
    idx = r.index
    # options expiry week: week containing the 3rd Friday of the month
    third_fri = {}
    for y in range(idx.year.min(), idx.year.max() + 1):
        for m in range(1, 13):
            fr = pd.date_range(f"{y}-{m:02d}-01", periods=31, freq="D"); fr = fr[(fr.month == m) & (fr.dayofweek == 4)]
            if len(fr) >= 3: third_fri[(y, m)] = fr[2]
    wk = pd.Series([(third_fri.get((t_.year, t_.month)) is not None and abs((third_fri[(t_.year, t_.month)] - t_).days) <= 4 and t_ <= third_fri[(t_.year, t_.month)]) for t_ in idx], index=idx)
    # Santa: last 5 trading days of Dec + first 2 of Jan
    santa = pd.Series(False, index=idx)
    for y in range(idx.year.min(), idx.year.max() + 1):
        dec = idx[(idx.year == y) & (idx.month == 12)]; jan = idx[(idx.year == y + 1) & (idx.month == 1)]
        santa[dec[-5:]] = True; santa[jan[:2]] = True
    for lab, m in (("opex week", wk), ("Santa rally (7 days)", santa)):
        for per, sel in (("1995-2009", idx.year < 2010), ("2010-2026", idx.year >= 2010)):
            a, b = r[m & sel], r[~m & sel]
            print(f"{name:7s} {lab:22s} {per}: avg {a.mean():+.3f}%/day (t={tstat(a):+.2f}, n={len(a)}) vs others {b.mean():+.3f}%")
    # Santa as a trade per year
    yrs = []
    for y in range(idx.year.min(), idx.year.max()):
        s = r[santa & ((idx.year == y) & (idx.month == 12) | (idx.year == y + 1) & (idx.month == 1))]
        if len(s) == 7: yrs.append(s.sum())
    yrs = np.array(yrs)
    print(f"{name:7s} Santa trade per year: {len(yrs)} years, up {np.mean(yrs>0)*100:.0f}%, avg {yrs.mean():+.2f}%, last 10 years: {np.round(yrs[-10:],1).tolist()}")
