"""Instagram callisto_fxtrades '92% winrate XAUUSD Monday setup': if Friday fails to break Thursday's high,
Monday sweeps Friday's low. Test the claim and two simple trades. Gold futures GC=F daily, 2008-now."""
import numpy as np, pandas as pd, yfinance as yf
d = yf.download("GC=F", start="2007-06-01", auto_adjust=False, progress=False)
if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
d = d[["Open", "High", "Low", "Close"]].dropna(); d.index = pd.DatetimeIndex(d.index).tz_localize(None)
d = d[d.index >= "2008-01-01"]; idx = d.index; rows = []
for i in range(2, len(d)):
    if idx[i].dayofweek != 0 or idx[i-1].dayofweek != 4 or idx[i-2].dayofweek != 3: continue
    th, fr, mo = d.iloc[i-2], d.iloc[i-1], d.iloc[i]
    rows.append(dict(t=idx[i], setup=fr.High <= th.High, sweep=mo.Low < fr.Low, o=mo.Open, h=mo.High, l=mo.Low, c=mo.Close,
                     frl=fr.Low, frh=fr.High))
r = pd.DataFrame(rows).set_index("t")
print(f"Mondays: {len(r)}  setup weeks: {r.setup.sum()}")
print(f"P(Monday takes Friday's low | setup)    = {r[r.setup].sweep.mean()*100:.1f}%")
print(f"P(Monday takes Friday's low | no setup) = {r[~r.setup].sweep.mean()*100:.1f}%")
print(f"P(Monday takes Friday's low | any week) = {r.sweep.mean()*100:.1f}%")
for a, b in (("2008", "2021"), ("2022", "2030")):
    x = r[(r.index >= a) & (r.index < str(int(b)+1))]; print(f"   {a}-{b}: setup {x[x.setup].sweep.mean()*100:.1f}%  all {x.sweep.mean()*100:.1f}%")
cost = .0003
def trade(x, tp_mode):
    out = []
    for _, m in x.iterrows():
        e = m.o
        if tp_mode == "friday_low":
            if e <= m.frl: continue                   # already below Friday's low at the open
            tp, sl = m.frl, e + (e - m.frl)           # 1:1, stop same distance above
        hit_sl, hit_tp = m.h >= sl, m.l <= tp
        if hit_sl and hit_tp: ret = (e - sl) / e      # assume the stop first
        elif hit_tp: ret = (e - tp) / e
        elif hit_sl: ret = (e - sl) / e
        else: ret = (e - m.c) / e
        out.append(ret - cost)
    return pd.Series(out)
pf = lambda s: s[s > 0].sum() / -s[s < 0].sum()
for lab, x in (("setup weeks", r[r.setup]), ("all Mondays", r)):
    s = trade(x, "friday_low")
    print(f"SHORT Monday open, TP Friday low, 1:1 stop, exit Monday close [{lab}]: n={len(s)} win {(s>0).mean()*100:.0f}% avg {s.mean()*100:+.3f}% PF {pf(s):.2f}")
s = (r[r.setup].c / r[r.setup].o - 1); print(f"Monday open->close return in setup weeks: avg {s.mean()*100:+.3f}% (up {(s>0).mean()*100:.0f}% of the time); all Mondays {((r.c/r.o-1).mean())*100:+.3f}%")
