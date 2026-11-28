"""Calendar effects on US indices 2008-now: FOMC, pre-holiday, Sell in May. Yahoo + federalreserve.gov."""
import re, requests, numpy as np, pandas as pd, yfinance as yf, holidays
pd.set_option("display.width", 220)
MON = {m: i for i, m in enumerate(["January","February","March","April","May","June","July","August",
                                     "September","October","November","December"], 1)}
H = {"User-Agent": "Mozilla/5.0"}
def fomc_dates():
    out = set()
    for y in range(2008, 2021):
        t = requests.get(f"https://www.federalreserve.gov/monetarypolicy/fomchistorical{y}.htm", headers=H, timeout=30).text
        for m, d1, d2 in re.findall(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:-(\d{1,2}))?\s+Meeting", t):
            out.add(pd.Timestamp(y, MON[m], int(d2 or d1)))
    t = requests.get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", headers=H, timeout=30).text
    for blk in re.split(r'<h4[^>]*>\s*<a[^>]*>\s*(\d{4}) FOMC Meetings', t)[1:]:
        pass
    parts = re.split(r'(\d{4}) FOMC Meetings', t)
    for i in range(1, len(parts) - 1, 2):
        y = int(parts[i]); body = parts[i + 1]
        months = re.findall(r'fomc-meeting__month[^>]*>\s*<strong>([A-Za-z/]+)</strong>', body)
        dates = re.findall(r'fomc-meeting__date[^>]*>\s*([\d\-]+)', body)
        for m, d in zip(months, dates):
            m2 = m.split("/")[-1]; dd = d.split("-")[-1]
            if m2 in MON and int(y) <= pd.Timestamp.today().year:
                mm = MON[m2] if "/" not in m or "-" in d else MON[m2]
                out.add(pd.Timestamp(y, MON[m2] if (d.split("-")[-1] < d.split("-")[0] or "/" in m) else MON[m.split("/")[0]], int(dd)))
    return sorted(x for x in out if x <= pd.Timestamp.today())
F = fomc_dates()
fs = pd.Series(F); print("FOMC statement dates per year:", fs.groupby(fs.dt.year).size().to_dict())
print("last few:", [str(x.date()) for x in F[-6:]])
ref = set(pd.to_datetime(requests.get("https://raw.githubusercontent.com/borisjoffe/FOMC-dates.js/master/dates.txt").text.split()))
mine = {x for x in F if 2021 <= x.year <= 2024}; print("check vs independent list 2021-24: missing", sorted(ref - mine), "extra", sorted(mine - ref))

def get(s):
    d = yf.download(s, start="2007-06-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d[["Open", "Close"]].dropna()
COST = 0.0003
def summary(name, r, days_in, total_days, d):
    rows = []
    allday = d.Close.pct_change().dropna()
    for a, b in (("2008", "2022"), ("2022", "2100")):
        x = r[(r.index >= a) & (r.index < b)]; base = allday[(allday.index >= a) & (allday.index < b)]
        yrs = len(base) / 252
        yr = x.groupby(x.index.year).sum()
        rows.append(dict(strategy=name, period=f"{a}-{'now' if b=='2100' else int(b)-1}", trades=len(x),
            per_yr=round(len(x)/yrs, 1), avg_trade=f"{x.mean()*100:+.3f}%", avg_normal_day=f"{base.mean()*100:+.3f}%",
            win=f"{(x>0).mean()*100:.0f}%", t_stat=round(x.mean()/x.std()*np.sqrt(len(x)), 2),
            ret_yr=f"{x.sum()/yrs*100:+.1f}%", pos_years=f"{(yr>0).sum()}/{len(yr)}"))
    return rows
rows = []
for sym in ("^GSPC", "^NDX"):
    d = get(sym); idx = d.index; O, C = d.Open, d.Close
    # FOMC: statement day t. (a) close(t-1)->close(t) as published; (b) open(t-1)->open(t+1) practical; (c) open(t)->open(t+1)
    A, B, Cc = {}, {}, {}
    for f in F:
        if f not in idx: continue
        k = idx.get_loc(f)
        if k < 1 or k + 1 >= len(idx): continue
        A[f] = C.iloc[k] / C.iloc[k-1] - 1 - COST
        B[f] = O.iloc[k+1] / O.iloc[k-1] - 1 - COST
        Cc[f] = O.iloc[k+1] / O.iloc[k] - 1 - COST
    rows += summary(f"FOMC close->close (paper) {sym}", pd.Series(A), 1, 0, d)
    rows += summary(f"FOMC open day before->open day after {sym}", pd.Series(B), 2, 0, d)
    rows += summary(f"FOMC open->next open {sym}", pd.Series(Cc), 1, 0, d)
    # Pre-holiday: trading day t whose next trading day is after a weekday NYSE holiday
    hol = {pd.Timestamp(h) for h in holidays.financial_holidays("NYSE", years=range(2007, 2027))}
    P1, P2 = {}, {}
    for k in range(1, len(idx) - 1):
        gap = pd.bdate_range(idx[k] + pd.Timedelta(days=1), idx[k+1] - pd.Timedelta(days=1))
        if any(g in hol for g in gap):
            P1[idx[k]] = C.iloc[k] / C.iloc[k-1] - 1 - COST
            P2[idx[k]] = O.iloc[k+1] / O.iloc[k] - 1 - COST
    rows += summary(f"Pre-holiday close->close (paper) {sym}", pd.Series(P1), 1, 0, d)
    rows += summary(f"Pre-holiday open->open after holiday {sym}", pd.Series(P2), 1, 0, d)
print(pd.DataFrame(rows).to_string(index=False))

print("\nSELL IN MAY (in Nov-Apr, cash May-Oct) vs buy & hold, no interest on cash:")
for sym in ("^GSPC", "^NDX"):
    d = get(sym); r = d.Close.pct_change().dropna(); r = r[r.index >= "2008"]
    win = r.index.month.isin([11, 12, 1, 2, 3, 4])
    for a, b in (("2008", "2022"), ("2022", "2100"), ("2008", "2100")):
        m = (r.index >= a) & (r.index < b); yrs = m.sum() / 252
        s = r.where(win, 0)[m]; h = r[m]
        def cagr(x): eq = (1 + x).cumprod(); return f"{(eq.iloc[-1]**(1/yrs)-1)*100:+.1f}%/yr, maxDD {(eq/eq.cummax()-1).min()*100:.0f}%"
        so = r[m & win].groupby(r[m & win].index.year).sum(); su = r[m & ~win].groupby(r[m & ~win].index.year).sum()
        print(f"  {sym} {a}-{'now' if b=='2100' else int(b)-1}: Sell-in-May {cagr(s)} | buy&hold {cagr(h)} | "
              f"avg Nov-Apr half {so.mean()*100:+.1f}% vs May-Oct half {su.mean()*100:+.1f}% | May-Oct positive in {(su>0).sum()}/{len(su)} years")
