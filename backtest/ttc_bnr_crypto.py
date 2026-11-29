exec(open("backtest/ttc_bnr.py").read().split("for tf in")[0])
C = {"BTC-USD": 1e-3, "ETH-USD": 1.5e-3, "SOL-USD": 2e-3, "XRP-USD": 2e-3, "BNB-USD": 2e-3, "LTC-USD": 2e-3, "DOGE-USD": 2.5e-3}
for tf in ("daily", "4h"):
    print(f"\n==================== {tf} ====================")
    for mode in ("trend", "consol"):
        for rr in (1.5, 2.0):
            allr = []; print(f"\n-- {mode} B&R, target {rr}R --")
            for t, c in C.items():
                d = get(t, "max") if tf == "daily" else get(t, "730d", "1h").resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
                r = run(d, c, mode, rr); allr.append(r)
                if tf == "daily": print(f"  {t:9s} to-2021: {st(r[r.index < '2022'])} | 2022-now: {st(r[r.index >= '2022'])}")
                else: print(f"  {t:9s} {st(r)}")
            a = pd.concat(allr).sort_index()
            if tf == "daily":
                print(f"  ALL       to-2021: {st(a[a.index < '2022'])} | 2022-now: {st(a[a.index >= '2022'])}")
                print("  yearly avgR:", " ".join(f"{y}:{v:+.2f}" for y, v in a.groupby(a.index.year).mean().items()))
            else:
                print(f"  ALL       {st(a)}")
                hy = a.groupby([a.index.year, (a.index.month > 6)]).agg(["count", "mean"])
                print("  by half-year:", "  ".join(f"{y}{'H2' if h else 'H1'}:{int(r['count'])},{r['mean']:+.2f}" for (y, h), r in hy.iterrows()))
