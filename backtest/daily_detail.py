"""Deep check of the survivors from daily_scan.py (+ USDJPY bot rule as a reference)."""
import numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
src = open("backtest/daily_scan.py").read().split('if __name__')[0]
exec(src)

CANDS = [  # name, loader, cost, frac, S, L, E, weekdays, $ per 1.0 price move at 0.01 lot
    ("USDJPY bot rule", lambda: yahoo("USDJPY=X"), 0.018, False, 1, 3, 16, True, None),
    ("Gold Asian range", lambda: yahoo("GC=F"), 0.40, False, 1, 2, 16, True, 1.0),
    ("Gold Asian range (01-04, exit 20)", lambda: yahoo("GC=F"), 0.40, False, 1, 3, 20, True, 1.0),
    ("GBPUSD London range", lambda: yahoo("GBPUSD=X"), 0.00018, False, 4, 3, 20, True, 1000.0),
    ("BTC weekday range", lambda: binance("BTCUSDT"), 0.0005, True, 2, 4, 20, True, 0.01),
    ("ETH weekday range", lambda: binance("ETHUSDT"), 0.0008, True, 1, 3, 20, True, 0.01),
]

def side_run(days, S, L, E, cost, frac):
    """same as run() but also returns side and range size"""
    out = []
    for day, hr, O_, H_, L_, C_ in days:
        m = (hr >= S) & (hr < S + L)
        if m.sum() < L: continue
        hi, lo = H_[m].max(), L_[m].min(); R = hi - lo
        if R <= 0: continue
        a = (hr >= S + L) & (hr < E)
        if not a.any(): continue
        H, Lw, C, O = H_[a], L_[a], C_[a], O_[a]
        c = cost * (hi + lo) / 2 if frac else cost
        side = 0; res = None
        for k in range(len(H)):
            if side == 0:
                up, dn = H[k] >= hi, Lw[k] <= lo
                if up and dn: res = -1 - c / R; side = 9; break
                if up: side, e = 1, max(hi, O[k])
                elif dn: side, e = -1, min(lo, O[k])
                else: continue
                if (side == 1 and Lw[k] <= lo) or (side == -1 and H[k] >= hi):
                    res = (lo - e if side == 1 else e - hi) / R - c / R; break
                continue
            if side == 1 and Lw[k] <= lo: res = (lo - e) / R - c / R; break
            if side == -1 and H[k] >= hi: res = (e - hi) / R - c / R; break
        if res is None:
            if side == 0: continue
            res = (C[-1] - e) * side / R - c / R
        out.append((day, side, res, R, (hi + lo) / 2))
    return pd.DataFrame(out, columns=["day", "side", "R", "rng", "px"])

for name, load, cost, frac, S, L, E, wd, usd in CANDS:
    try:
        d = load()
        if wd: d = d[d.index.dayofweek < 5]
        d = prep(d); t = side_run(daylist(d), S, L, E, cost, frac)
    except Exception as e:
        print(name, "failed", repr(e)[:150]); continue
    print(f"\n=== {name}: range {S:02d}-{S+L:02d} UTC, exit {E}:00 UTC | {t.day.min().date()} .. {t.day.max().date()}")
    print(f"  ALL {st(t.R)} | worst losing streak {maxstreak(t.R.values)} | trades/week {len(t)/((t.day.max()-t.day.min()).days/7):.1f}")
    print(f"  longs {st(t.R[t.side==1])} | shorts {st(t.R[t.side==-1])}")
    by = t.groupby(t.day.dt.year).R
    print("  by year:", " | ".join(f"{y}: PF {st(r)['pf']} win {st(r)['win']}% {r.sum():+.0f}R" for y, r in by))
    for days in (30, 90, 180, 365):
        print(f"  last {days}d: {st(t.R[t.day >= t.day.max() - pd.Timedelta(days=days)])}")
    rec = t[t.day >= t.day.max() - pd.Timedelta(days=90)]
    if usd:
        risk = (rec.rng * usd).median() if not frac else (rec.rng * 0.01).median()
        print(f"  median range last 90d: {rec.rng.median():.5g} price units -> about ${risk:.2f} risk per trade at 0.01 lot")
