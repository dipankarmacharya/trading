"""Curtis Faith's six trend systems (Way of the Turtle) on MT5-tradable markets, 2008-now.
Signals on the daily close, trade at the next open. Costs: spread per trade; swap 0 (Elev8 swap-free) and 2%/yr variant."""
import numpy as np, pandas as pd, yfinance as yf
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
M = {"EURUSD=X":("EURUSD",1e-4),"GBPUSD=X":("GBPUSD",1.5e-4),"USDJPY=X":("USDJPY",1.5e-4),"AUDUSD=X":("AUDUSD",1.5e-4),
     "USDCAD=X":("USDCAD",2e-4),"USDCHF=X":("USDCHF",2e-4),"NZDUSD=X":("NZDUSD",2e-4),
     "GC=F":("XAUUSD",3e-4),"SI=F":("XAGUSD",6e-4),"CL=F":("USOIL",8e-4),"BTC-USD":("BTCUSD",1e-3),
     "^GSPC":("US500",3e-4),"^NDX":("NAS100",3e-4),"^GDAXI":("GER40",3e-4)}
def get(s):
    d = yf.download(s, start="2003-01-01", auto_adjust=True, progress=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None); d = d[["Open","High","Low","Close"]].dropna()
    r = d.Close.pct_change(); d = d[(r.abs() < 0.25) | r.isna()]
    d = d[(d.High >= d.Low) & (d.Open > 0)]; return d
def atr(d, n=20):
    pc = d.Close.shift(); tr = pd.concat([d.High-d.Low, (d.High-pc).abs(), (d.Low-pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()
def positions(d):
    """Return dict name -> desired position series (+1/-1/0) decided at each close."""
    c = d.Close; ma350 = c.rolling(350).mean(); a = atr(d); sd = c.rolling(350).std()
    out = {}
    def channel(up, lo):
        p = np.zeros(len(c)); cur = 0; C, U, L, M_ = c.values, up.values, lo.values, ma350.values
        for i in range(len(c)):
            if np.isnan(M_[i]): continue
            if cur == 1 and C[i] < M_[i]: cur = 0
            elif cur == -1 and C[i] > M_[i]: cur = 0
            if cur == 0:
                if C[i] > U[i]: cur = 1
                elif C[i] < L[i]: cur = -1
            p[i] = cur
        return pd.Series(p, c.index)
    out["ATR channel breakout"] = channel(ma350 + 7*a, ma350 - 3*a)
    out["Bollinger channel breakout"] = channel(ma350 + 2.5*sd, ma350 - 2.5*sd)
    ema25 = c.ewm(span=25, adjust=False).mean(); hi20 = c.rolling(20).max(); lo20 = c.rolling(20).min()
    def donchian(time_exit):
        p = np.zeros(len(c)); cur = 0; stop = 0; age = 0
        C, E, M_, H, L, A = c.values, ema25.values, ma350.values, hi20.values, lo20.values, a.values
        for i in range(len(c)):
            if np.isnan(M_[i]) or np.isnan(A[i]): continue
            if cur != 0:
                age += 1
                if time_exit and age >= 80: cur = 0
                elif not time_exit and ((cur == 1 and C[i] < stop) or (cur == -1 and C[i] > stop)): cur = 0
            if cur == 0:
                if E[i] > M_[i] and C[i] >= H[i]: cur, stop, age = 1, C[i] - 2*A[i], 0
                elif E[i] < M_[i] and C[i] <= L[i]: cur, stop, age = -1, C[i] + 2*A[i], 0
            p[i] = cur
        return pd.Series(p, c.index)
    out["Donchian trend (2 ATR stop)"] = donchian(False)
    out["Donchian trend, 80-day time exit"] = donchian(True)
    m100 = c.rolling(100).mean(); out["Dual MA 100/350"] = np.sign(m100 - ma350).where(ma350.notna(), 0)
    m150, m250 = c.rolling(150).mean(), c.rolling(250).mean()
    up = (m150 > m250) & (m150 > ma350) & (m250 > ma350); dn = (m150 < m250) & (m150 < ma350) & (m250 < ma350)
    p = np.zeros(len(c)); cur = 0
    for i in range(len(c)):
        if up.iloc[i]: cur = 1
        elif dn.iloc[i]: cur = -1
        elif (cur == 1 and m150.iloc[i] < m250.iloc[i]) or (cur == -1 and m150.iloc[i] > m250.iloc[i]): cur = 0
        p[i] = cur
    out["Triple MA 150/250/350"] = pd.Series(p, c.index)
    return out
def pnl(d, pos, spread, swap):
    """Position decided at close t, entered at open t+1. Daily P&L open-to-open."""
    held = pos.shift(1).fillna(0)                       # position during the open(t)->open(t+1) interval starting today
    r = d.Open.shift(-1) / d.Open - 1
    days = d.index.to_series().diff().dt.days.shift(-1).fillna(1)
    net = held * r - held.diff().abs().fillna(0) * spread/2 - held.abs() * swap/100 * days/365
    return net.dropna()
def st(x, a, b):
    x = x[(x.index >= a) & (x.index < b)]
    if len(x) < 200 or x.std() == 0: return np.nan, np.nan
    ann = len(x) / ((x.index[-1]-x.index[0]).days/365.25)
    return round(x.mean()/x.std()*np.sqrt(ann), 2), round(((1+x).prod()**(ann/len(x))-1)*100, 1)
rows = []; books = {0: {}, 2: {}}
for s, (name, sp) in M.items():
    d = get(s); P = positions(d)
    for swap in (0, 2):
        nets = {}
        for rn, p in P.items():
            net = pnl(d, p, sp, swap); nets[rn] = net
            if swap == 0:
                lo = pnl(d, p.clip(lower=0), sp, swap)
                rows.append(dict(mkt=name, system=rn, sh_08_21=st(net,"2008","2022")[0], sh_22_now=st(net,"2022","2100")[0],
                                 ret_yr_all=st(net,"2008","2100")[1], longonly_sh_08_21=st(lo,"2008","2022")[0], longonly_sh_22=st(lo,"2022","2100")[0]))
        avg = pd.DataFrame(nets).mean(axis=1); books[swap][name] = avg
        if swap == 0:
            bh = d.Open.shift(-1)/d.Open - 1
            rows.append(dict(mkt=name, system="== average of 6 systems", sh_08_21=st(avg,"2008","2022")[0], sh_22_now=st(avg,"2022","2100")[0], ret_yr_all=st(avg,"2008","2100")[1]))
            rows.append(dict(mkt=name, system="   buy & hold", sh_08_21=st(bh.dropna(),"2008","2022")[0], sh_22_now=st(bh.dropna(),"2022","2100")[0], ret_yr_all=st(bh.dropna(),"2008","2100")[1]))
print(pd.DataFrame(rows).to_string(index=False))
def port(B, cols):
    x = pd.DataFrame(B)[cols]; vol = x.rolling(252, min_periods=126).std().shift(1)*np.sqrt(252)
    return (x*(0.10/vol)).clip(-0.2, 0.2).mean(axis=1).dropna()
fx = [v[0] for k,v in M.items() if k.endswith("=X")]; com = ["XAUUSD","XAGUSD","USOIL"]; idx = ["US500","NAS100","GER40"]
for swap in (0, 2):
    for nm, cols in (("FX", fx), ("FX+metals+oil", fx+com), ("All 14 incl. BTC + indices", list(books[swap]))):
        x = port(books[swap], cols); x = x[x.index >= "2008"]; yr = x.groupby(x.index.year).sum()
        print(f"PORTFOLIO swap={swap}%  {nm:28s} Sharpe 2008-21 {st(x,'2008','2022')[0]}, 2022-now {st(x,'2022','2100')[0]}, "
              f"ret/yr {st(x,'2008','2100')[1]}%, +years {(yr>0).sum()}/{len(yr)}")
x = port(books[0], list(books[0])); print("All-14 per year %:", (x[x.index>='2008'].groupby(x[x.index>='2008'].index.year).sum()*100).round(1).to_dict())
