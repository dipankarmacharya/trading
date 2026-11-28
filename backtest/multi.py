"""RSI(2) + Keltner (exact bot rules) on more MT5 indices, and Connors Turtle Soup.
Entries/exits at the open after the signal close (Nepal-practical). Costs per round trip."""
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250); pd.set_option("display.max_rows", 500)

MKTS = {  # yahoo: (MT5 name, cost per round trip)
    "^GSPC": ("US500", .0003), "^NDX": ("NAS100", .0003), "^DJI": ("US30", .0003),
    "^GDAXI": ("GER40", .0004), "^FTSE": ("UK100", .0004), "^FCHI": ("FRA40", .0005),
    "^STOXX50E": ("EU50", .0005), "^N225": ("JP225", .0006), "^AXJO": ("AUS200", .0006),
    "^HSI": ("HK50", .0008),
}
P = [("2008-01-01", "2022-01-01", "08-21"), ("2022-01-01", "2100-01-01", "22-now")]

def get(s):
    d = yf.download(s, start="2006-01-01", auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None)
    d = d[["Open", "High", "Low", "Close"]].dropna()
    d = d[(d.High > d.Low) & (d.Open > 0)]
    # some index feeds have Open == previous Close (no real open); flag it
    return d

def trades_df(out): return pd.DataFrame(out, columns=["t", "ret", "days", "side"]).set_index("t")

# ------------------------------------------------ RSI(2) exactly like the bot
def rsi2(d, cost, entry=10, exit_=50, stop=.05, maxd=10):
    c = d.Close; dd = c.diff()
    au = dd.clip(lower=0).ewm(alpha=.5, adjust=False).mean(); ad = (-dd.clip(upper=0)).ewm(alpha=.5, adjust=False).mean()
    r = (100 - 100 / (1 + au / ad)).values; ema = c.ewm(span=200, adjust=False).mean().values
    O, L, C = d.Open.values, d.Low.values, c.values; n = len(d); out = []; i = 200
    while i < n - 2:
        if not (r[i] < entry and C[i] > ema[i]): i += 1; continue
        e = O[i + 1]; j = i + 1
        while True:
            if L[j] <= e * (1 - stop): px = min(O[j], e * (1 - stop)); break
            if r[j] > exit_ or j - i >= maxd or j >= n - 2: px = O[j + 1]; j += 1; break
            j += 1
        out.append((d.index[i], px / e - 1 - cost, j - i, 1)); i = j
    return trades_df(out)

# ------------------------------------------------ Keltner exactly like the bot (long + short)
def keltner(d, cost, T=30, lb_long=100, lb_short=50, stops={1: 4.0, -1: 1.0}, long_only=False):
    o, h, l, c = (d[k].values for k in ("Open", "High", "Low", "Close"))
    pc = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.vstack([h - l, abs(h - pc), abs(l - pc)]), axis=0)
    atr5 = pd.Series(tr).rolling(5).mean().values; atr14 = pd.Series(tr).rolling(14).mean().values
    mid = pd.Series(c).rolling(5).mean().values; up, lo = mid + .5 * atr5, mid - .5 * atr5
    ks = 100 * (c - lo) / (up - lo); n = len(c); out = []; i = max(lb_long, lb_short, 20)
    while i < n - 2:
        sig = 1 if (c[i] > c[i - lb_long] and ks[i] < T) else (-1 if (not long_only and c[i] < c[i - lb_short] and ks[i] > 100 - T) else 0)
        if not sig: i += 1; continue
        e = o[i + 1]; stop = e - sig * stops[sig] * atr14[i]; j = i + 1
        while True:
            if (sig == 1 and l[j] <= stop) or (sig == -1 and h[j] >= stop):
                px = min(o[j], stop) if sig == 1 else max(o[j], stop); j += 1; break
            if (sig == 1 and ks[j] > 100 - T) or (sig == -1 and ks[j] < T) or j >= n - 2:
                px = o[j + 1]; j += 2; break
            j += 1
        out.append((d.index[i], sig * (px / e - 1) - cost, j - i, sig)); i = j
    return trades_df(out)

# ------------------------------------------------ Turtle Soup (Connors/Raschke), long only
def turtle(d, cost, lb=20, gap=4, exit_mode="sma5", stop_mode="low", maxd=10, trend=False):
    """Signal day: low makes a new lb-day low, the previous lb-day low was set >= gap days earlier,
    and the day closes back ABOVE that previous low (failed breakdown). Buy next open."""
    O, H, L, C = (d[k].values for k in ("Open", "High", "Low", "Close"))
    prevlow = pd.Series(L).shift(1).rolling(lb).min().values
    age = pd.Series(L).shift(1).rolling(lb).apply(lambda x: lb - 1 - np.argmin(x), raw=True).values  # bars since prior low
    sma5 = pd.Series(C).rolling(5).mean().values; sma200 = pd.Series(C).rolling(200).mean().values
    n = len(d); out = []; i = 200
    while i < n - 2:
        ok = L[i] < prevlow[i] and age[i] >= gap - 1 and C[i] > prevlow[i] and (not trend or C[i] > sma200[i])
        if not ok: i += 1; continue
        e = O[i + 1]; st = L[i] if stop_mode == "low" else e * .95; j = i + 1
        while True:
            if L[j] <= st: px = min(O[j], st); j += 1; break
            done = (C[j] > sma5[j]) if exit_mode == "sma5" else (C[j] > e)
            if done or j - i >= maxd or j >= n - 2: px = O[j + 1]; j += 1; break
            j += 1
        out.append((d.index[i], px / e - 1 - cost, j - i, 1)); i = j
    return trades_df(out)

def stats(t, d, a, b):
    x = t[(t.index >= a) & (t.index < b)].ret; yrs = ((d.index >= a) & (d.index < b)).sum() / 252
    if len(x) < 3: return {"n": len(x)}
    eq = (1 + x).cumprod(); yr = x.groupby(x.index.year).sum()
    pf = x[x > 0].sum() / -x[x < 0].sum() if (x < 0).any() else 99
    top = x.sort_values(); x5 = top.iloc[:-5] if len(x) > 10 else x
    pf5 = x5[x5 > 0].sum() / -x5[x5 < 0].sum() if (x5 < 0).any() else 99
    return {"n": len(x), "tr/yr": round(len(x) / yrs, 1), "win%": round((x > 0).mean() * 100), "PF": round(pf, 2),
            "PF-top5": round(pf5, 2), "ret/yr%": round((eq.iloc[-1] ** (1 / yrs) - 1) * 100, 1),
            "DD%": round((eq / eq.cummax() - 1).min() * 100, 1), "+yrs": f"{(yr > 0).sum()}/{len(yr)}"}

def row(mkt, rule, t, d):
    r = {"mkt": MKTS[mkt][0], "rule": rule}
    for a, b, lab in P:
        s = stats(t, d, a, b); r.update({f"{k}|{lab}": v for k, v in s.items() if k in ("n", "PF", "PF-top5", "ret/yr%", "DD%", "+yrs", "tr/yr")})
    return r

def monthly(t): return t.ret.groupby(t.index.to_period("M")).sum()

data = {}
for s in MKTS:
    try: data[s] = get(s); print(s, MKTS[s][0], data[s].index[0].date(), len(data[s]),
                                 "open==prevclose share:", round((data[s].Open == data[s].Close.shift()).mean(), 2))
    except Exception as e: print(s, "FAILED", e)

# current book (US): RSI2 US500+NAS100, Keltner US500, for overlap
book = pd.concat([monthly(rsi2(data["^GSPC"], .0003)), monthly(rsi2(data["^NDX"], .0003)),
                  monthly(keltner(data["^GSPC"], .0003))], axis=1).fillna(0).sum(axis=1)
us_rsi_days = set(rsi2(data["^GSPC"], .0003).index) | set(rsi2(data["^NDX"], .0003).index)

main, grid, ov = [], [], []
for s, d in data.items():
    cost = MKTS[s][1]
    tests = {"RSI2 bot": rsi2(d, cost), "Keltner bot L+S": keltner(d, cost), "Keltner long only": keltner(d, cost, long_only=True),
             "TurtleSoup 20": turtle(d, cost), "TurtleSoup 20 +trend": turtle(d, cost, trend=True)}
    for k, t in tests.items():
        main.append(row(s, k, t, d))
        if len(t) > 5:
            corr = pd.concat([monthly(t), book], axis=1).fillna(0).corr().iloc[0, 1]
            near = sum(any(abs((x - y).days) <= 4 for y in us_rsi_days) for x in t.index)
            ov.append({"mkt": MKTS[s][0], "rule": k, "corr_vs_book": round(corr, 2), "within4d_of_US_RSI2": f"{near}/{len(t)}"})
    # parameter grids
    for e in (5, 10, 15):
        for x in (50, 70):
            grid.append(row(s, f"RSI2 entry<{e} exit>{x}", rsi2(d, cost, entry=e, exit_=x), d))
    for T in (20, 30, 40):
        grid.append(row(s, f"Keltner T{T}", keltner(d, cost, T=T), d))
    for lb in (10, 20, 55):
        for em in ("sma5", "firstprofit"):
            for sm in ("low", "5pct"):
                grid.append(row(s, f"TS lb{lb} {em} stop-{sm}", turtle(d, cost, lb=lb, exit_mode=em, stop_mode=sm), d))

print("\n=== MAIN (cols: before 2022 | 2022-now) ==="); print(pd.DataFrame(main).to_string(index=False))
print("\n=== OVERLAP with current US book ==="); print(pd.DataFrame(ov).to_string(index=False))
print("\n=== GRIDS ==="); print(pd.DataFrame(grid).to_string(index=False))
