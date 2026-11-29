"""From QS '8 quant strategies': Russell rebalancing, MFI mean reversion (overlap vs RSI2), Faber 3/10-month rotation (S&P + gold)."""
exec(open("backtest/multi.py").read().split("data = {}")[0])
import warnings; warnings.filterwarnings("ignore")
def dl(t, start="1995-01-01"):
    d = yf.download(t, start=start, auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d.dropna(subset=["Close"])

# 1) Russell rebalancing: buy open of first trading day after 23 June, sell open of first trading day of July (Nepal-practical: opens)
print("=== 1) RUSSELL 2000 RECONSTITUTION (^RUT, cost 5bp) ===")
r = dl("^RUT", "1990-01-01"); rows = []
for y in sorted(set(r.index.year)):
    d = r[r.index.year == y]
    a = d[(d.index.month == 6) & (d.index.day > 23)]; b = d[d.index.month == 7]
    if len(a) == 0 or len(b) == 0: continue
    e, x = a.Open.iloc[0], b.Open.iloc[0]
    if e <= 0 or e == a.Close.iloc[0] and False: continue
    rows.append((y, x / e - 1 - 5e-4, (b.index[0] - a.index[0]).days))
t = pd.DataFrame(rows, columns=["year", "ret", "days"]).set_index("year")
for a_, b_, lab in ((1990, 2015, "1990-2014"), (2015, 2100, "2015-now")):
    x = t.ret[(t.index >= a_) & (t.index < b_)]
    print(f"  {lab}: n={len(x)} avg {x.mean()*100:+.2f}% win {(x>0).mean()*100:.0f}% worst {x.min()*100:+.1f}%")
print("  last 10 years:", " ".join(f"{y}:{v*100:+.1f}" for y, v in t.ret.tail(10).items()))
same = []
for y in t.index:      # same-length random-ish benchmark: average return of all other ~5-day windows that year
    d = r[r.index.year == y]; w = (d.Open.shift(-5) / d.Open - 1).dropna(); same.append(w.mean())
print(f"  avg 5-day RUT return in the same years (any window): {np.mean(same)*100:+.2f}%")

# 2) MFI mean reversion on NAS100 (signals from QQQ volume), entries next open
print("\n=== 2) MFI MEAN REVERSION (QQQ volume, trade NAS100) ===")
q = dl("QQQ", "1999-06-01"); nd = get("^NDX").reindex(q.index).dropna(); q = q.reindex(nd.index)
tp = (q.High + q.Low + q.Close) / 3; mf = tp * q.Volume
def mfi(n):
    pos = mf.where(tp > tp.shift(), 0).rolling(n).sum(); neg = mf.where(tp < tp.shift(), 0).rolling(n).sum()
    return 100 - 100 / (1 + pos / neg.replace(0, np.nan))
O, L, C = nd.Open.values, nd.Low.values, nd.Close.values; sma = nd.Close.rolling(200).mean().values
def sim(sig, ex, maxd=10, trend=False):
    out = []; i = 200; n = len(nd)
    while i < n - 2:
        if not (sig[i] and (not trend or C[i] > sma[i])): i += 1; continue
        e = O[i + 1]; j = i + 1
        while True:
            if L[j] <= e * .95: px = min(O[j], e * .95); j += 1; break
            if ex[j] or j - i >= maxd or j >= n - 2: px = O[j + 1]; j += 1; break
            j += 1
        out.append((nd.index[i], px / e - 1 - 3e-4, j - i, 1)); i = j
    return trades_df(out)
book = rsi2(nd, 3e-4); bd = set(book.index)
rows = []
for n_ in (2, 3, 5, 14):
    m = mfi(n_).values
    for lo, hi in ((10, 80), (20, 80), (20, 50)):
        for tr_ in (False, True):
            t_ = sim(m < lo, m > hi, trend=tr_)
            rr = row("^NDX", f"MFI{n_}<{lo} exit>{hi}{' +trend' if tr_ else ''}", t_, nd)
            rr["near RSI2"] = f"{sum(any(abs((a-b).days)<=3 for b in bd) for a in t_.index)}/{len(t_)}"
            rows.append(rr)
print(pd.DataFrame(rows).drop(columns=["mkt"]).to_string(index=False))

# 3) Faber 3/10 monthly on S&P and gold
print("\n=== 3) FABER 3-MONTH vs 10-MONTH AVERAGE, MONTHLY (S&P 500 + gold) ===")
sp = dl("^GSPC", "1990-01-01").Close.resample("ME").last(); gd = dl("GC=F", "2000-09-01").Close.resample("ME").last()
P = pd.concat([sp.rename("SPX"), gd.rename("GOLD")], axis=1).dropna()
ret = P.pct_change(); sig = (P.rolling(3).mean() > P.rolling(10).mean()).shift(1)
w = sig.div(sig.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)    # split equity over the assets that are 'on'
strat = (w * ret).sum(axis=1) - w.diff().abs().sum(axis=1) * 3e-4; bh = ret.mean(axis=1)
for a_, b_, lab in (("2001", "2015-07", "2001-mid2015"), ("2015-07", "2100", "mid2015-now (after publication)")):
    s = strat[(strat.index >= a_) & (strat.index < b_)]; b = bh[(bh.index >= a_) & (bh.index < b_)]
    def cg(x): return ((1 + x).prod() ** (12 / len(x)) - 1) * 100
    def dd(x): e = (1 + x).cumprod(); return (e / e.cummax() - 1).min() * 100
    print(f"  {lab}: rotation {cg(s):.1f}%/yr DD {dd(s):.0f}% Sharpe {s.mean()/s.std()*np.sqrt(12):.2f} | 50/50 buy&hold {cg(b):.1f}%/yr DD {dd(b):.0f}% Sharpe {b.mean()/b.std()*np.sqrt(12):.2f}")
