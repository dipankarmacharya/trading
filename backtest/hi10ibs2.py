exec(open("backtest/hi10ibs.py").read().split("rows = []")[0])
import warnings; warnings.filterwarnings("ignore")
rng = np.random.default_rng(1)
for s in ("^DJI", "^GSPC"):
    d = get(s); cost = MKTS[s][1]; H, L, C = d.High, d.Low, d.Close; Cv, Hv = C.values, H.values
    ibs = ((C - L) / (H - L).replace(0, np.nan)).fillna(.5)
    sig = ((H > H.shift().rolling(10).max()) & (ibs < .15)).values
    t = generic(d, cost, sig, lambda j: Cv[j] > Hv[j - 1]); x = t.ret; pf = x[x > 0].sum() / -x[x < 0].sum()
    pfs, pfs_w = [], []
    weak = np.where((ibs < .15).values)[0]
    for k in range(300):
        pick = np.zeros(len(d), bool); pick[rng.choice(np.arange(200, len(d) - 2), size=sig.sum(), replace=False)] = True
        tt_ = generic(d, cost, pick, lambda j: Cv[j] > Hv[j - 1]); y = tt_.ret; pfs.append(y[y > 0].sum() / -y[y < 0].sum())
        pick = np.zeros(len(d), bool); pick[rng.choice(weak[weak > 200], size=sig.sum(), replace=False)] = True     # any weak close
        tt_ = generic(d, cost, pick, lambda j: Cv[j] > Hv[j - 1]); y = tt_.ret; pfs_w.append(y[y > 0].sum() / -y[y < 0].sum())
    print(f"{MKTS[s][0]}: real PF {pf:.2f} ({len(t)} trades) | random days: median {np.median(pfs):.2f}, 95th pct {np.percentile(pfs,95):.2f} "
          f"| random weak-close (IBS<0.15) days: median {np.median(pfs_w):.2f}, 95th pct {np.percentile(pfs_w,95):.2f}")
    y = t.ret.groupby(t.index.year).sum() * 100
    print("   yearly %:", " ".join(f"{a}:{b:+.1f}" for a, b in y.items()))
    print(f"   avg trade {x.mean()*100:+.2f}%, avg days {t.days.mean():.1f}, worst {x.min()*100:+.1f}%")
