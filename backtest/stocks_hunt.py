"""Guru stock setups on individual US stocks (current S&P 500 + Nasdaq-100 members, daily, 2006-2026, Yahoo).
Current members = survivorship bias (dead companies missing), so every setup is compared with RANDOM ENTRIES
in the same stocks using the SAME exit rule; only the excess over random counts.
 S1 Qullamaggie breakout : +30% in 60d, ADR>=3%, 10-day range <=15% (tight), close breaks the 10-day high, above SMA50.
                           stop = low of breakout day, exit when close < EMA10 (trail), max 60 days
 S2 Episodic pivot       : gap up >=10% on volume >=2x 50-day avg, close above SMA50; buy the close, stop = day low, exit close<EMA10
 S3 Connors stock pullback: close > SMA200 and RSI2 < 5 -> buy close, sell first close > SMA5 (max 10d)
 S4 52-week-high breakout : first close at a 252-day high in 20+ days, above SMA50 -> hold, exit close < EMA20 (max 60d)
 S5 Minervini template    : price>SMA50>SMA150>SMA200, SMA200 rising 1m, within 25% of 52w high, >30% above 52w low,
                           close breaks 20-day high -> stop 8% below, exit close<SMA50 (max 60d)
Costs 0.2% round trip (CFD spread/commission); overnight financing not included (noted)."""
import io, time, numpy as np, pandas as pd, yfinance as yf, warnings, urllib.request
warnings.filterwarnings("ignore")
def wiki(url, col):
    html = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read().decode()
    for t in pd.read_html(io.StringIO(html)):
        if col in t.columns: return t[col].astype(str).str.replace(".", "-", regex=False).tolist()
    return []
tick = sorted(set(wiki("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", "Symbol") + wiki("https://en.wikipedia.org/wiki/Nasdaq-100", "Ticker")))
print("tickers", len(tick), flush=True)
data = {}
for i in range(0, len(tick), 50):
    chunk = tick[i:i + 50]
    for k in range(3):
        try:
            x = yf.download(chunk, start="2005-01-01", progress=False, auto_adjust=True, group_by="ticker", threads=True); break
        except Exception: time.sleep(5)
    for s in chunk:
        try:
            d = x[s].dropna()
            if len(d) > 300: data[s] = d
        except Exception: pass
print("stocks with data", len(data), flush=True)
COST = .002
def rsi(c, n):
    dl = c.diff(); up = dl.clip(lower=0).ewm(alpha=1/n, adjust=False).mean(); dn = (-dl.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)
def exits(O, H, L, C, i, stop, rule, ma, maxh):
    for j in range(i + 1, min(len(C), i + maxh + 1)):
        if stop is not None and L[j] <= stop: return (min(O[j], stop) / C[i] - 1), j
        if rule == "below" and C[j] < ma[j]: return C[j] / C[i] - 1, j
        if rule == "above" and C[j] > ma[j]: return C[j] / C[i] - 1, j
    j = min(len(C) - 1, i + maxh); return C[j] / C[i] - 1, j
res = {k: [] for k in ("S1", "S2", "S3", "S4", "S5")}; plc = {k: [] for k in res}
rng = np.random.default_rng(0)
SPEC = {"S1": ("below", "e10", 60), "S2": ("below", "e10", 60), "S3": ("above", "s5", 10), "S4": ("below", "e20", 60), "S5": ("below", "s50", 60)}
for s, d in data.items():
    O, H, L, C, V = (d[c].values for c in ("Open", "High", "Low", "Close", "Volume"))
    c = d.Close
    ma = {"e10": c.ewm(span=10, adjust=False).mean().values, "e20": c.ewm(span=20, adjust=False).mean().values,
          "s5": c.rolling(5).mean().values, "s50": c.rolling(50).mean().values}
    s50, s150, s200 = c.rolling(50).mean(), c.rolling(150).mean(), c.rolling(200).mean()
    adr = ((d.High / d.Low - 1).rolling(20).mean())
    hi10 = d.High.rolling(10).max().shift(1); lo10 = d.Low.rolling(10).min().shift(1)
    sig = {}
    sig["S1"] = ((c / c.shift(60) - 1 >= .30) & (adr >= .03) & ((hi10 - lo10) / c <= .15) & (c > hi10) & (c > s50))
    gap = d.Open / c.shift(1) - 1
    sig["S2"] = (gap >= .10) & (d.Volume >= 2 * d.Volume.rolling(50).mean().shift(1)) & (c > s50)
    sig["S3"] = (c > s200) & (rsi(c, 2) < 5)
    h252 = d.High.rolling(252).max()
    newhi = c >= h252.shift(1); sig["S4"] = newhi & (~newhi.shift(1).rolling(20).max().fillna(0).astype(bool)) & (c > s50)
    tmpl = (c > s50) & (s50 > s150) & (s150 > s200) & (s200 > s200.shift(21)) & (c >= .75 * h252) & (c >= 1.3 * d.Low.rolling(252).min())
    sig["S5"] = tmpl & (c > d.High.rolling(20).max().shift(1))
    for k, sg in sig.items():
        rule, mk, mh = SPEC[k]; busy = -1
        idx = np.where(sg.fillna(False).values)[0]; idx = idx[idx >= 252]
        n_taken = 0
        for i in idx:
            if i <= busy or i >= len(C) - 2: continue
            stop = L[i] if k in ("S1", "S2") else (C[i] * .92 if k == "S5" else None)
            r, j = exits(O, H, L, C, i, stop, rule, ma[mk], mh)
            res[k].append((d.index[i], s, r - COST, j - i)); busy = j; n_taken += 1
        # placebo: same number of random entry days in this stock, same exit logic (stop = that day's low / 8%)
        cand = np.arange(252, len(C) - 2)
        for i in rng.choice(cand, min(n_taken, len(cand)), replace=False):
            stop = L[i] if k in ("S1", "S2") else (C[i] * .92 if k == "S5" else None)
            r, j = exits(O, H, L, C, i, stop, rule, ma[mk], mh); plc[k].append((d.index[i], s, r - COST, j - i))
names = {"S1": "Qullamaggie breakout", "S2": "Episodic pivot (gap>=10%)", "S3": "Connors RSI2 stock pullback", "S4": "52-week-high breakout", "S5": "Minervini trend template"}
def st(x):
    x = np.asarray(x)
    if len(x) < 20: return f"n={len(x)}"
    w, l = x[x > 0].sum(), -x[x < 0].sum()
    return f"n={len(x):5d} win {np.mean(x>0)*100:3.0f}% avg {x.mean()*100:+.2f}% PF {w/l:4.2f}"
mid = pd.Timestamp("2016-01-01")
print("\n=== results per trade (after 0.2% cost) vs RANDOM entries in the same stocks with the same exits ===")
for k in res:
    t = pd.DataFrame(res[k], columns=["t", "s", "r", "days"]); p = pd.DataFrame(plc[k], columns=["t", "s", "r", "days"])
    t["t"] = pd.to_datetime(t.t).dt.tz_localize(None); p["t"] = pd.to_datetime(p.t).dt.tz_localize(None)
    print(f"\n{names[k]}  (avg hold {t.days.mean():.0f} days)")
    for lab, sel_t, sel_p in (("2006-2015", t.t < mid, p.t < mid), ("2016-2026", t.t >= mid, p.t >= mid), ("last 2 years", t.t >= t.t.max() - pd.Timedelta(days=730), p.t >= p.t.max() - pd.Timedelta(days=730))):
        a, b = t.r[sel_t].values, p.r[sel_p].values
        ex = a.mean() - b.mean() if len(a) and len(b) else np.nan
        se = np.sqrt(a.var() / max(len(a), 1) + b.var() / max(len(b), 1))
        print(f"  {lab:12s} setup {st(a)} | random {st(b)} | EXCESS {ex*100:+.2f}%/trade (t={ex/se:+.1f})")
    print("  setup by year (avg %/trade):", t.groupby(t.t.dt.year).r.mean().mul(100).round(2).to_dict())
