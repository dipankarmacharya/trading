"""(a) RSI(2) bot upgrades: QS exit (close > yesterday's high) and scale-in; (b) Fabian timing model (weekly, 39-week MA)."""
exec(open("backtest/dax_more.py").read().split("main, grid, corr")[0])
import warnings; warnings.filterwarnings("ignore")
def rsi(c, n):
    dd = c.diff(); au = dd.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); ad = (-dd.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + au / ad)
def rsi2_var(d, cost, exit_mode="rsi50", scale=False, stop=.05, maxd=10):
    """Bot RSI(2): close>EMA200 and RSI2<10 -> buy next open. exit_mode: rsi50 (bot) | qs (close>prev high) | either.
    scale: first half on signal; second half at next open after a day where RSI5 falls >5 points while in the trade."""
    c = d.Close; r2 = rsi(c, 2).values; r5 = rsi(c, 5).values; ema = c.ewm(span=200, adjust=False).mean().values
    O, H, L, C = d.Open.values, d.High.values, d.Low.values, c.values; n = len(d); out = []; i = 200
    while i < n - 2:
        if not (r2[i] < 10 and C[i] > ema[i]): i += 1; continue
        e1 = O[i + 1]; legs = [(e1, .5 if scale else 1.0)]; j = i + 1; added = not scale
        while True:
            avg = sum(p * w for p, w in legs) / sum(w for _, w in legs)
            if L[j] <= e1 * (1 - stop): px = min(O[j], e1 * (1 - stop)); j += 1; break
            done = {"rsi50": r2[j] > 50, "qs": C[j] > H[j - 1], "either": r2[j] > 50 or C[j] > H[j - 1]}[exit_mode]
            if done or j - i >= maxd or j >= n - 2: px = O[j + 1]; j += 1; break
            if not added and r5[j] < r5[j - 1] - 5: legs.append((O[j + 1], .5)); added = True
            j += 1
        w = sum(w for _, w in legs)
        ret = sum(wt * (px / p - 1) for p, wt in legs) - cost * (len(legs))   # each leg pays spread
        out.append((d.index[i], ret, j - i, w)); i = j
    return trades_df(out)
rows = []
for s in ("^GSPC", "^NDX"):
    d = get(s); cost = MKTS[s][1]
    for ex in ("rsi50", "qs", "either"):
        for sc in (False, True):
            t = rsi2_var(d, cost, ex, sc); r = row(s, f"exit={ex}{' +scale-in' if sc else ''}", t, d)
            r["avg size"] = round(t.side.mean(), 2); rows.append(r)
print("=== (a) RSI(2) UPGRADES (bot rules; 'exit=rsi50' without scale-in = the live bot) ===")
print(pd.DataFrame(rows).to_string(index=False))

print("\n=== (b) FABIAN TIMING MODEL: long S&P when S&P, Dow and Utilities all > 39-week MA; out when >=2 below ===")
def wk(t):
    x = yf.download(t, start="1990-01-01", auto_adjust=False, progress=False)["Close"]
    x = (x.iloc[:, 0] if isinstance(x, pd.DataFrame) else x).dropna(); x.index = pd.DatetimeIndex(x.index).tz_localize(None)
    return x.resample("W-FRI").last()
sp, dj = wk("^GSPC"), wk("^DJI")
try: ut = wk("^DJU"); utn = "^DJU"
except Exception: ut = wk("XLU"); utn = "XLU"
if len(ut.dropna()) < 300: ut = wk("XLU"); utn = "XLU"
W = pd.concat([sp, dj, ut], axis=1, keys=["sp", "dj", "ut"]).dropna()
above = W > W.rolling(39).mean()
state, st_ = [], 0
for k in range(len(W)):
    a = above.iloc[k].sum()
    if a == 3: st_ = 1
    elif a <= 1: st_ = 0
    state.append(st_)
pos = pd.Series(state, index=W.index).shift(1).fillna(0)          # act next week
ret = W.sp.pct_change().fillna(0); strat = pos * ret - pos.diff().abs().fillna(0) * 3e-4
print("utilities series:", utn, "from", W.index[0].date())
for a, b, lab in (("1995", "2008", "1995-2007"), ("2008", "2022", "2008-2021"), ("2022", "2100", "2022-now")):
    s_ = strat[(strat.index >= a) & (strat.index < b)]; b_ = ret[(ret.index >= a) & (ret.index < b)]
    if len(s_) < 50: continue
    def cg(x): return ((1 + x).prod() ** (52 / len(x)) - 1) * 100
    def dd(x): e = (1 + x).cumprod(); return (e / e.cummax() - 1).min() * 100
    inm = pos[(pos.index >= a) & (pos.index < b)].mean() * 100
    print(f"  {lab}: Fabian {cg(s_):.1f}%/yr DD {dd(s_):.0f}% Sharpe {s_.mean()/s_.std()*np.sqrt(52):.2f} invested {inm:.0f}% "
          f"| buy&hold {cg(b_):.1f}%/yr DD {dd(b_):.0f}% Sharpe {b_.mean()/b_.std()*np.sqrt(52):.2f}")
print("  switches per year:", round(pos.diff().abs().sum() / (len(pos) / 52), 1), "| current state:", "IN" if state[-1] else "OUT")
