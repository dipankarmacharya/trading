"""Crypto guru idea: hold the strongest coins (momentum rotation), Binance daily 2018-2026.
Universe: 14 big coins listed on Binance since 2018 (survivorship bias: coins that died/delisted are missing).
Each Monday: rank by past L-day return, hold top K (equal weight) if its price > its 20d MA (else cash). Cost 0.1% per side.
Compare: equal-weight hold of all coins, BTC buy & hold, and RANDOM top-K picks (placebo)."""
import json, time, urllib.request, numpy as np, pandas as pd
COINS = ["BTC", "ETH", "BNB", "XRP", "ADA", "LTC", "LINK", "TRX", "XLM", "ETC", "BCH", "DOGE", "EOS", "NEO"]
def daily(sym):
    t0 = int(pd.Timestamp("2018-01-01", tz="UTC").timestamp() * 1000); rows = []
    while True:
        url = f"https://data-api.binance.vision/api/v3/klines?symbol={sym}USDT&interval=1d&startTime={t0}&limit=1000"
        for k in range(5):
            try: ch = json.loads(urllib.request.urlopen(url, timeout=30).read()); break
            except Exception: time.sleep(2 + k)
        else: return None
        if not ch: break
        rows += ch; t0 = ch[-1][0] + 86400_000
        if len(ch) < 1000: break
    s = pd.Series([float(r[4]) for r in rows], index=pd.to_datetime([r[0] for r in rows], unit="ms"))
    return s
P = pd.DataFrame({c: daily(c) for c in COINS}).sort_index()
P = P.loc["2018-06-01":]
print("coins", list(P.columns), P.index[0].date(), "->", P.index[-1].date(), flush=True)
R = P.pct_change()
mondays = P.index[P.index.dayofweek == 0]
def run(L=28, K=3, ma_filter=True, random_pick=False, rng=None):
    w = pd.DataFrame(0.0, index=P.index, columns=P.columns); prev = pd.Series(0.0, index=P.columns); cost = pd.Series(0.0, index=P.index)
    for i, m in enumerate(mondays):
        if m not in P.index: continue
        hist = P.loc[:m]
        if len(hist) < max(L, 20) + 1: continue
        ret = hist.iloc[-1] / hist.iloc[-1 - L] - 1
        ok = ret.dropna()
        if ma_filter: ok = ok[hist.iloc[-1][ok.index] > hist.iloc[-20:][ok.index].mean()]
        if random_pick: pick = list(rng.choice(ok.index, min(K, len(ok)), replace=False)) if len(ok) else []
        else: pick = list(ok.sort_values(ascending=False).index[:K])
        new = pd.Series(0.0, index=P.columns)
        if pick: new[pick] = 1 / K          # unfilled slots stay in cash
        nxt = mondays[i + 1] if i + 1 < len(mondays) else P.index[-1] + pd.Timedelta(days=1)
        sl = (P.index > m) & (P.index <= nxt)
        w.loc[sl] = new.values
        cost[P.index[P.index > m][0] if (P.index > m).any() else m] += (new - prev).abs().sum() * .001
        prev = new
    port = (w * R.fillna(0)).sum(axis=1) - cost
    return port
def stats(r, lab):
    r = r.dropna(); eq = (1 + r).cumprod(); yrs = len(r) / 365
    cagr = eq.iloc[-1] ** (1 / yrs) - 1; dd = (eq / eq.cummax() - 1).min()
    a = r[r.index < "2022-01-01"]; b = r[r.index >= "2022-01-01"]
    f = lambda x: ((1 + x).prod() ** (365 / max(len(x), 1)) - 1) * 100
    print(f"{lab:44s} CAGR {cagr*100:6.1f}% | maxDD {dd*100:6.1f}% | 2018-21 {f(a):6.1f}%/yr | 2022-26 {f(b):6.1f}%/yr | sharpe {r.mean()/r.std()*np.sqrt(365):.2f}")
    return cagr
stats(R["BTC"], "BTC buy & hold")
stats(R.mean(axis=1), "equal-weight all coins, hold")
for L in (14, 28, 56):
    for K in (1, 3):
        for mf in (True, False):
            stats(run(L, K, mf), f"rotation: past {L}d, top {K}, MA filter {mf}")
rng = np.random.default_rng(0); rc = [stats(run(28, 3, True, True, rng), "  random 3 (same MA filter)") for _ in range(5)]
