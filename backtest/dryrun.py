"""Dry run of the LIVE bot (main's signals.py copy): what each job WOULD send at given times. Nothing is sent to Telegram."""
import sys, os, warnings; warnings.filterwarnings("ignore")
from datetime import datetime, timezone
sys.path.insert(0, "backtest"); os.environ.pop("TELEGRAM_TOKEN", None)
import sig_main as S
S.send = lambda m: print("[would SEND]\n" + m)            # safety: never send
def at(s): return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
plan = [("2026-11-28T01:40", ["rsi2", "d5", "keltner", "keltner_dax", "tom", "drop"]),   # missed Saturday run
        ("2026-11-28T02:10", ["tt"]),                                                   # missed Saturday TT check
        ("2026-11-29T13:30", ["rsi2", "d5", "keltner", "keltner_dax", "tom", "drop", "btc"]),  # state right now
        ("2026-11-30T00:25", ["btc"])]                                                  # Monday morning crypto (uses data up to now)
F = {"rsi2": S.rsi2_message, "d5": S.d5_message, "keltner": S.keltner_message, "keltner_dax": S.keltner_dax_message,
     "tom": S.tom_message, "btc": S.btc_message, "drop": S.drop_message}
for t, jobs in plan:
    now = at(t); print(f"\n################ {t} UTC ################")
    for j in jobs:
        try:
            m = S.tt_message(now, reminder=False, test=False) if j == "tt" else F[j](now, False)
            print(f"--- {j}: " + ("(silent: nothing to send)" if not m else "\n" + m))
        except Exception as e:
            print(f"--- {j}: ERROR {e!r}")
print("\nDAX holiday check Mon 30 Nov / Tue 1 Dec:", [S.next_xetra_session(__import__('pandas').Timestamp(d)) for d in ("2026-11-27", "2026-11-30")])
