"""Two literature leads, 19 Dec 2026.
A) Intraday momentum (Gao-Han-Li-Zhou; Baltussen-Da-Lammers-Martens): the return from the previous
   close to the end of the first trading period predicts the last half hour. Trade the last half hour
   (15:30-16:00 ET) in the direction of (prev close -> 10:30 ET). Yahoo 1h bars (2 years) + 30m bars (60 days).
B) Gold time-of-day: gold rises in Asian hours, falls the rest of the day; overnight > day.
   B1 fixed windows on Yahoo GC=F 1h, window direction chosen on the first year, tested on the second.
   B2 GLD daily: overnight (close->open) vs day (open->close), 2006-2026.
Costs: SPX 0.6 pts, NDX 2, DJI 3, DAX 2 (round trip); gold 0.40 $/oz."""
import yfinance as yf, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")

def dl(tk, period, interval):
    d = yf.download(tk, period=period, interval=interval, progress=False, auto_adjust=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d[["Open", "High", "Low", "Close"]].dropna()
    d.index = d.index.tz_convert("UTC") if d.index.tz is not None else d.index.tz_localize("UTC")
    return d

def st(r):
    r = pd.Series(r).dropna()
    if r.empty: return "no trades"
    pf = r[r > 0].sum() / -r[r < 0].sum() if (r < 0).any() else 9.99
    t = r.mean() / (r.std() / np.sqrt(len(r))) if r.std() > 0 else 0
    return f"n={len(r)} win {100*(r>0).mean():.0f}% PF {pf:.2f} avg {r.mean():+.2f} t={t:.1f} total {r.sum():+.0f}"

print("######## A) Intraday momentum: trade the last half hour in the direction of prev close -> 10:30")
for tk, name, cost, tz, o, last in (("^GSPC", "S&P 500", 0.6, "America/New_York", "10:30", "15:30"),
                                    ("^NDX", "Nasdaq 100", 2.0, "America/New_York", "10:30", "15:30"),
                                    ("^DJI", "Dow", 3.0, "America/New_York", "10:30", "15:30"),
                                    ("^GDAXI", "DAX", 2.0, "Europe/Berlin", "10:00", "17:00")):
    for period, interval in (("730d", "1h"), ("60d", "30m")):
        try:
            d = dl(tk, period, interval).tz_convert(tz)
        except Exception as e:
            print(name, interval, "failed", repr(e)[:80]); continue
        d["day"] = d.index.normalize(); d["t"] = d.index.strftime("%H:%M")
        prev_close = d.groupby("day").Close.last().shift()
        rows = []
        for day, x in d.groupby("day"):
            if day not in prev_close or pd.isna(prev_close[day]): continue
            first = x[x.t < o]                                  # bars that end by the signal time
            lb = x[x.t >= last]
            if first.empty or lb.empty: continue
            sig = np.sign(first.Close.iloc[-1] - prev_close[day])
            move = lb.Close.iloc[-1] - lb.Open.iloc[0]
            rows.append((day, sig * move - cost, move))
        t = pd.DataFrame(rows, columns=["day", "R", "move"])
        if t.empty: print(name, interval, "no data"); continue
        half = t.day.iloc[len(t)//2]
        print(f"{name} [{interval}, {t.day.min().date()}..{t.day.max().date()}]: ALL {st(t.R)} | 1st half {st(t.R[t.day < half])} | 2nd half {st(t.R[t.day >= half])} | placebo always-long {st(t.move - cost)}")

print("\n######## B1) Gold time-of-day windows (GC=F 1h, UTC), direction fixed on year 1, tested on year 2")
g = dl("GC=F", "730d", "1h"); g = g[g.index.dayofweek < 5]
g["day"] = g.index.normalize(); g["hr"] = g.index.hour
piv = g.pivot_table(index="day", columns="hr", values="Open", aggfunc="first")
split = piv.index[len(piv)//2]; res = []
for A in range(24):
    for n in range(2, 13):
        B = A + n
        if B > 23 or A not in piv or B not in piv: continue
        r = (piv[B] - piv[A]).dropna()
        a, b = r[r.index < split], r[r.index >= split]
        if len(a) < 150 or len(b) < 150: continue
        sgn = np.sign(a.mean()); ta = (sgn * a - 0.4).mean() / ((sgn * a).std() / np.sqrt(len(a)))
        res.append((ta, A, B, sgn, sgn * a - 0.4, sgn * b - 0.4))
res.sort(key=lambda x: -x[0])
for ta, A, B, sgn, a, b in res[:6]:
    print(f"  {'BUY ' if sgn > 0 else 'SELL'} gold {A:02d}:00->{B:02d}:00 UTC | year 1 t={ta:.1f} | year 2: {st(b)}")
for A, B in ((22, 7), (23, 7), (0, 7), (0, 6)):
    if A < B:
        r = (piv[B] - piv[A]).dropna()
    else:
        nxt = piv[B].shift(-1)
        r = (nxt - piv[A]).dropna()
    print(f"  paper-style BUY gold {A:02d}:00->{B:02d}:00 UTC (Asian hours): year 1 {st(r[r.index < split] - 0.4)} | year 2 {st(r[r.index >= split] - 0.4)}")

print("\n######## B2) GLD daily: overnight vs day (per share, cost 0.02 round trip ~ 1 cent spread x2)")
d = yf.download("GLD", start="2006-01-01", progress=False, auto_adjust=False)
if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
on = (d.Open - d.Close.shift()).dropna(); day = (d.Close - d.Open)
for lab, a, b in (("2006-2015", "2006", "2015"), ("2016-2026", "2016", "2026")):
    print(f"  {lab}: overnight long {st(on.loc[a:b] - 0.02)} | day long {st(day.loc[a:b] - 0.02)}")
