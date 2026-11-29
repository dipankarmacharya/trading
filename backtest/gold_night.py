"""Gold 'night' effect: GLD overnight (US close -> US open) vs US day, 2005-now; practical MT5 windows on GC=F hourly (~2y);
gold trend rules. Cost per round trip shown separately."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
def dl(t, **k):
    d = yf.download(t, auto_adjust=False, progress=False, **k)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    return d.dropna(subset=["Close"])
def S(x, ann=252): return x.mean() / x.std() * np.sqrt(ann) if x.std() > 0 else 0
def dd(x): e = (1 + x).cumprod(); return (e / e.cummax() - 1).min() * 100
g = dl("GLD", start="2005-01-01"); g.index = pd.DatetimeIndex(g.index).tz_localize(None)
on = (g.Open / g.Close.shift() - 1).dropna(); day = (g.Close / g.Open - 1); bh = g.Close.pct_change()
print("=== 1) GLD: overnight (US close -> next US open) vs US day vs buy & hold ===")
for a, b in (("2005", "2015"), ("2015", "2022"), ("2022", "2100")):
    m = lambda x: x[(x.index >= a) & (x.index < b)]
    print(f"  {a}-{b[:4]}: overnight {m(on).mean()*1e4:+.1f}bp/day Sharpe {S(m(on)):.2f} DD {dd(m(on)):.0f}% | day {m(day).mean()*1e4:+.1f}bp Sharpe {S(m(day)):.2f} | "
          f"buy&hold {m(bh).mean()*1e4:+.1f}bp Sharpe {S(m(bh)):.2f} DD {dd(m(bh)):.0f}%")
for c in (1, 2, 3):
    x = on - c * 1e-4; print(f"  overnight net of {c}bp/round trip: 05-21 Sharpe {S(x[x.index<'2022']):.2f} ret {x[x.index<'2022'].mean()*252*100:.1f}%/yr | 22-now Sharpe {S(x[x.index>='2022']):.2f} ret {x[x.index>='2022'].mean()*252*100:.1f}%/yr")
print("  overnight yearly %:", " ".join(f"{y}:{v*100:+.0f}" for y, v in on.groupby(on.index.year).sum().items()))
print("  day yearly %:     ", " ".join(f"{y}:{v*100:+.0f}" for y, v in day.groupby(day.index.year).sum().items()))
by = on.groupby(on.index.weekday).mean() * 1e4; print("  overnight by weekday of the OPEN (Mon=0):", by.round(1).to_dict())

print("\n=== 2) PRACTICAL MT5 WINDOWS on GC=F hourly (~2y), UTC. Nepal = UTC+5:45 ===")
h = dl("GC=F", period="730d", interval="1h"); h.index = h.index.tz_convert("UTC"); c = h.Close
def window(t0, t1):
    out = {}
    for dday, gg in c.groupby(c.index.floor("D")):
        if dday.weekday() > 4: continue
        a = gg[gg.index.hour == t0]; b = gg[gg.index.hour == t1 - 1] if t1 > t0 else None
        if t1 <= t0: continue
        if len(a) and b is not None and len(b):
            prev = c[c.index < a.index[0]]
            if len(prev): out[dday] = b.iloc[0] / prev.iloc[-1] - 1     # from close of the bar before t0 to close of bar t1-1
    return pd.Series(out)
half = c.index[len(c) // 2].floor("D")
for t0, t1, lab in ((0, 7, "05:45->12:45 NPT"), (0, 13, "05:45->18:45 NPT"), (1, 13, "06:45->18:45 NPT"), (2, 8, "07:45->13:45"),
                    (3, 13, "08:45->18:45"), (7, 13, "12:45->18:45 (London)"), (13, 21, "18:45->02:45 (NY)"), (0, 21, "05:45->02:45 (all day)")):
    x = window(t0, t1)
    if len(x) < 50: continue
    p1, p2 = x[x.index < half], x[x.index >= half]
    print(f"  {t0:02d}-{t1:02d} UTC ({lab:22s}): yr1 {p1.mean()*1e4:+5.1f}bp win {(p1>0).mean()*100:.0f}% Sharpe {S(p1):+.2f} | yr2 {p2.mean()*1e4:+5.1f}bp win {(p2>0).mean()*100:.0f}% Sharpe {S(p2):+.2f}")
full = c.groupby(c.index.floor("D")).last().pct_change().dropna(); print(f"  gold close-to-close same period: yr1 {full[full.index<half].mean()*1e4:+.1f}bp Sharpe {S(full[full.index<half]):.2f} | yr2 {full[full.index>=half].mean()*1e4:+.1f}bp Sharpe {S(full[full.index>=half]):.2f}")

print("\n=== 3) GOLD TREND (GC=F daily, position at close, 3bp/switch) ===")
gc = dl("GC=F", start="2001-01-01").Close; gc.index = pd.DatetimeIndex(gc.index).tz_localize(None); r = gc.pct_change().fillna(0)
def run(pos): p = pos.astype(float).shift(1).fillna(0); return p * r - p.diff().abs().fillna(0) * 3e-4
rules = {"buy & hold": pd.Series(1, index=gc.index)}
for n in (50, 100, 200): rules[f"above SMA{n}"] = gc > gc.rolling(n).mean()
for n in (20, 55):
    pos = pd.Series(np.nan, index=gc.index); pos[gc >= gc.rolling(n).max()] = 1; pos[gc <= gc.rolling(n // 2).min()] = 0; rules[f"Donchian {n}/{n//2}"] = pos.ffill().fillna(0)
for k, v in rules.items():
    x = run(v); m = lambda a, b: x[(x.index >= a) & (x.index < b)]
    print(f"  {k:14s}: 08-21 Sharpe {S(m('2008','2022')):.2f} ret {m('2008','2022').mean()*25200:.1f}%/yr DD {dd(m('2008','2022')):.0f}% | 22-now Sharpe {S(m('2022','2100')):.2f} ret {m('2022','2100').mean()*25200:.1f}%/yr DD {dd(m('2022','2100')):.0f}%")
