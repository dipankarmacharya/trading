exec(open("backtest/hi10ibs.py").read().split("rows = []")[0])
import warnings; warnings.filterwarnings("ignore")
d = get("^DJI"); cost = MKTS["^DJI"][1]; H, L, C = d.High, d.Low, d.Close; Cv, Hv = C.values, H.values
ibs = ((C - L) / (H - L).replace(0, np.nan)).fillna(.5)
fb = generic(d, cost, ((H > H.shift().rolling(10).max()) & (ibs < .15)).values, lambda j: Cv[j] > Hv[j - 1])
t_tt = tt(d, cost)
def held(t, extra=1):
    s = pd.Series(0, index=d.index)
    for ts, r in t.iterrows():
        i = d.index.get_loc(ts); s.iloc[i + 1:i + 1 + int(r.days) + extra] = 1
    return s
h_fb, h_tt = held(fb), held(t_tt, 0)
both = ((h_fb > 0) & (h_tt > 0)).sum()
print(f"FB trades {len(fb)} ({len(fb)/ (len(d)/252):.1f}/yr), held {h_fb.sum()} days; TT holds {h_tt.sum()} days; days BOTH hold US30: {both} "
      f"({both / h_fb.sum() * 100:.0f}% of FB days); FB trades overlapping a TT trade: {sum(((h_tt.iloc[d.index.get_loc(ts)+1:d.index.get_loc(ts)+1+int(r.days)]>0).any()) for ts, r in fb.iterrows())}")
y = fb.ret.groupby(fb.index.year).sum()
print(f"total sum of trade returns {fb.ret.sum()*100:.1f}% | 2020 alone {y.get(2020,0)*100:.1f}% | without 2020: PF "
      f"{(lambda x: x[x>0].sum()/-x[x<0].sum())(fb.ret[fb.index.year != 2020]):.2f}, avg {fb.ret[fb.index.year != 2020].mean()*100:+.2f}%")
top = fb.ret.sort_values(ascending=False).head(5); print("5 best trades:", ", ".join(f"{i:%Y-%m-%d} {v*100:+.1f}%" for i, v in top.items()))
print("trades per year:", " ".join(f"{a}:{b}" for a, b in fb.groupby(fb.index.year).size().items()))
# book-level: monthly returns of the whole live book (US: RSI2 US500, RSI2 NAS100 half, Keltner US500, Drop x2, TT US30+NAS100, ToM; DAX: Keltner L, TT)
sp, nd = get("^GSPC"), get("^NDX"); dx = get("^GDAXI")
parts = [monthly(rsi2(sp, 3e-4)), monthly(rsi2(nd, 3e-4)) * .5, monthly(keltner(sp, 3e-4)), monthly(drop(sp, 3e-4)), monthly(drop(nd, 3e-4)),
         monthly(tt(d, 3e-4)), monthly(tt(nd, 3e-4)), monthly(tom(sp, 3e-4)), monthly(keltner(dx, 4e-4, long_only=True)), monthly(tt(dx, 4e-4)) * .5]
book = pd.concat(parts, axis=1).fillna(0).sum(axis=1); book = book[book.index >= pd.Period("2008-01", "M")]
fbm = monthly(fb).reindex(book.index).fillna(0)
for lab, s in (("book", book), ("book + FB(US30)", book + fbm)):
    for a, b, p in (("2008-01", "2021-12", "08-21"), ("2022-01", "2030-12", "22-now")):
        x = s[(s.index >= pd.Period(a, "M")) & (s.index <= pd.Period(b, "M"))]; e = (1 + x).cumprod()
        print(f"  {lab:16s} {p}: {x.mean()*1200:.1f}%/yr  monthly Sharpe {x.mean()/x.std()*np.sqrt(12):.2f}  maxDD {(e/e.cummax()-1).min()*100:.1f}%  losing months {(x<0).mean()*100:.0f}%")
print("corr FB vs book (monthly):", round(pd.concat([fbm, book], axis=1).corr().iloc[0, 1], 2))
