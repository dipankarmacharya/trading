"""Concretum Research papers.
A) 'Catching Crypto Trends' (Zarattini et al., SSRN 5209907): Donchian ensemble, lookbacks 5..360d, long when close = highest close
   of lookback, trailing stop = max(prev stop, channel midpoint), exit on close below stop; Combo = average of 9;
   weight = min(25%/vol90, 200%). Cost 10 bps/turnover (+25 bps CFD check). vs current bot (BTC above SMA50) and buy & hold.
B) 'Beat the Market' (SSRN 4824172): SPY noise area = 14-day mean |move from 9:30 open| per time of day; bands from
   max/min(open, prev close); checks on the half hour (here: hourly bars, Yahoo 730d = mostly AFTER the paper's sample);
   long above / short below; trailing stop max(band, VWAP); flat at 16:00; size min(4, 2%/daily vol14)."""
import time, json, urllib.request, numpy as np, pandas as pd, yfinance as yf

def klines(sym, interval="1d", start="2017-08-01"):
    out, t = [], int(pd.Timestamp(start, tz="UTC").timestamp() * 1000); end = int(time.time() * 1000)
    while t < end:
        url = f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval={interval}&startTime={t}&limit=1000"
        rows = None
        for _ in range(3):
            try: rows = json.loads(urllib.request.urlopen(url, timeout=30).read()); break
            except Exception: time.sleep(2)
        if not rows: break
        out += rows; t = rows[-1][0] + 1
        if len(rows) < 1000: break
    d = pd.DataFrame(out, columns=list("tohlcv") + ["ct", "q", "n", "tb", "tq", "ig"])[list("tohlc")].astype(float)
    d.index = pd.to_datetime(d.t, unit="ms", utc=True).tz_localize(None); return d.drop(columns="t")

def stats(r, lab, ann=365, extra=""):
    r = r.dropna(); eq = (1 + r).cumprod(); yrs = len(r) / ann
    cagr = eq.iloc[-1] ** (1 / yrs) - 1; sh = r.mean() / r.std() * np.sqrt(ann) if r.std() > 0 else 0
    print(f"  {lab:42s} CAGR {cagr*100:6.1f}%  vol {r.std()*np.sqrt(ann)*100:5.1f}%  Sharpe {sh:5.2f}  maxDD {(eq/eq.cummax()-1).min()*100:6.1f}% {extra}")

# ---------------- A) crypto trend ----------------
print("=== A) Catching Crypto Trends: Donchian combo (long-only, daily, Binance from Aug 2017) ===")
LB = [5, 10, 20, 30, 60, 90, 150, 250, 360]
def donch_pos(c, L):
    hi, lo = c.rolling(L).max(), c.rolling(L).min(); mid = (hi + lo) / 2
    pos = np.zeros(len(c)); stop = np.nan; inpos = False
    for i in range(L, len(c)):
        if inpos:
            stop = max(stop, mid.iloc[i])
            if c.iloc[i] < stop: inpos = False
        elif c.iloc[i] >= hi.iloc[i]: inpos = True; stop = mid.iloc[i]
        pos[i] = inpos
    return pd.Series(pos, c.index)
def strat(c, pos, cost, vol_size=True):
    ret = c.pct_change(); vol = ret.rolling(90).std() * np.sqrt(365)
    w = (0.25 / vol).clip(upper=2.0) if vol_size else 1.0
    tgt = (pos * w).fillna(0)
    held = tgt.copy()                                            # 20% threshold only on vol resizing
    if vol_size:
        h = 0.0; out = []
        for p, t in zip(pos.fillna(0).values, tgt.values):
            if p == 0: h = 0.0
            elif h == 0 or abs(t - h) / max(h, 1e-9) > 0.2: h = t
            out.append(h)
        held = pd.Series(out, c.index)
    r = held.shift(1) * ret - held.diff().abs().fillna(0) * cost
    return r, held
coins = {k: klines(k).c for k in ("BTCUSDT", "ETHUSDT")}
for k, c in coins.items():
    print(f"\n {k}  {c.index[0].date()} -> {c.index[-1].date()}")
    combo = sum(donch_pos(c, L) for L in LB) / len(LB)
    sma = (c > c.rolling(50).mean()).astype(float)
    stats(c.pct_change(), "buy & hold")
    for cost in (.001, .0025):
        r, h = strat(c, combo, cost); ch = (h.diff().abs() > 1e-9).sum() / (len(c) / 365)
        stats(r, f"Donchian COMBO vol-sized, cost {cost*1e4:.0f}bp", extra=f"| size changes {ch:.0f}/yr, avg exposure {h.mean():.2f}x")
    stats(strat(c, combo, .0025, False)[0], "Donchian COMBO unlevered 1x, cost 25bp")
    stats(strat(c, sma, .0025, False)[0], "CURRENT BOT: above SMA50, 1x, cost 25bp")
    stats(strat(c, sma, .0025, True)[0], "SMA50 with same vol sizing, cost 25bp")
    r, _ = strat(c, combo, .0025); rs, _ = strat(c, sma, .0025, True)
    for a, b in (("2017", "2021-12-31"), ("2022", "2030")):
        stats(r[a:b], f"   COMBO vol-sized {a[:4]}-{b[:4] if b<'2030' else 'now'}"); stats(rs[a:b], f"   SMA50 vol-sized {a[:4]}-{b[:4] if b<'2030' else 'now'}")
    print("   COMBO by year %:", " ".join(f"{y}:{v*100:+.0f}" for y, v in r.groupby(r.index.year).apply(lambda x: (1+x).prod()-1).items()))
    print("   SMA50 by year %:", " ".join(f"{y}:{v*100:+.0f}" for y, v in rs.groupby(rs.index.year).apply(lambda x: (1+x).prod()-1).items()))
    print("   correlation COMBO vs SMA50 daily returns:", round(r.corr(rs), 2))

# ---------------- B) Beat the Market ----------------
print("\n\n=== B) Beat the Market: intraday noise-area momentum (hourly approximation, ~2 years) ===")
def btm(tk, cost, lev=True, vwap=True):
    h = yf.download(tk, period="730d", interval="1h", progress=False, auto_adjust=False, prepost=False)
    dd = yf.download(tk, period="5y", interval="1d", progress=False, auto_adjust=False)
    for x in (h, dd):
        if isinstance(x.columns, pd.MultiIndex): x.columns = x.columns.get_level_values(0)
    h.index = h.index.tz_convert("America/New_York"); h = h[(h.index.hour * 60 + h.index.minute >= 570) & (h.index.hour < 16)]
    h["day"] = h.index.normalize().tz_localize(None); h["tod"] = h.index.strftime("%H:%M")
    dclose = dd.Close; dvol = dclose.pct_change().rolling(14).std()
    op = h.groupby("day").Open.first()
    h["mv"] = (h.Close / h.day.map(op) - 1).abs()
    sig = h.pivot_table(index="day", columns="tod", values="mv").shift(1).rolling(14, min_periods=14).mean()
    days = sorted(h.day.unique()); daily = []
    for day in days:
        g = h[h.day == day]
        if day not in sig.index or sig.loc[day].isna().any() or len(g) < 6: continue
        prev = dclose[dclose.index < day]
        if len(prev) < 20: continue
        pc, o = float(prev.iloc[-1]), float(g.Open.iloc[0]); v = float(dvol[dvol.index < day].iloc[-1])
        size = min(4, 0.02 / v) if lev else 1.0
        tp = (g.High + g.Low + g.Close) / 3; vw = (tp * g.Volume).cumsum() / g.Volume.cumsum()
        pos, r, P = 0, 0.0, g.Close.values
        for k in range(len(g)):
            s = sig.loc[day, g.tod.iloc[k]]; U = max(o, pc) * (1 + s); Lw = min(o, pc) * (1 - s)
            if k > 0: r += pos * (P[k] / P[k-1] - 1) * size
            if k == len(g) - 1: break                                     # 15:30 bar close = 16:00 -> flat
            new = pos
            if pos == 1 and P[k] < (max(U, vw.iloc[k]) if vwap else U): new = 0
            if pos == -1 and P[k] > (min(Lw, vw.iloc[k]) if vwap else Lw): new = 0
            if new == 0: new = 1 if P[k] > U else -1 if P[k] < Lw else 0
            r -= abs(new - pos) * cost * size; pos = new
        r -= abs(pos) * cost * size
        daily.append((day, r))
    return pd.Series(dict(daily)).sort_index()
for tk, nm in (("SPY", "SPY = US500 (paper's market)"), ("QQQ", "QQQ = US100"), ("GLD", "GLD = gold")):
    try:
        for cost in (.0001, .0002):
            r = btm(tk, cost); stats(r, f"{nm}, 2%/vol size max 4x, cost {cost*1e4:.0f}bp/side", ann=252,
                                      extra=f"| days traded {(r != 0).mean()*100:.0f}%")
        r1 = btm(tk, .0001, lev=False); stats(r1, f"{nm}, unlevered 1x, 1bp", ann=252)
        stats(btm(tk, .0001, vwap=False), f"{nm}, band stop only (no VWAP), 1bp", ann=252)
        print("     by half-year %:", " ".join(f"{p}:{v*100:+.1f}" for p, v in r.groupby([f'{d.year}H{1 if d.month<7 else 2}' for d in r.index]).apply(lambda x: (1+x).prod()-1).items()))
    except Exception as ex: print(nm, "FAILED", ex)
