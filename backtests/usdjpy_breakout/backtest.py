"""USDJPY morning range breakout backtest on HistData.com 1-minute data.

Usage:
    pip install pandas numpy
    python backtest.py /path/to/folder/with/HISTDATA_COM_MT_USDJPY_*.zip

Rules (from the reel, strategy #1):
    Range = 03:00-06:00 broker time. From 06:00: buy stop at the range high,
    sell stop at the range low, one cancels the other. Stop = opposite side.
    No take profit. Close at 18:00 broker time. Risk 1% per trade.

Data notes:
    HistData "MT" format, EST with no daylight saving (fixed UTC-5), bid prices.
    Broker time = New York time + 7h (GMT+2 winter / GMT+3 summer).
    Costs: cost_pips per round trip covers spread + slippage (default 1.2 pips).
    If a single 1-minute bar touches both sides before entry, the day counts as a loss.
"""
import glob
import io
import sys
import zipfile

import numpy as np
import pandas as pd


def load(folder: str) -> pd.DataFrame:
    frames = []
    for z in sorted(glob.glob(f"{folder}/*.zip")):
        with zipfile.ZipFile(z) as zf:
            for name in zf.namelist():
                if name.endswith(".csv"):
                    frames.append(pd.read_csv(io.BytesIO(zf.read(name)), header=None,
                                              names=["d", "t", "o", "h", "l", "c", "v"]))
    if not frames:
        raise SystemExit(f"No HistData zip files found in {folder}")
    df = pd.concat(frames)
    ts = pd.to_datetime(df["d"] + " " + df["t"], format="%Y.%m.%d %H:%M") + pd.Timedelta(hours=5)  # -> UTC
    ts = ts.dt.tz_localize("UTC").dt.tz_convert("America/New_York").dt.tz_localize(None) + pd.Timedelta(hours=7)
    df.index = ts
    df = df[["o", "h", "l", "c"]].sort_index()
    return df[~df.index.duplicated()]


def run(df, r_start=3, r_end=6, close_h=18, cost_pips=1.2, min_range_pips=0,
        max_range_pips=1e9, risk=0.01, tp_r=None) -> pd.DataFrame:
    cost = cost_pips * 0.01
    trades = []
    df = df.copy()
    df["date"] = df.index.normalize()
    df["hr"] = df.index.hour
    for date, g in df.groupby("date"):
        if date.dayofweek >= 5:
            continue
        rng = g[(g.hr >= r_start) & (g.hr < r_end)]
        if len(rng) < 60:
            continue
        hi, lo = rng.h.max(), rng.l.min()
        R = hi - lo
        if R <= 0 or R * 100 < min_range_pips or R * 100 > max_range_pips:
            continue
        sess = g[(g.hr >= r_end) & (g.hr < close_h)]
        if sess.empty:
            continue
        pos, entry, stop, exit_px = 0, None, None, None
        O, H, L, C = sess.o.values, sess.h.values, sess.l.values, sess.c.values
        for i in range(len(sess)):
            if pos == 0:
                up, dn = H[i] >= hi, L[i] <= lo
                if up and dn:   # both sides in one minute: assume the worst
                    trades.append((date, -1.0 - cost / R, R, hi))
                    pos = 9
                    break
                if up:
                    pos, entry, stop = 1, max(hi, O[i]), lo
                elif dn:
                    pos, entry, stop = -1, min(lo, O[i]), hi
                if pos and ((pos == 1 and L[i] <= stop) or (pos == -1 and H[i] >= stop)):
                    exit_px = stop
                    break
                continue
            if pos == 1 and L[i] <= stop:
                exit_px = min(stop, O[i]); break
            if pos == -1 and H[i] >= stop:
                exit_px = max(stop, O[i]); break
            if tp_r is not None:
                tgt = entry + pos * tp_r * R
                if pos == 1 and H[i] >= tgt:
                    exit_px = max(tgt, O[i]); break
                if pos == -1 and L[i] <= tgt:
                    exit_px = min(tgt, O[i]); break
        if pos in (1, -1):
            if exit_px is None:
                exit_px = C[-1]          # time exit at 18:00
            trades.append((date, ((exit_px - entry) * pos - cost) / R, R, hi))
    t = pd.DataFrame(trades, columns=["date", "R", "rng", "px"]).set_index("date")
    t["ret"] = risk * t.R
    return t


def stats(t: pd.DataFrame) -> dict:
    if t.empty:
        return dict(trades=0)
    w, l = t.R[t.R > 0].sum(), -t.R[t.R < 0].sum()
    eq = (1 + t["ret"]).cumprod()
    dd = (eq / eq.cummax().clip(lower=1) - 1).min()
    return dict(trades=len(t), win_pct=round((t.R > 0).mean() * 100, 1),
                profit_factor=round(w / l, 2) if l else float("inf"),
                total_R=round(t.R.sum(), 1), return_pct=round((eq.iloc[-1] - 1) * 100, 1),
                max_dd_pct=round(dd * 100, 1))


def report(df: pd.DataFrame) -> None:
    base = run(df)
    print("ALL YEARS", stats(base))
    for y, g in base.groupby(base.index.year):
        print(" ", y, stats(g))
    print("\nCost per trade (pips):")
    for c in [0.0, 0.6, 1.2, 2.0]:
        print(" ", c, stats(run(df, cost_pips=c)))
    print("\nRange window (broker hours):")
    for a, b in [(2, 5), (3, 6), (4, 7), (2, 6)]:
        print(" ", a, b, stats(run(df, r_start=a, r_end=b)))
    print("\nClose hour:")
    for ch in [14, 16, 18, 20]:
        print(" ", ch, stats(run(df, close_h=ch)))
    print("\nTake profit (x range):")
    for tp in [None, 1.0, 2.0, 3.0]:
        print(" ", tp, stats(run(df, tp_r=tp)))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    report(load(sys.argv[1]))
