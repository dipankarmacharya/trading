"""The Trading Channel price-action system, coded objectively.
Trend: last two confirmed swing highs/lows rising (HH+HL) or falling (LH+LL); swings = 2-bar fractals.
Zone (trend continuation): the last swing high that price closed above (uptrend) / swing low closed below (downtrend),
  +-0.3*ATR(14), and it must have been 'tested' by >=2 earlier swings within 0.5*ATR in the prior 150 bars.
Trigger inside the zone, with the trend: engulfing candle, or 38.2% hammer/shooting star (body fully in the top/bottom 61.8%).
Entry next open; stop beyond the signal candle's extreme (+0.1*ATR); target 1.4R (also 2R variant). One trade at a time."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250)
M = {"EURUSD=X": 1.5e-4, "GBPUSD=X": 2e-4, "JPY=X": 1.5e-4, "AUDUSD=X": 2e-4, "CAD=X": 2e-4, "NZDUSD=X": 3e-4,
     "GC=F": 3e-4, "^GSPC": 3e-4, "^GDAXI": 4e-4}

def get(t, period=None, interval="1d"):
    d = yf.download(t, start=None if period else "2005-01-01", period=period, interval=interval, auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d[["Open", "High", "Low", "Close"]].dropna(); d = d[(d.High > d.Low)]
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d

def run(d, cost, rr=1.4, need_tests=2):
    O, H, L, C = (d[k].values for k in ("Open", "High", "Low", "Close")); n = len(d)
    tr = np.maximum(H - L, np.maximum(abs(H - np.r_[C[0], C[:-1]]), abs(L - np.r_[C[0], C[:-1]])))
    atr = pd.Series(tr).rolling(14).mean().values
    ph = [i for i in range(2, n - 2) if H[i] > max(H[i-2], H[i-1], H[i+1], H[i+2])]
    pl = [i for i in range(2, n - 2) if L[i] < min(L[i-2], L[i-1], L[i+1], L[i+2])]
    out = []; i = 160; busy_until = 0
    while i < n - 2:
        hs = [p for p in ph if p + 2 <= i]; ls = [p for p in pl if p + 2 <= i]      # confirmed 2 bars later
        if len(hs) < 3 or len(ls) < 3 or i < busy_until or np.isnan(atr[i]): i += 1; continue
        up = H[hs[-1]] > H[hs[-2]] and L[ls[-1]] > L[ls[-2]]
        dn = H[hs[-1]] < H[hs[-2]] and L[ls[-1]] < L[ls[-2]]
        side = 1 if up else (-1 if dn else 0)
        if side == 0: i += 1; continue
        # zone = most recent swing level that has been broken by a close in the trend direction
        if side == 1:
            cand = [p for p in hs[:-1] if (C[p + 1:i + 1] > H[p]).any()]
            if not cand: i += 1; continue
            lvl = H[cand[-1]]; origin = cand[-1]
        else:
            cand = [p for p in ls[:-1] if (C[p + 1:i + 1] < L[p]).any()]
            if not cand: i += 1; continue
            lvl = L[cand[-1]]; origin = cand[-1]
        a = atr[i]
        prior = [H[p] for p in ph if origin - 150 <= p < origin] + [L[p] for p in pl if origin - 150 <= p < origin]
        if sum(abs(x - lvl) <= .5 * a for x in prior) < need_tests: i += 1; continue
        in_zone = (L[i] <= lvl + .3 * a and H[i] >= lvl - .3 * a)
        if not in_zone: i += 1; continue
        rng = H[i] - L[i]; bt, bb = max(O[i], C[i]), min(O[i], C[i])
        if side == 1:
            engulf = C[i] > O[i] and C[i - 1] < O[i - 1] and (C[i] - O[i]) > (O[i - 1] - C[i - 1])
            hammer = rng > 0 and bb >= L[i] + .382 * rng
            trig = engulf or hammer; stop = L[i] - .1 * a
        else:
            engulf = C[i] < O[i] and C[i - 1] > O[i - 1] and (O[i] - C[i]) > (C[i - 1] - O[i - 1])
            star = rng > 0 and bt <= H[i] - .382 * rng
            trig = engulf or star; stop = H[i] + .1 * a
        if not trig: i += 1; continue
        e = O[i + 1]; risk = abs(e - stop)
        if risk <= 0 or (side == 1 and e <= stop) or (side == -1 and e >= stop): i += 1; continue
        tgt = e + side * rr * risk; j = i + 1; res = None
        while j < n:
            if side == 1:
                if L[j] <= stop: res = (stop / e - 1); break
                if H[j] >= tgt: res = (tgt / e - 1); break
            else:
                if H[j] >= stop: res = -(stop / e - 1); break
                if L[j] <= tgt: res = -(tgt / e - 1); break
            j += 1
        if res is None: break
        out.append((d.index[i], res - cost, (res - cost) / (risk / e), side)); busy_until = j + 1; i += 1
    return pd.DataFrame(out, columns=["t", "ret", "R", "side"]).set_index("t")

def st(t, a, b):
    x = t[(t.index >= a) & (t.index < b)]
    if len(x) < 8: return {"n": len(x)}
    pf = x.ret[x.ret > 0].sum() / -x.ret[x.ret < 0].sum(); y = x.R.groupby(x.index.year).sum()
    return {"n": len(x), "win%": round((x.ret > 0).mean() * 100), "avgR": round(x.R.mean(), 2), "PF": round(pf, 2),
            "sumR": round(x.R.sum(), 1), "+yrs": f"{(y > 0).sum()}/{len(y)}"}

for tf in ("daily", "4h"):
    print(f"\n=== {tf} ===")
    rows = []; allt = {1.4: [], 2.0: []}
    for t, c in M.items():
        d = get(t) if tf == "daily" else get(t, "730d", "1h").resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
        for rr in (1.4, 2.0):
            tr = run(d, c, rr); allt[rr].append(tr)
            r = {"mkt": t, "RR": rr}
            if tf == "daily":
                for a, b, lab in (("2000", "2022", "06-21"), ("2022", "2100", "22-now")):
                    r.update({f"{k}|{lab}": v for k, v in st(tr, a, b).items()})
            else:
                r.update(st(tr, "2000", "2100"))
            rows.append(r)
    print(pd.DataFrame(rows).to_string(index=False))
    for rr in (1.4, 2.0):
        a = pd.concat(allt[rr]).sort_index()
        print(f"ALL MARKETS RR {rr}: ", st(a, "2000", "2022") if tf == "daily" else "", "|", st(a, "2022", "2100") if tf == "daily" else st(a, "2000", "2100"))
