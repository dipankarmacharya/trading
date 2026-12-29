"""Honest machine-learning test: can a gradient-boosting model predict USDJPY / BTC 1-hour bars better than chance after costs?
Walk-forward: model trained only on earlier years (1-week gap), tested on each later year it has never seen.
Baselines: logistic regression, and the same model trained on shuffled labels (placebo)."""
import gzip, io, json, time, zipfile, urllib.request, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score

UA = {"User-Agent": "curl/8.5.0"}
def get(url, tries=4):
    for k in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40).read()
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(2 + 2 * k)
def fxcm(pair):
    def wk(a):
        raw = get(f"https://candledata.fxcorporate.com/H1/{pair}/{a[0]}/{a[1]}.csv.gz")
        return pd.read_csv(io.BytesIO(gzip.decompress(raw))) if raw else None
    with ThreadPoolExecutor(8) as ex:
        parts = [p for p in ex.map(wk, [(y, w) for y in range(2015, 2027) for w in range(1, 54)]) if p is not None and len(p)]
    d = pd.concat(parts); d.index = pd.to_datetime(d.DateTime, format="%m/%d/%Y %H:%M:%S.%f", utc=True)
    d = d.sort_index(); d = d[~d.index.duplicated()]
    out = pd.DataFrame({k: (d["Bid" + k] + d["Ask" + k]) / 2 for k in ("Open", "High", "Low", "Close")})
    out["spread"] = d.AskClose - d.BidClose
    return out.rename(columns=str.lower)
def binance(sym, start="2018-01-01"):
    t = int(pd.Timestamp(start, tz="UTC").timestamp() * 1000); rows = []
    while True:
        raw = get(f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1h&startTime={t}&limit=1000")
        r = json.loads(raw) if raw else []
        if not r: break
        rows += r; t = r[-1][0] + 3600_000
        if len(r) < 1000: break
    d = pd.DataFrame(rows).iloc[:, :6].astype(float); d.columns = ["t", "open", "high", "low", "close", "volume"]
    d.index = pd.to_datetime(d.t, unit="ms", utc=True); return d.drop(columns="t")
def funding():
    parts = []
    for m in pd.period_range("2020-01", pd.Timestamp.utcnow().strftime("%Y-%m"), freq="M"):
        raw = get(f"https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-{m}.zip", 2)
        if not raw: continue
        z = zipfile.ZipFile(io.BytesIO(raw)); f = pd.read_csv(z.open(z.namelist()[0]))
        tcol = [c for c in f.columns if "time" in c.lower()][0]; rcol = [c for c in f.columns if "rate" in c.lower()][-1]
        if not str(f[tcol].iloc[0]).isdigit(): f = pd.read_csv(z.open(z.namelist()[0]), header=None, names=[tcol, "x", rcol])
        parts.append(pd.Series(f[rcol].astype(float).values, index=pd.to_datetime(f[tcol].astype("int64"), unit="ms", utc=True)))
    return pd.concat(parts).sort_index() if parts else None

def feats(d, extra=None):
    c, h, l = d.close, d.high, d.low; r = np.log(c).diff()
    F = pd.DataFrame(index=d.index)
    for k in (1, 2, 4, 8, 24, 72, 120, 240): F[f"ret{k}"] = np.log(c / c.shift(k))
    for k in (24, 120, 480): F[f"vol{k}"] = r.rolling(k).std()
    F["volratio"] = F.vol24 / F.vol480
    for k in (24, 120, 480):
        hh, ll = h.rolling(k).max(), l.rolling(k).min(); F[f"pos{k}"] = (c - ll) / (hh - ll)
    for k in (20, 50, 200): F[f"ema{k}"] = (c / c.ewm(span=k).mean() - 1) / F.vol120
    g = r.clip(lower=0).ewm(alpha=1/14).mean(); b = (-r.clip(upper=0)).ewm(alpha=1/14).mean(); F["rsi"] = g / (g + b)
    F["range1"] = (h - l) / c / F.vol120; F["body1"] = (c - d.open) / (h - l + 1e-12)
    hr = d.index.hour; F["hs"] = np.sin(2 * np.pi * hr / 24); F["hc"] = np.cos(2 * np.pi * hr / 24); F["dow"] = d.index.dayofweek
    # today's range so far vs. recent days, and break of the day's first 6 hours (session idea)
    day = d.index.normalize()
    F["dayhi"] = (c / h.groupby(day).cummax() - 1) / F.vol120; F["daylo"] = (c / l.groupby(day).cummin() - 1) / F.vol120
    if "volume" in d: F["vz"] = np.log(d.volume + 1) - np.log(d.volume + 1).rolling(480).mean()
    if extra is not None:
        for name, s in extra.items():
            s = s.reindex(d.index).ffill()
            if name.startswith("px_"):
                for k in (1, 4, 24, 120): F[f"{name}{k}"] = np.log(s / s.shift(k))
            else: F[name] = s; F[name + "_chg"] = s - s.shift(24)
    return F.replace([np.inf, -np.inf], np.nan)

def walk(name, d, F, H, cost_frac, first_test):
    fwd = np.log(d.close.shift(-H) / d.close)        # next-H-hour return from this bar's close
    data = F.assign(fwd=fwd).dropna()
    y = (data.fwd > 0).astype(int); X = data.drop(columns="fwd")
    years = sorted(set(data.index.year)); res = {m: [] for m in ("gbm", "logit", "placebo")}
    imp = None
    for Y in [yy for yy in years if yy >= first_test]:
        tr = data.index < pd.Timestamp(f"{Y}-01-01", tz="UTC") - pd.Timedelta(days=7); te = data.index.year == Y
        if tr.sum() < 5000 or te.sum() < 500: continue
        Xtr, ytr, Xte = X[tr], y[tr], X[te]
        m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.03, max_leaf_nodes=15, min_samples_leaf=200, l2_regularization=1.0, random_state=0).fit(Xtr, ytr)
        sc = StandardScaler().fit(Xtr); lg = LogisticRegression(max_iter=500, C=0.1).fit(sc.transform(Xtr), ytr)
        pl = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.03, max_leaf_nodes=15, min_samples_leaf=200, l2_regularization=1.0, random_state=0).fit(Xtr, ytr.sample(frac=1, random_state=Y).values)
        for k, p in (("gbm", m.predict_proba(Xte)[:, 1]), ("logit", lg.predict_proba(sc.transform(Xte))[:, 1]), ("placebo", pl.predict_proba(Xte)[:, 1])):
            res[k].append(pd.DataFrame({"p": p, "fwd": data.fwd[te].values, "y": y[te].values}, index=Xte.index))
        if Y == years[-1]:
            from sklearn.inspection import permutation_importance
            pi = permutation_importance(m, Xte.iloc[-3000:], y[te].iloc[-3000:], n_repeats=3, random_state=0, scoring="roc_auc")
            imp = pd.Series(pi.importances_mean, index=X.columns).sort_values(ascending=False).head(8)
    print(f"\n===== {name}: predict next {H}h direction, cost {cost_frac*1e4:.1f} bp round trip, test years {first_test}+ =====", flush=True)
    for k, parts in res.items():
        P = pd.concat(parts); auc = roc_auc_score(P.y, P.p); acc = ((P.p > .5) == P.y).mean()
        line = f"{k:8s} accuracy {acc*100:.1f}% AUC {auc:.3f} |"
        for mth in (0.02, 0.04, 0.06):
            # non-overlapping trades: take a signal, hold H bars, then look again
            tr_ = []; nxt = None
            for t, row in P.iterrows():
                if nxt is not None and t < nxt: continue
                if abs(row.p - .5) < mth: continue
                side = 1 if row.p > .5 else -1; tr_.append((t, side * row.fwd - cost_frac)); nxt = t + pd.Timedelta(hours=H)
            if len(tr_) < 20: line += f" m{mth}: n={len(tr_)} |"; continue
            T = pd.Series([x[1] for x in tr_], index=[x[0] for x in tr_])
            w, lo = T[T > 0].sum(), -T[T < 0].sum(); yr = T.groupby(T.index.year).sum()
            line += f" edge>{mth:.2f}: PF {w/lo:.2f} avg {T.mean()*1e4:+.1f}bp n={len(T)} losing yrs {(yr<0).sum()}/{len(yr)} |"
        print(line, flush=True)
    P = pd.concat(res["gbm"]);
    for mth in (0.04,):
        tr_ = []; nxt = None
        for t, row in P.iterrows():
            if nxt is not None and t < nxt: continue
            if abs(row.p - .5) < mth: continue
            side = 1 if row.p > .5 else -1; tr_.append((t, side * row.fwd - cost_frac)); nxt = t + pd.Timedelta(hours=H)
        if tr_:
            T = pd.Series([x[1] for x in tr_], index=[x[0] for x in tr_])
            print("  gbm edge>0.04 by year (bp total):", (T.groupby(T.index.year).sum() * 1e4).round(0).astype(int).to_dict())
    if imp is not None: print("  what the model leaned on most (last year):", imp.round(4).to_dict())

# ---------------- USDJPY ----------------
uj = fxcm("USDJPY"); eu = fxcm("EURUSD"); au = fxcm("AUDUSD")
print("USDJPY H1", len(uj), uj.index[0].date(), uj.index[-1].date(), "median spread", round(uj.spread.median(), 4), flush=True)
cost_uj = (uj.spread.median() + 0.006) / uj.close.median()          # full spread + 0.6 pip slippage, as a fraction
Fu = feats(uj, {"px_eur": eu.close, "px_aud": au.close})
for H in (1, 4, 24):
    walk("USDJPY", uj, Fu, H, cost_uj, 2018)

# ---------------- BTC ----------------
bt = binance("BTCUSDT"); et = binance("ETHUSDT"); fr = funding()
print("\nBTC 1h", len(bt), bt.index[0].date(), bt.index[-1].date(), "| funding points", 0 if fr is None else len(fr), flush=True)
ex = {"px_eth": et.close}
if fr is not None: ex["funding"] = fr
Fb = feats(bt, ex)
for H in (1, 4, 24):
    walk("BTC", bt, Fb, H, 0.0006, 2021)        # 6 bp round trip (spread + slippage on a CFD)
