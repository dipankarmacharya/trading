exec(open("backtest/ttc_pa.py").read().split("for tf in")[0])
M = {"BTC-USD": 1e-3, "ETH-USD": 1.5e-3}     # ~$30 BTC spread + slippage; ETH wider
for tf in ("daily", "4h"):
    print(f"\n=== {tf} ===")
    rows = []
    for t, c in M.items():
        d = get(t, "max") if tf == "daily" else get(t, "730d", "1h").resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
        for rr in (1.4, 2.0):
            tr = run(d, c, rr); r = {"mkt": t, "RR": rr}
            if tf == "daily":
                for a, b, lab in (("2000", "2022", "to-2021"), ("2022", "2100", "22-now")):
                    r.update({f"{k}|{lab}": v for k, v in st(tr, a, b).items()})
                lg, sh = tr[tr.side == 1], tr[tr.side == -1]
                r.update({"longs avgR": round(lg.R.mean(), 2), "shorts avgR": round(sh.R.mean(), 2)})
            else:
                r.update(st(tr, "2000", "2100"))
            rows.append(r)
    print(pd.DataFrame(rows).to_string(index=False))
