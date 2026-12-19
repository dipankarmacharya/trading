"""Deep check of the forex Monday-gap fade (FXCM hourly bid+ask, 2015-2026).
Gap = first price of the week vs Friday's last close. Fade toward Friday close; stop = gap size beyond the open.
Realism: (a) use the real spread of the entry bar, (b) enter later (when spreads are normal) only if the gap is still open,
(c) split gap up / gap down (a bid-only artefact would show up as gap-down only), (d) per year."""
import glob, os, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
FLOOR = {"EURUSD": 1.2, "USDJPY": 1.5, "GBPUSD": 1.6, "AUDUSD": 1.4, "USDCAD": 1.8, "USDCHF": 1.8, "NZDUSD": 1.8,
         "EURGBP": 1.6, "EURJPY": 2.2, "EURCHF": 2.0, "AUDJPY": 2.2, "GBPJPY": 3.0}

def weeks(d):
    """yield (friday_close, week_bars) where week_bars = all bars from the first bar after the weekend"""
    gaps = d.index.to_series().diff() > pd.Timedelta(hours=24)
    starts = np.where(gaps.values)[0]
    for s in starts:
        fri_close = d.c.iloc[s - 1]
        fri_t = d.index[s - 1]
        if fri_t.dayofweek != 4: continue
        yield fri_close, d.iloc[s:s + 40]

def trade(bars, fc, entry_i, gap0, exit_hour_mon=12, use_bar_spread=True, floor=0, mid=False):
    """enter at open of bars[entry_i]; target = Friday close; stop = first open + gap beyond (fixed from first bar)"""
    op0 = bars.o.iloc[0]; sgn_gap = np.sign(op0 - fc); side = -sgn_gap
    e = bars.o.iloc[entry_i]
    # gap must still be open at entry
    if (sgn_gap > 0 and e <= fc) or (sgn_gap < 0 and e >= fc): return None
    stop = op0 + sgn_gap * abs(gap0)
    if (side < 0 and e >= stop) or (side > 0 and e <= stop): return None
    risk = abs(stop - e)
    if risk < .5 * abs(gap0): return None
    sp = bars.spread.iloc[max(entry_i - 1, 0)] if use_bar_spread and entry_i > 0 else bars.spread.iloc[entry_i]
    cost = max(sp, floor) + (bars.spread.iloc[entry_i:entry_i + 1].median() * 0)
    pnl = None
    for k in range(entry_i, len(bars)):
        r = bars.iloc[k]; t = bars.index[k]
        if k > entry_i or True:
            if (side < 0 and r.h >= stop) or (side > 0 and r.l <= stop): pnl = -risk; break
            if (side < 0 and r.l <= fc) or (side > 0 and r.h >= fc): pnl = abs(fc - e); break
        if t.dayofweek == 0 and t.hour >= exit_hour_mon - 1: pnl = side * (r.c - e); break
    if pnl is None: return None
    return (pnl - cost) / risk, sgn_gap

def pf(r):
    r = np.asarray(r); w, l = r[r > 0].sum(), -r[r < 0].sum(); return w / l if l > 0 else np.nan

rows = []; yearly = {}
for f in sorted(glob.glob("data/*.csv")):
    s = os.path.basename(f)[:-4]; d = pd.read_csv(f, index_col=0); d.index = pd.to_datetime(d.index, utc=True)
    pip = .01 if s.endswith("JPY") else .0001; floor = FLOOR.get(s, 2.5) * pip
    rng = (d.h.resample("1D").max() - d.l.resample("1D").min()).dropna()
    atr = rng[rng.index.dayofweek < 5].rolling(20).mean()
    res = {}
    sun_spread = []
    for fc, bars in weeks(d):
        if len(bars) < 30: continue
        a = atr[atr.index < bars.index[0]]
        if a.empty or np.isnan(a.iloc[-1]): continue
        a = a.iloc[-1]; gap = bars.o.iloc[0] - fc
        if abs(gap) <= .1 * a: continue
        sun_spread.append(bars.spread.iloc[0] / pip)
        y = bars.index[0].year
        # variants
        v = {
            "A first bar open, median cost": trade(bars, fc, 0, gap, use_bar_spread=False, floor=floor) ,
            "B first bar open, its own spread": trade(bars, fc, 0, gap, use_bar_spread=False, floor=floor),
        }
        # B: use first bar's spread explicitly
        r = trade(bars, fc, 0, gap, use_bar_spread=False, floor=max(floor, bars.spread.iloc[0])); v["B first bar open, its own spread"] = r
        for lab, hr in (("C enter 2nd bar", None), ("D enter Mon 00 UTC", 0), ("E enter Mon 03 UTC (8:45 NPT)", 3)):
            if hr is None: idx = 1
            else:
                m = np.where((bars.index.dayofweek == 0) & (bars.index.hour == hr))[0]
                if not len(m): continue
                idx = int(m[0])
            v[lab] = trade(bars, fc, idx, gap, floor=floor)
        for k, x in v.items():
            if x is None: continue
            res.setdefault(k, []).append((bars.index[0], x[0], x[1]))
    for k, lst in res.items():
        t = pd.DataFrame(lst, columns=["t", "R", "dir"])
        a, b = t[t.t.dt.year <= 2020], t[t.t.dt.year > 2020]
        rows.append(dict(sym=s, var=k, n=len(t), pf_1520=pf(a.R), pf_2126=pf(b.R), win=(t.R > 0).mean(),
                         avgR=t.R.mean(), pf_gapUP=pf(t[t.dir > 0].R), pf_gapDN=pf(t[t.dir < 0].R)))
        if k.startswith("E"): yearly[s] = t.groupby(t.t.dt.year).R.sum().round(1).to_dict()
    print(f"{s}: median spread on the week's first bar {np.median(sun_spread):.1f} pips (normal floor {FLOOR.get(s)})", flush=True)

t = pd.DataFrame(rows); pd.set_option("display.width", 220)
print(t.round(2).to_string(index=False))
print("\nmedian across pairs:"); print(t.groupby("var")[["pf_1520", "pf_2126", "win", "avgR", "pf_gapUP", "pf_gapDN"]].median().round(2).to_string())
print("\nE (8:45am Nepal entry) R per year:")
for s, y in yearly.items(): print(f"  {s}: {y}")
