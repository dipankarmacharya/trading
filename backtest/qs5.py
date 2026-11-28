"""Five Quantified Strategies picks: gold weekend, gold new high, DAX Q4, DAX expiration week, NR7."""
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 230); pd.set_option("display.max_rows", 200)
COST = 0.0003
def get(s, start="2004-01-01"):
    d = yf.download(s, start=start, auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); return d[["Open","High","Low","Close"]].dropna()
def summ(name, r, d, extra=""):
    r = r.dropna().sort_index(); out = []
    for a, b, lab in (("2008","2022","2008-21"), ("2022","2100","2022-now")):
        x = r[(r.index >= a) & (r.index < b)]; m = (d.index >= a) & (d.index < b); yrs = m.sum()/252
        if len(x) < 3: continue
        yr = x.groupby(x.index.year).sum(); eq = (1+x).cumprod()
        pf = x[x>0].sum()/-x[x<0].sum() if (x<0).any() else np.inf
        out.append(dict(strategy=name, period=lab, trades_yr=round(len(x)/yrs,1), avg=f"{x.mean()*100:+.2f}%",
            win=f"{(x>0).mean()*100:.0f}%", PF=round(pf,2), t=round(x.mean()/x.std()*np.sqrt(len(x)),2),
            ret_yr=f"{(eq.iloc[-1]**(1/yrs)-1)*100:+.1f}%", maxDD=f"{(eq/eq.cummax()-1).min()*100:.0f}%",
            pos_yrs=f"{(yr>0).sum()}/{len(yr)}", note=extra))
    return out
rows = []
# ---------- 1. Gold weekend (GLD = US hours, as published; GC=F = futures)
g = get("GLD"); gf = get("GC=F")
O, C = g.Open, g.Close; idx = g.index
def weekend(entry="thu_close", filt=None, d=g):
    O, C, idx = d.Open, d.Close, d.index; res = {}
    for k in range(10, len(idx)-2):
        if idx[k].dayofweek != 3: continue
        j = k + 1
        while j < len(idx) and idx[j].dayofweek != 0 and (idx[j] - idx[k]).days < 6: j += 1
        if j >= len(idx) or idx[j].dayofweek != 0: continue        # need Monday
        if filt is not None and not filt(d, k): continue
        e = C.iloc[k] if entry == "thu_close" else O.iloc[k+1]
        res[idx[k]] = O.iloc[j]/e - 1 - COST
    return pd.Series(res)
f_down = lambda d, k: d.Close.iloc[k] < d.Close.iloc[k-1]
f_below5 = lambda d, k: d.Close.iloc[k] < d.Close.iloc[k-5:k].mean()
f_weekdown = lambda d, k: d.Close.iloc[k] < d.Close.iloc[k-3]
f_above200 = lambda d, k: d.Close.iloc[k] > d.Close.iloc[max(0,k-200):k].mean()
for nm, en, fl in (("Gold wknd: Thu close->Mon open (base, as published)", "thu_close", None),
                   ("Gold wknd: Fri open->Mon open (practical)", "fri_open", None),
                   ("Gold wknd + Thu down day [my guess filter]", "thu_close", f_down),
                   ("Gold wknd + below 5d avg [my guess filter]", "thu_close", f_below5),
                   ("Gold wknd + down since Mon [my guess filter]", "thu_close", f_weekdown),
                   ("Gold wknd + above 200d avg [my guess filter]", "thu_close", f_above200)):
    rows += summ(nm, weekend(en, fl), g)
rows += summ("Gold wknd base on GC=F futures", weekend("thu_close", None, gf), gf)
# ---------- 2. Gold near all-time high (monthly)
for nm, src in (("GLD", g), ("GC=F", gf)):
    m = src.Close.resample("ME").last(); ath = m.cummax(); mr = m.pct_change().shift(-1)   # next month's return
    for lab, cond in (("at new ATH", m >= ath), ("within 5% of ATH", m >= 0.95*ath)):
        r = (mr[cond] - COST).dropna(); r.index = r.index + pd.Timedelta(days=1)
        rows += summ(f"Gold {lab} -> hold next month ({nm})", r, src)
    bh = mr.dropna(); bh.index = bh.index + pd.Timedelta(days=1); rows += summ(f"   gold buy&hold monthly ({nm})", bh, src)
# ---------- 3. DAX Q4 (Oct-Dec)
dx = get("^GDAXI", "2000-01-01")
q4 = {}; bhy = {}
for y in range(2004, 2026):
    s = dx[(dx.index >= f"{y}-10-01") & (dx.index <= f"{y}-12-31")]
    if len(s) > 40: q4[pd.Timestamp(f"{y}-12-31")] = s.Close.iloc[-1]/s.Open.iloc[0] - 1 - COST
    a = dx[dx.index.year == y]; bhy[y] = a.Close.iloc[-1]/a.Close.iloc[0]-1
rows += summ("DAX Q4 only (Oct open -> Dec close)", pd.Series(q4), dx)
q4s = pd.Series(q4); print("DAX Q4 by year %:", {k.year: round(v*100,1) for k,v in q4s.items()})
print("DAX full-year buy&hold by year %:", {k: round(v*100,1) for k,v in bhy.items()})
# ---------- 4. DAX expiration week: close of Friday before -> close of 3rd Friday (Mar/Jun/Sep/Dec)
ex = {}; rnd = []
for y in range(2004, 2027):
    for mo in (3, 6, 9, 12):
        fr = pd.date_range(f"{y}-{mo:02d}-01", f"{y}-{mo:02d}-28", freq="W-FRI")[2]
        if fr > dx.index[-1]: continue
        k = dx.index.searchsorted(fr, side="right") - 1          # 3rd Friday or last day before it
        k0 = dx.index.searchsorted(fr - pd.Timedelta(days=7), side="right") - 1
        ex[dx.index[k]] = dx.Close.iloc[k]/dx.Close.iloc[k0] - 1 - COST
rows += summ("DAX expiration week (Fri close -> 3rd Fri close)", pd.Series(ex), dx)
wk = dx.Close.resample("W-FRI").last().pct_change().dropna()
print(f"DAX any week avg: 2008-21 {wk['2008':'2021'].mean()*100:+.2f}%, 2022-now {wk['2022':].mean()*100:+.2f}%")
# ---------- 5. NR7 on S&P (and Nasdaq)
for sym in ("^GSPC", "^NDX"):
    d = get(sym, "2006-01-01"); rng = d.High - d.Low; nr7 = rng == rng.rolling(7).min()
    O, H, C, n = d.Open.values, d.High.values, d.Close.values, len(d)
    def nr_sim(mode, exit_rule, filt=None):
        out = {}; i = 210
        while i < n-2:
            if not nr7.iloc[i] or (filt is not None and not filt.iloc[i]): i += 1; continue
            e = C[i] if mode == "close" else O[i+1]; j = i + 1
            while True:
                done = (C[j] > H[j-1]) if exit_rule == "close>prev high" else (j - i >= 5)
                if done or j >= n-2:
                    px = C[j] if mode == "close" else O[j+1]; break
                j += 1
            out[d.index[i]] = px/e - 1 - COST; i = j + 1
        return pd.Series(out)
    above200 = d.Close > d.Close.rolling(200).mean()
    rows += summ(f"NR7 {sym} paper (close in, exit close>prev high)", nr_sim("close","close>prev high"), d)
    rows += summ(f"NR7 {sym} practical (open in/out, close>prev high)", nr_sim("open","close>prev high"), d)
    rows += summ(f"NR7 {sym} practical, 5-day hold", nr_sim("open","5d"), d)
    rows += summ(f"NR7 {sym} practical + above 200d [my guess filter]", nr_sim("open","close>prev high", above200), d)
print(pd.DataFrame(rows).to_string(index=False))
