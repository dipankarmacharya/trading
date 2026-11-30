"""Dry run of the new reminder jobs (nothing is sent to Telegram)."""
import sys, os, warnings; warnings.filterwarnings("ignore")
from datetime import datetime, timezone
sys.path.insert(0, "backtest"); os.environ.pop("TELEGRAM_TOKEN", None)
import sig_new as S
def at(s): return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
for t, fn in [("2026-11-30T15:50", S.usdjpy_close_message), ("2026-11-28T15:50", S.usdjpy_close_message),
              ("2026-11-30T14:00", S.us_open_message), ("2026-11-24T14:00", S.us_open_message), ("2026-11-27T14:00", S.us_open_message),
              ("2026-12-01T14:00", S.us_open_message), ("2026-11-26T14:00", S.us_open_message),
              ("2026-11-30T07:30", S.dax_open_message), ("2026-11-27T07:30", S.dax_open_message)]:
    try: m = fn(at(t), False)
    except Exception as e: m = f"ERROR {e!r}"
    print(f"\n######## {fn.__name__} at {t} UTC\n" + (m or "(silent: nothing to send)"))
os.environ["SIGNAL_JOB"] = "usdjpy_close"; S.main()
