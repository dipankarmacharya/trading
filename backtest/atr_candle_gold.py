"""ATR candle breakout on gold, 1-hour bars (italian_founder reel, Dec 2026).
Signal: a 1h candle whose range is >= 2.5 x ATR(200) of the bars before it, closing in the
outer 25% of its range (top quarter -> long, bottom quarter -> short).
Enter at the next bar's open, stop 0.5%, target 3.5%, one trade at a time, no time exit.
Same-bar stop+target counts as a stop. Cost 0.40 per round trip (spread + slippage).
Also: opposite direction on the same signals (placebo), and the reel's numbers to compare
(17% win, PF 1.24, 10 of 11 years profitable, 2016-2026).
Data: Dukascopy XAUUSD hourly (2016 -> now) and Yahoo GC=F 1h (last ~2 years)."""
import lzma, struct, time, urllib.request, warnings
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
COST, MULT, OUTER, STOP, TGT, ATRN = 0.40, 2.5, 0.25, 0.005, 0.035, 200

def duka_month(y, m):
    url = f"https://datafeed.dukascopy.com/datafeed/XAUUSD/{y}/{m-1:02d}/BID_candles_hour_1.bi5"
    for k in range(5):
        try:
            raw = urllib.request.urlopen(url, timeout=30).read(); break
        except Exception as e:
            if "404" in str(e): return None
            time.sleep(2 + 2 * k)
    else:
        print("  failed", y, m, flush=True); return None
    if not raw: return None
    data = lzma.decompress(raw)
    rows = [struct.unpack(">5if", data[i:i+24]) for i in range(0, len(data), 24)]
    d = pd.DataFrame(rows, columns=["s", "o", "c", "l", "h", "v"])
    d.index = pd.Timestamp(year=y, month=m, day=1, tz="UTC") + pd.to_timedelta(d.s, unit="s")
    d[["o", "c", "l", "h"]] /= 1000
    d = d[d.v > 0]                                   # drop flat weekend/no-trade hours
    return d[["o", "h", "l", "c"]]

def duka():
    now = pd.Timestamp.utcnow()
    months = [(y, m) for y in range(2016, now.year + 1) for m in range(1, 13)
              if pd.Timestamp(year=y, month=m, day=1) <= now.tz_localize(None)]
    with ThreadPoolExecutor(4) as ex:
        parts = list(ex.map(lambda ym: duka_month(*ym), months))
    got = sum(p is not None for p in parts)
    print(f"Dukascopy months: {got}/{len(months)}", flush=True)
    d = pd.concat([p for p in parts if p is not None]).sort_index()
    return d[~d.index.duplicated()]

def yahoo():
    import yfinance as yf
    d = yf.download("GC=F", period="730d", interval="1h", progress=False, auto_adjust=False)
    if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
    d = d.rename(columns=str.lower)[["open", "high", "low", "close"]].dropna()
    d.columns = list("ohlc")
    return d

def backtest(d, flip=False):
    pc = d.c.shift()
    tr = pd.concat([d.h - d.l, (d.h - pc).abs(), (d.l - pc).abs()], axis=1).max(axis=1)
    atr = tr.rolling(ATRN).mean().shift()            # ATR of the bars before the signal bar
    rng = d.h - d.l
    pos = (d.c - d.l) / rng.replace(0, np.nan)
    sig = np.where((rng >= MULT * atr) & (pos >= 1 - OUTER), 1,
          np.where((rng >= MULT * atr) & (pos <= OUTER), -1, 0))
    if flip: sig = -sig
    O, H, L, idx = d.o.values, d.h.values, d.l.values, d.index
    trades, i, n = [], ATRN + 1, len(d)
    while i < n - 1:
        if sig[i] == 0: i += 1; continue
        side, j = sig[i], i + 1
        e = O[j]; stp = e * (1 - STOP * side); tgt = e * (1 + TGT * side)
        r = None
        for k in range(j, n):
            hs = L[k] <= stp if side == 1 else H[k] >= stp
            ht = H[k] >= tgt if side == 1 else L[k] <= tgt
            if hs: r, x = -STOP, stp; break
            if ht: r, x = TGT, tgt; break
        if r is None: break                          # still open at the end of the data
        pct = (x - e) * side / e - COST / e
        trades.append((idx[j], side, pct, (k - j)))
        i = k + 1
    return pd.DataFrame(trades, columns=["t", "side", "ret", "bars"])

def report(t, label):
    if t.empty: print(f"  {label}: no trades"); return
    w, l = t.ret[t.ret > 0].sum(), -t.ret[t.ret < 0].sum()
    pf = w / l if l else np.inf
    print(f"  {label}: {len(t)} trades, win {100*(t.ret>0).mean():.0f}%, PF {pf:.2f}, "
          f"avg {100*t.ret.mean():+.3f}%/trade, total {100*t.ret.sum():+.1f}%, "
          f"longs {int((t.side==1).sum())} shorts {int((t.side==-1).sum())}, median hold {t.bars.median():.0f}h")

def full(d, name):
    print(f"\n=== {name}: {d.index[0]} .. {d.index[-1]}, {len(d)} bars ===")
    t = backtest(d); report(t, "STRATEGY")
    report(backtest(d, flip=True), "placebo (opposite direction)")
    if t.empty: return
    for side, nm in ((1, "longs only"), (-1, "shorts only")): report(t[t.side == side], nm)
    yrs = t.groupby(t.t.dt.year).ret.agg(["count", "sum", lambda r: (r > 0).mean()])
    print("  by year:", " | ".join(f"{y}: {100*s:+.1f}% ({c} tr, {100*w:.0f}% win)" for y, (c, s, w) in yrs.iterrows()))
    print(f"  profitable years: {(yrs['sum'] > 0).sum()} of {len(yrs)}")
    for days in (365, 180, 90):
        rec = t[t.t >= t.t.max() - pd.Timedelta(days=days)]
        report(rec, f"last {days} days")
    print("  last 8 trades:"); print(t.tail(8).to_string(index=False))

if __name__ == "__main__":
    try:
        full(yahoo(), "Yahoo GC=F 1h (newest ~2 years)")
    except Exception as e:
        print("yahoo failed:", repr(e)[:200])
    try:
        full(duka(), "Dukascopy XAUUSD 1h (2016 -> now)")
    except Exception as e:
        print("dukascopy failed:", repr(e)[:200])
