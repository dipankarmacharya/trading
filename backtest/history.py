"""Replay every bot strategy day by day over ~2 years; output recent signal events + current state as JSON."""
import warnings; warnings.filterwarnings("ignore")
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "signals"))
import pandas as pd, numpy as np, yfinance as yf
import signals as S


def get(sym, start="2023-01-01"):
    d = yf.download(sym, start=start, auto_adjust=False, progress=False)
    if isinstance(d.columns, pd.MultiIndex):
        d.columns = d.columns.get_level_values(0)
    d.index = pd.DatetimeIndex(d.index).tz_localize(None)
    return d[["Open", "High", "Low", "Close"]].dropna()


out = {"generated": pd.Timestamp.utcnow().isoformat(), "events": [], "state": {}}


def ev(strategy, market, day, action, detail=""):
    out["events"].append(dict(strategy=strategy, market=market, date=str(pd.Timestamp(day).date()),
                              action=action, detail=detail))


W = 520
START = str((pd.Timestamp.utcnow() - pd.Timedelta(days=760)).date())
data = {s: get(s) for s in ("^GSPC", "^NDX", "^DJI", "^GDAXI")}

for strat, syms, fn, mapping in (
        ("RSI(2) pullback", {"NAS100": "^NDX", "US500": "^GSPC"}, S.rsi2_state, {"new": "BUY", "closed": "CLOSE"}),
        ("Keltner (Davey)", {"US500": "^GSPC"}, S.keltner_state, {"new": "ENTER", "exit": "CLOSE", "stopped": "STOPPED"}),
        ("Turn of the Month", {"US500": "^GSPC"}, S.tom_state, {"new": "BUY", "exit": "CLOSE", "stopped": "STOPPED"}),
        *([("Double-5", {"NAS100": "^NDX"}, S.d5_state, {"new": "BUY", "exit": "CLOSE", "stopped": "STOPPED"})]
          if hasattr(S, "d5_state") else []),
        *([("Keltner DAX", {"GER40": "^GDAXI"}, lambda d: S.keltner_state(d, long_only=True),
            {"new": "BUY", "exit": "CLOSE", "stopped": "STOPPED"})]
          if hasattr(S, "keltner_dax_message") else [])):
    for mkt, sym in syms.items():
        d = data[sym]
        prev = None
        for k in range(d.index.searchsorted(pd.Timestamp(START)), len(d)):
            s = fn(d.iloc[max(0, k - W + 1):k + 1])
            st = s["state"]
            if st in mapping and not (st == prev and st in ("closed", "stopped")):
                det = ""
                if st == "new" and "side" in s:
                    det = "long" if s["side"] == 1 else "short"
                if st in ("closed", "stopped", "exit") and s.get("entry"):
                    px = s.get("px", s.get("close"))
                    side = s.get("side", 1)
                    det = f"{side * (px / s['entry'] - 1) * 100:+.2f}%"
                ev(strat, mkt, d.index[k], mapping[st], det)
            prev = st
        last = fn(d.iloc[-W:])
        ed = last.get("entry_day")
        out["state"][f"{strat}|{mkt}"] = {"state": last["state"], "asof": str(d.index[-1].date()),
                                          "side": last.get("side"),
                                          "entry_day": str(ed.date()) if ed is not None else None}

for strat_name, mkt, sym in (("Turnaround Tuesday", "US30", "^DJI"), ("Turnaround Tuesday", "NAS100", "^NDX"),
                             ("Turnaround Tuesday DAX", "GER40", "^GDAXI")):
    d = get(sym, "2024-06-01")
    sma = d.Close.rolling(S.SMA_LEN).mean()
    for t in d.index[(d.index >= START) & (d.index.dayofweek == 4)]:
        if d.Close[t] < sma[t]:
            ev(strat_name, mkt, t, "BUY Mon", f"close {d.Close[t]:,.0f} < SMA25 {sma[t]:,.0f}")
    t = d.index[d.index.dayofweek == 4][-1]
    out["state"][f"{strat_name}|{mkt}"] = {"state": "signal" if d.Close[t] < sma[t] else "flat",
                                                 "asof": str(t.date())}

for mkt, sym in ({"US500": "^GSPC", "NAS100": "^NDX"} if hasattr(S, "drop_signals") else {}).items():
    d = data[sym]
    sig = S.drop_signals(d)
    for t in sig[sig & (sig.index >= START)].index:
        ev("Sharp drop (1-day)", mkt, t, "BUY next open", "")
    out["state"][f"Sharp drop (1-day)|{mkt}"] = {
        "state": "signal" if sig.iloc[-1] else ("sell" if sig.iloc[-2] else "flat"), "asof": str(d.index[-1].date())}

for csym, cmkt in (("BTC-USD", "BTCUSD"), ("ETH-USD", "ETHUSD")):
    if cmkt == "ETHUSD" and not hasattr(S, "CRYPTO_SYMBOLS"): continue
    b = get(csym, "2023-06-01").Close
    sma = b.rolling(S.BTC_SMA).mean()
    above = b > sma
    for i in range(above.index.searchsorted(pd.Timestamp(START)), len(above)):
        t = above.index[i]
        if above.iloc[i] and not above.iloc[i - 1]:
            ev("Bitcoin trend", cmkt, t, "BUY", f"close {b.iloc[i]:,.0f} > SMA50 {sma.iloc[i]:,.0f}")
        if not above.iloc[i] and above.iloc[i - 1]:
            ev("Bitcoin trend", cmkt, t, "CLOSE", f"close {b.iloc[i]:,.0f} < SMA50 {sma.iloc[i]:,.0f}")
    out["state"][f"Bitcoin trend|{cmkt}"] = {"state": "long" if above.iloc[-1] else "cash",
                                            "asof": str(b.index[-1].date()),
                                            "gap_pct": round(float(b.iloc[-1] / sma.iloc[-1] - 1) * 100, 1)}

out["state"]["USDJPY morning breakout|USDJPY"] = {"state": "daily", "asof": str(pd.Timestamp.utcnow().date())}
out["events"].sort(key=lambda e: e["date"])
blob = json.dumps(out)
print("JSON_START")
for k in range(0, len(blob), 20000):            # GitHub drops very long log lines
    print("JSON_PART " + blob[k:k + 20000])
print("JSON_END")
