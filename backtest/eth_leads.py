"""tradingstrategyguides 'best bitcoin strategy': ETH breaks its swing high while BTC fails to -> BTC follows.
Daily Binance closes 2018-now. Swing high = prior N-day high close."""
import json, time, urllib.request, numpy as np, pandas as pd
def kl(sym):
    out, t = [], int(pd.Timestamp("2017-09-01").timestamp() * 1000)
    while True:
        r = json.loads(urllib.request.urlopen(f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1d&startTime={t}&limit=1000", timeout=30).read())
        if not r: break
        out += r; t = r[-1][0] + 1
        if len(r) < 1000: break
    d = pd.DataFrame(out).iloc[:, [0, 1, 4]].astype(float); d.index = pd.to_datetime(d[0], unit="ms"); return d[[1, 4]].set_axis(["o", "c"], axis=1)
b, e = kl("BTCUSDT"), kl("ETHUSDT"); d = b.join(e, rsuffix="_e").dropna(); d = d[d.index >= "2018-01-01"]
for N in (10, 20, 50):
    eh, bh = d.c_e.rolling(N).max().shift(1), d.c.rolling(N).max().shift(1)
    sig = (d.c_e > eh) & (d.c <= bh)
    for H in (1, 5, 10):
        f = d.o.shift(-1 - H) / d.o.shift(-1) - 1
        a, bb = f[sig & (d.index < "2022")], f[sig & (d.index >= "2022")]
        print(f"N={N:2d} hold {H:2d}d: signals {sig.sum():3d} | BTC next {H}d avg {f[sig].mean()*100:+.2f}% (all days {f.mean()*100:+.2f}%) | up {(f[sig]>0).mean()*100:.0f}% | 2018-21 {a.mean()*100:+.2f}% (n={len(a)}) | 2022+ {bb.mean()*100:+.2f}% (n={len(bb)})")
