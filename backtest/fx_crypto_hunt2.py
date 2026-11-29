"""Hunt 2 (new ideas only).
FX: (1) London breakout of the Asian range (hourly ~2y), (2) daily RSI2 mean reversion on 11 pairs, (3) weekly cross-sectional
reversal of USD pairs, (4) S&P 500 day -> next-day AUDJPY/USDJPY (risk-on lead-lag).
Crypto: (5) Larry Williams volatility breakout (daily), (6) cross-sectional momentum across 8 coins, (7) BTC weekend move ->
Monday Nasdaq, (8) Bollinger squeeze breakout."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250)
def dl(t, **k):
    d = yf.download(t, auto_adjust=False, progress=False, **k)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    return d.dropna(subset=["Close"])
def daily(t, start="2004-01-01"):
    d = dl(t, start=start); d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d
def sh(x, ann=252): return x.mean() / x.std() * np.sqrt(ann) if x.std() > 0 else 0
def per(x, a, b, ann=252):
    x = x[(x.index >= a) & (x.index < b)]; e = (1 + x).cumprod()
    return f"Sharpe {sh(x,ann):5.2f} ret {x.mean()*ann*100:5.1f}%/yr DD {(e/e.cummax()-1).min()*100:4.0f}%"
def tst(t, a=None, b=None):
    if a: t = t[(t.index >= a) & (t.index < b)]
    if len(t) < 8: return f"n={len(t)}"
    pf = t[t > 0].sum() / -t[t < 0].sum() if (t < 0).any() else 99
    return f"n={len(t):4d} avg {t.mean()*1e4:+6.1f}bp win {(t>0).mean()*100:3.0f}% PF {pf:4.2f}"
MAJ = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD"]; CRS = ["EURJPY", "GBPJPY", "AUDJPY", "EURGBP"]
COST = {p: 1.5e-4 for p in MAJ} | {p: 3e-4 for p in CRS}

print("=== (1) LONDON BREAKOUT: Asian range 00-07 UTC, first hourly close outside it 07-12 UTC, exit 20 UTC or opposite side ===")
for p in ["EURUSD", "GBPUSD", "USDJPY", "EURJPY", "GBPJPY", "AUDUSD"]:
    h = dl(p + "=X", period="730d", interval="1h"); h.index = h.index.tz_convert("UTC")
    res = {"both": [], "with": [], "fade": []}
    for day, g in h.groupby(h.index.date):
        if pd.Timestamp(day).weekday() > 4: continue
        a = g[g.index.hour < 7]; s = g[(g.index.hour >= 7) & (g.index.hour < 20)]
        if len(a) < 5 or len(s) < 10: continue
        hi, lo = a.High.max(), a.Low.min(); rng = hi / lo - 1
        for ts, bar in s[s.index.hour < 12].iterrows():
            d = 1 if bar.Close > hi else -1 if bar.Close < lo else 0
            if d == 0: continue
            e = bar.Close; rest = s[s.index > ts]; ex = rest.Close.iloc[-1] if len(rest) else e
            stop = lo if d == 1 else hi
            hit = rest[(rest.Low <= stop)] if d == 1 else rest[(rest.High >= stop)]
            if len(hit): ex = stop
            r = d * (ex / e - 1) - COST[p]; res["both"].append((pd.Timestamp(day), r)); res["fade"].append((pd.Timestamp(day), -r - 2 * COST[p]))
            break
    t = pd.Series(dict(res["both"])); f = pd.Series(dict(res["fade"])); half = t.index[len(t) // 2]
    print(f"  {p}: breakout {tst(t)} | 1st yr {tst(t[t.index<half])} | 2nd yr {tst(t[t.index>=half])} || fade {tst(f)}")

print("\n=== (2) FX DAILY RSI(2) MEAN REVERSION: <10 buy / >90 sell, exit RSI crosses 50 or 5 days ===")
FX = {p: daily(p + "=X") for p in MAJ + CRS}
def rsi2(c):
    d = c.diff(); u = d.clip(lower=0).ewm(alpha=.5, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=.5, adjust=False).mean()
    return 100 - 100 / (1 + u / dn)
port = []
for lo_, hi_ in ((10, 90), (5, 95)):
    allr = []
    for p, d in FX.items():
        c = d.Close; r = rsi2(c).values; v = c.values; pos = np.zeros(len(c)); i = 0
        while i < len(c) - 1:
            s = 1 if r[i] < lo_ else -1 if r[i] > hi_ else 0
            if s == 0: i += 1; continue
            j = i + 1
            while j < len(c) - 1 and j - i < 5 and not (s == 1 and r[j] > 50) and not (s == -1 and r[j] < 50): j += 1
            pos[i + 1:j + 1] = s; i = j
        ps = pd.Series(pos, c.index); x = ps * c.pct_change().fillna(0) - ps.diff().abs().fillna(0) * COST[p] / 2
        allr.append(x.rename(p))
        if lo_ == 10: print(f"  {p}: 08-21 {per(x,'2008','2022')} | 22-now {per(x,'2022','2100')}")
    pf_ = pd.concat(allr, axis=1).fillna(0).mean(axis=1)
    print(f"  >> equal-weight all 11 pairs (RSI {lo_}/{hi_}): 08-21 {per(pf_,'2008','2022')} | 22-now {per(pf_,'2022','2100')}")

print("\n=== (3) WEEKLY FX REVERSAL: rank 7 USD pairs (as foreign-vs-USD) by last week's return, buy 2 worst / sell 2 best, hold 1 week ===")
px = pd.DataFrame({p: (1 / FX[p].Close if p.startswith("USD") else FX[p].Close) for p in MAJ}).dropna()
wk = px.resample("W-FRI").last().pct_change()
for k in (1, 2):
    rk = wk.rank(axis=1); sig = (rk <= k).astype(int) - (rk > 7 - k).astype(int)
    r = (sig.shift(1) * wk).sum(axis=1) / (2 * k) - 1.5e-4 * 2
    print(f"  top/bottom {k}: 08-21 {per(r,'2008','2022',52)} | 22-now {per(r,'2022','2100',52)}")
    r2 = -(sig.shift(1) * wk).sum(axis=1) / (2 * k) - 3e-4
    print(f"     (opposite = weekly momentum): 08-21 {per(r2,'2008','2022',52)} | 22-now {per(r2,'2022','2100',52)}")

print("\n=== (4) S&P 500 DAY -> NEXT FX DAY (FX day is the next calendar trading day after the US close) ===")
spx = daily("^GSPC").Close.pct_change()
for p in ["AUDJPY", "USDJPY", "AUDUSD", "EURUSD"]:
    fx = FX[p].Close.pct_change(); nxt = fx.shift(-1)
    df = pd.concat([spx.rename("s"), nxt.rename("f")], axis=1).dropna()
    for a, b in (("2008", "2022"), ("2022", "2100")):
        z = df[(df.index >= a) & (df.index < b)]
        up, dn = z.f[z.s > .01].mean() * 1e4, z.f[z.s < -.01].mean() * 1e4
        x = np.sign(z.s) * z.f - COST[p] if p in COST else 0
        print(f"  {p} {a}-{b[:4]}: corr {z.s.corr(z.f):+.3f} | after SPX>+1%: {up:+.1f}bp  after SPX<-1%: {dn:+.1f}bp | follow-sign Sharpe {sh(x):.2f}")

print("\n=== (5) CRYPTO VOLATILITY BREAKOUT (Larry Williams): buy if price reaches open + k x yesterday's range, sell at the day's close ===")
CR = {t: daily(t, "2014-01-01") for t in ["BTC-USD", "ETH-USD"]}
for t, d in CR.items():
    cost = 1e-3 if t == "BTC-USD" else 1.5e-3; rg = (d.High - d.Low).shift()
    for k in (0.3, 0.5, 0.7):
        for filt in (False, True):
            ent = d.Open + k * rg; hit = d.High >= ent
            if filt: hit &= (d.Close.shift() > d.Close.rolling(50).mean().shift())
            tr = (d.Close / ent - 1 - cost)[hit]
            print(f"  {t} k={k} {'trend-filter' if filt else 'no filter   '}: to-2021 {tst(tr,'2015','2022')} | 2022-now {tst(tr,'2022','2100')}")

print("\n=== (6) CRYPTO CROSS-SECTIONAL MOMENTUM: weekly, 8 coins, hold the top 3 by 4-week return (only when BTC > 50d SMA) ===")
coins = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "LTC-USD", "BNB-USD", "ADA-USD", "DOGE-USD"]
C = pd.DataFrame({c: daily(c, "2017-01-01").Close for c in coins}).dropna(how="all")
W = C.resample("W-SUN").last(); wr = W.pct_change(); mom = W.pct_change(4)
btc_on = (C["BTC-USD"] > C["BTC-USD"].rolling(50).mean()).resample("W-SUN").last()
for top in (2, 3):
    rk = mom.rank(axis=1, ascending=False); pick = (rk <= top).astype(float).where(mom.notna(), 0)
    pick = pick.mul(btc_on.astype(float), axis=0)
    r = (pick.shift(1) * wr).sum(axis=1) / top - pick.diff().abs().sum(axis=1).shift(1).fillna(0) / top * 1.5e-3
    base = 0.5 * (wr["BTC-USD"] + wr["ETH-USD"]) * btc_on.shift(1).astype(float)
    print(f"  top {top}: to-2021 {per(r,'2018','2022',52)} | 2022-now {per(r,'2022','2100',52)}")
print(f"  compare BTC+ETH held when BTC in trend: to-2021 {per(base,'2018','2022',52)} | 2022-now {per(base,'2022','2100',52)}")

print("\n=== (7) BTC WEEKEND MOVE (Fri->Sun close) -> MONDAY NASDAQ 100 (Mon open->close and Fri close->Mon close) ===")
b = CR["BTC-USD"].Close; nd = daily("^NDX")
rows = []
for mon in nd.index[nd.index.weekday == 0]:
    fri, sun = mon - pd.Timedelta(days=3), mon - pd.Timedelta(days=1)
    if fri not in b.index or sun not in b.index or fri not in nd.index: continue
    rows.append((mon, b[sun] / b[fri] - 1, nd.Close[mon] / nd.Open[mon] - 1, nd.Close[mon] / nd.Close[fri] - 1))
z = pd.DataFrame(rows, columns=["d", "btc", "oc", "cc"]).set_index("d")
for a, bb in (("2015", "2022"), ("2022", "2100")):
    q = z[(z.index >= a) & (z.index < bb)]
    print(f"  {a}-{bb[:4]} n={len(q)}: corr(BTC wknd, Mon open->close) {q.btc.corr(q.oc):+.3f}, (Fri->Mon close) {q.btc.corr(q.cc):+.3f} | "
          f"Mon o->c after BTC wknd >+3%: {q.oc[q.btc>.03].mean()*1e4:+.0f}bp (n={(q.btc>.03).sum()}), < -3%: {q.oc[q.btc<-.03].mean()*1e4:+.0f}bp (n={(q.btc<-.03).sum()})")

print("\n=== (8) BOLLINGER SQUEEZE: 20d band width at a 120d low in the last 5 days, then close above upper band -> hold 10d (stop 10%) ===")
for t, d in CR.items():
    c = d.Close; m, s = c.rolling(20).mean(), c.rolling(20).std(); bw = 4 * s / m
    sq = (bw <= bw.rolling(120).min() * 1.05).rolling(5).max().astype(bool)
    sig = (sq & (c > m + 2 * s)).values; v = c.values; out = []; i = 200
    while i < len(v) - 2:
        if not sig[i]: i += 1; continue
        e = v[i + 1]; j = i + 1
        while j < len(v) - 1 and j - (i + 1) < 10 and v[j] > e * .9: j += 1
        out.append((c.index[i], v[j] / e - 1 - 2e-3)); i = j
    tr = pd.Series(dict(out), dtype=float)
    print(f"  {t}: to-2021 {tst(tr,'2015','2022')} | 2022-now {tst(tr,'2022','2100')}")
