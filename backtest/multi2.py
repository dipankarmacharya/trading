"""Robustness for Keltner long-only on GER40 / EU50 (+US30, NAS100 for reference)."""
exec(open("backtest/multi.py").read().split("data = {}")[0])
rows=[]; yearly={}
for s in ("^GDAXI","^STOXX50E","^DJI","^NDX"):
    d=get(s); cost=MKTS[s][1]
    for T in (20,30,40):
        for lb in (50,100,150,200):
            for st in (3.0,4.0,5.0):
                t=keltner(d,cost,T=T,lb_long=lb,stops={1:st,-1:1.0},long_only=True)
                rows.append(row(s,f"T{T} lb{lb} stop{st:.0f}ATR",t,d))
    base=keltner(d,cost,long_only=True)
    yearly[MKTS[s][0]]=(base.ret.groupby(base.index.year).sum()*100).round(1)
    if s=="^GDAXI": ger=base
    if s=="^STOXX50E": eu=base
g=pd.DataFrame(rows)
for m in ("GER40","EU50","US30","NAS100"):
    x=g[g.mkt==m]
    print(f"\n{m}: {len(x)} settings | PF>1.1 both periods: {((x['PF|08-21']>1.1)&(x['PF|22-now']>1.1)).sum()} | "
          f"PF-top5>1 both: {((x['PF-top5|08-21']>1)&(x['PF-top5|22-now']>1)).sum()} | "
          f"median PF {x['PF|08-21'].median():.2f} -> {x['PF|22-now'].median():.2f}")
print(g[g.mkt=="GER40"].to_string(index=False))
print("\nYearly % (sum of trade returns, default rules):"); print(pd.DataFrame(yearly).to_string())
gd=set(ger.index); ed=set(eu.index)
print(f"\nGER40 vs EU50: {sum(any(abs((a-b).days)<=3 for b in ed) for a in gd)}/{len(gd)} GER40 trades start within 3 days of an EU50 trade; "
      f"monthly corr {pd.concat([monthly(ger),monthly(eu)],axis=1).fillna(0).corr().iloc[0,1]:.2f}")
# GER40 vs US Keltner (US500 L+S, the live one)
us=keltner(get('^GSPC'),.0003)
print(f"GER40 vs live US500 Keltner monthly corr {pd.concat([monthly(ger),monthly(us)],axis=1).fillna(0).corr().iloc[0,1]:.2f}")
print("GER40 avg hold days", round(ger.days.mean(),1), "| last 8 trades:"); print(ger.tail(8))
