"""Check the bot's wr_state replay matches the backtest, and show messages (nothing sent)."""
import sys, os, warnings; warnings.filterwarnings("ignore")
from datetime import datetime, timezone
sys.path.insert(0, "backtest"); os.environ.pop("TELEGRAM_TOKEN", None)
import sig_wr as S
exec(open("backtest/williams_r2.py").read().split("for m, d in D.items():")[0])
df = S.completed_daily("^DJI", datetime.now(timezone.utc)); trades = []; S.wr_state(df, trades)
bot = pd.DataFrame(trades, columns=["t", "e", "x"]).set_index("t"); bot = bot[bot.index >= "2008"]
bot["ret"] = bot.x / bot.e - 1 - .0003
bt = wr(D["US30"], .0003, lb=5)
print(f"bot replay: {len(bot)} trades, avg {bot.ret.mean()*100:+.3f}%, PF {pf(bot.ret):.2f} | backtest: {len(bt)} trades, avg {bt.ret.mean()*100:+.3f}%, PF {pf(bt.ret):.2f}")
print("same signal days:", len(set(bot.index) & set(bt.index)))
print("last 6 bot trades:"); print(bot.tail(6).round(2).to_string())
def at(s): return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
for t in [bot.index[-1].strftime("%Y-%m-%d") + "T23:00", "2026-12-03T01:42"]:
    print(f"\n######## wr_message at {t} UTC (test=True)\n" + (S.wr_message(at(t), True) or "(silent)"))
print("\n######## us_open at the day after the last signal\n" + (S.us_open_message(at((bot.index[-1] + pd.Timedelta(days=1)).strftime("%Y-%m-%d") + "T14:02"), True) or "(silent)"))
