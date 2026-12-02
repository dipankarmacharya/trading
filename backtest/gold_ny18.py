"""MQL5 blog (49,000-test study): gold buy at 18:00 New York, sell 9 hours later (03:00 NY). No swap (after 17:00 NY rollover).
GC=F hourly (Yahoo ~730d). Compare every other entry hour with the same 9h hold, and by half-year."""
import numpy as np, pandas as pd, yfinance as yf
h = yf.download("GC=F", period="730d", interval="1h", progress=False, auto_adjust=False)
if isinstance(h.columns, pd.MultiIndex): h.columns = h.columns.get_level_values(0)
h.index = h.index.tz_convert("America/New_York"); o = h.Open
print("bars", len(h), h.index[0], "->", h.index[-1])
cost = 0.00012   # ~0.30 USD spread on ~2,500-4,000 gold, as a fraction (round trip)
def run(hr, hold=9):
    out = []
    for t in o.index[o.index.hour == hr]:
        t2 = t + pd.Timedelta(hours=hold)
        if t2 in o.index: out.append((t, o[t2] / o[t] - 1 - cost))
    return pd.Series(dict(out))
rows = []
for hr in range(24):
    s = run(hr)
    if len(s) < 100: continue
    rows.append((hr, len(s), s.mean() * 1e4, (s > 0).mean() * 100, s.sum() * 100, s.mean() / s.std() * np.sqrt(252)))
df = pd.DataFrame(rows, columns=["NY entry hour", "n", "avg bp", "win%", "total %", "Sharpe"]).set_index("NY entry hour")
print(df.round(2).to_string())
s = run(18)
print("\n18:00 entry by half-year (total %):", " ".join(f"{p}:{v*100:+.1f}" for p, v in s.groupby([f'{d.year}H{1 if d.month<7 else 2}' for d in s.index]).sum().items()))
print("18:00 entry by weekday (avg bp):", s.groupby(s.index.dayofweek).mean().mul(1e4).round(1).to_dict())
bh = o.iloc[-1] / o.iloc[0] - 1; print(f"buy & hold gold over the window: {bh*100:+.1f}%")
