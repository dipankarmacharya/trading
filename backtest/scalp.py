"""Scalping hunt on FXCM 1-minute bid/ask data 2015-2026 (one pair per run: argv[1]).
Entries at the ask (long) / bid (short) at the next bar's open, exits on the opposite side of the book,
so the real spread is paid. Extra cost = max(0, retail floor - median FXCM spread). Stop checked before target."""
import sys, gzip, io, time, urllib.request, itertools, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
from numba import njit
PAIR = sys.argv[1]
PIP = .01 if PAIR.endswith("JPY") else .0001
FLOOR = {"EURUSD": 1.2, "USDJPY": 1.5, "GBPUSD": 1.6, "AUDUSD": 1.4}[PAIR]
def wk(a):
    y, w = a
    url = f"https://candledata.fxcorporate.com/m1/{PAIR}/{y}/{w}.csv.gz"
    for k in range(4):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl/8.5.0"}), timeout=30).read()
            return pd.read_csv(io.BytesIO(gzip.decompress(raw)))
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(2 + k)
import os
now = pd.Timestamp.utcnow()
if os.environ.get("SYNTH"):
    idx = pd.date_range("2019-01-01", "2022-06-01", freq="1min"); rng_ = np.random.default_rng(0)
    m = 1.1 + np.cumsum(rng_.normal(0, .00008, len(idx)))
    bo = m + rng_.normal(0, .00002, len(idx))
    parts = [pd.DataFrame({"DateTime": idx.strftime("%m/%d/%Y %H:%M:%S.%f"), "BidOpen": bo, "BidHigh": np.maximum(bo, m) + .00005, "BidLow": np.minimum(bo, m) - .00005, "BidClose": m,
                           "AskOpen": bo + .00003, "AskHigh": np.maximum(bo, m) + .00008, "AskLow": np.minimum(bo, m) - .00002, "AskClose": m + .00003})]
else:
  with ThreadPoolExecutor(6) as ex:
    parts = [p for p in ex.map(wk, [(y, w) for y in range(2015, now.year + 1) for w in range(1, 54)]) if p is not None and len(p)]
d = pd.concat(parts); d.index = pd.to_datetime(d.DateTime, format="%m/%d/%Y %H:%M:%S.%f", utc=True)
d = d.sort_index(); d = d[~d.index.duplicated()]; d = d[d.index.dayofweek < 5].drop(columns="DateTime")
spr = (d.AskClose - d.BidClose) / PIP
EXTRA = max(0.0, FLOOR - spr.median()) * PIP
print(f"{PAIR}: {len(d)} m1 bars {d.index[0].date()}..{d.index[-1].date()} median spread {spr.median():.2f} pips, extra cost {EXTRA/PIP:.2f} pips", flush=True)
bO, bH, bL, bC = (d[f"Bid{x}"].values for x in ("Open", "High", "Low", "Close"))
aO, aH, aL, aC = (d[f"Ask{x}"].values for x in ("Open", "High", "Low", "Close"))
mid = ((d.BidClose + d.AskClose) / 2)
hour = d.index.hour.values; minute = d.index.minute.values
yr = d.index.year.values

@njit(cache=True)
def sim(sig, bO, bH, bL, bC, aO, aH, aL, aC, tp, sl, maxhold, extra):
    n = len(sig); res = np.full(n, np.nan); i = 0
    while i < n - 1:
        s = sig[i]
        if s == 0: i += 1; continue
        j = i + 1
        if s > 0:
            e = aO[j]; st = e - sl; tg = e + tp
        else:
            e = bO[j]; st = e + sl; tg = e - tp
        r = np.nan; k = j
        while k < n and k - j < maxhold:
            if s > 0:
                if bL[k] <= st: r = st - e; break
                if bH[k] >= tg: r = tg - e; break
            else:
                if aH[k] >= st: r = e - st; break
                if aL[k] <= tg: r = e - tg; break
            k += 1
        if np.isnan(r):
            k = min(k, n - 1)
            r = (bC[k] - e) if s > 0 else (e - aC[k])
        res[i] = r - extra
        i = k + 1
    return res

def run(sig, tp, sl, mh):
    r = sim(sig.astype(np.int8), bO, bH, bL, bC, aO, aH, aL, aC, tp * PIP, sl * PIP, mh, EXTRA)
    m = ~np.isnan(r); return r[m] / PIP, yr[m]
GROSS_ADD = None
def gpf(rp, y):
    add = spr.median() + EXTRA / PIP; out = []
    for sel in (y <= 2020, y > 2020):
        x = rp[sel] + add
        w, l = x[x > 0].sum(), -x[x < 0].sum(); out.append(w / l if l and len(x) >= 100 else np.nan)
    return out
def score(rp, y):
    out = []
    for sel in (y <= 2020, y > 2020):
        x = rp[sel]
        if len(x) < 100: out.append((len(x), np.nan, np.nan)); continue
        w, l = x[x > 0].sum(), -x[x < 0].sum(); out.append((len(x), w / l if l else np.nan, x.mean()))
    return out

# ---------- indicators ----------
m5 = mid.resample("5min").last().dropna()
def to1(s5): return s5.reindex(d.index, method="ffill").values   # value of the last CLOSED 5m bar? -> shift 1
def ema(s, n): return s.ewm(span=n, adjust=False).mean()
def rsi(s, n):
    dlt = s.diff(); up = dlt.clip(lower=0).ewm(alpha=1/n, adjust=False).mean(); dn = (-dlt.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)
# 5m features, shifted so the 1m bar only sees completed 5m bars, and signals fire only on the last minute of a 5m bar
last_min = (minute % 5 == 4)
e9, e21 = ema(m5, 9), ema(m5, 21)
cross5 = np.sign(e9 - e21); cross5 = (cross5 - cross5.shift(1)).fillna(0) / 2          # +1 up-cross, -1 down-cross
bb_mid = m5.rolling(20).mean(); bb_sd = m5.rolling(20).std()
bb = np.where(m5 > bb_mid + 2 * bb_sd, -1, np.where(m5 < bb_mid - 2 * bb_sd, 1, 0))
bb = pd.Series(bb, index=m5.index)
hi5 = d.BidHigh.resample("5min").max().dropna(); lo5 = d.BidLow.resample("5min").min().dropna()
rng5 = (hi5 - lo5); atr5 = rng5.rolling(14).mean().shift(1); body5 = m5.diff()
burst = np.where(body5 > 2 * atr5, 1, np.where(body5 < -2 * atr5, -1, 0)); burst = pd.Series(burst, index=m5.index)
def align5(s):   # 5m series labelled by bar start -> fires on the 1m bar that closes that 5m bar
    s1 = s.copy(); s1.index = s1.index + pd.Timedelta(minutes=4)
    return s1.reindex(d.index).fillna(0).values
r7 = rsi(mid, 7).values
SESS = {"asia 22-06": (hour >= 22) | (hour < 6), "london 07-11": (hour >= 7) & (hour < 11), "ny 12-16": (hour >= 12) & (hour < 16), "all": np.ones(len(d), bool)}
FAM = {
    "EMA9/21 cross 5m (follow)": align5(cross5),
    "Bollinger 2sd 5m (fade)": align5(bb),
    "5m burst >2xATR (follow)": align5(burst),
    "5m burst >2xATR (fade)": -align5(burst),
    "RSI7 1m <15/>85 (fade)": np.where(r7 < 15, 1, np.where(r7 > 85, -1, 0)),
}
# London 15-min opening range breakout: range 07:00-07:15 UTC, first break until 10:00, stop other side, exit 11:00
rows = []
for fam, base in FAM.items():
    for sname, smask in SESS.items():
        sig = np.where(smask, base, 0)
        for tp, sl, mh in ((3, 6, 30), (5, 5, 30), (5, 10, 60), (10, 5, 60), (10, 10, 60), (15, 10, 120)):
            rp, y = run(sig, tp, sl, mh); (n1, p1, a1), (n2, p2, a2) = score(rp, y)
            g1, g2 = gpf(rp, y)
            rows.append((fam, sname, f"TP{tp}/SL{sl}/{mh}m", n1, p1, a1, n2, p2, a2, g1, g2))
    print("done", fam, flush=True)
# ORB
day = d.index.normalize(); g = pd.Series(np.arange(len(d)), index=day).groupby(level=0)
orb_sig = np.zeros(len(d), np.int8); orb_sl = {}
for k, ix in g:
    ix = ix.values; h = hour[ix]; mi = minute[ix]
    r = ix[(h == 7) & (mi < 15)]
    if len(r) < 12: continue
    hi, lo = bH[r].max(), bL[r].min()
    a = ix[((h == 7) & (mi >= 15)) | ((h >= 8) & (h < 10))]
    for j in a:
        if bC[j] > hi: orb_sig[j] = 1; break
        if bC[j] < lo: orb_sig[j] = -1; break
for tp, sl, mh in ((5, 5, 180), (10, 10, 180), (15, 10, 180), (20, 10, 180), (30, 15, 220)):
    rp, y = run(orb_sig, tp, sl, mh); (n1, p1, a1), (n2, p2, a2) = score(rp, y)
    g1, g2 = gpf(rp, y)
    rows.append(("London 15m ORB (follow)", "07:15-10", f"TP{tp}/SL{sl}/{mh}m", n1, p1, a1, n2, p2, a2, g1, g2))
t = pd.DataFrame(rows, columns=["family", "session", "exits", "n_1520", "pf_1520", "avgpip_1520", "n_2126", "pf_2126", "avgpip_2126", "grossPF_1520", "grossPF_2126"])
pd.set_option("display.width", 250); pd.set_option("display.max_rows", 500)
ok = t[(t.pf_1520 > 1.15) & (t.pf_2126 > 1.15) & (t.n_1520 >= 200) & (t.n_2126 >= 200)]
print(f"\n=== {PAIR}: {len(t)} scalping setups; PASS (PF>1.15 both halves, n>=200 each): {len(ok)}")
print(ok.round(3).to_string(index=False) if len(ok) else "none")
print("\nbest 8 by weaker-half PF:")
t["minpf"] = t[["pf_1520", "pf_2126"]].min(axis=1)
print(t.sort_values("minpf", ascending=False).head(8).round(3).to_string(index=False))
print("\nmedian PF by family (after costs | before costs):"); print(t.groupby("family")[["pf_1520", "pf_2126", "grossPF_1520", "grossPF_2126"]].median().round(3).to_string())
t["mingross"] = t[["grossPF_1520", "grossPF_2126"]].min(axis=1)
print("\nbest 5 BEFORE costs (is there any raw edge at all?):"); print(t.sort_values("mingross", ascending=False).head(5).round(3).to_string(index=False))
