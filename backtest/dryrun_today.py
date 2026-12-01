"""What every job would have sent today (Tue 1 Dec), with test=True so silent jobs show their status. Nothing is sent."""
import sys, os, warnings; warnings.filterwarnings("ignore")
from datetime import datetime, timezone
sys.path.insert(0, "backtest"); os.environ.pop("TELEGRAM_TOKEN", None)
import sig_main as S
def at(s): return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
for t, name, fn in [("2026-12-01T00:26", "btc", S.btc_message), ("2026-12-01T01:42", "rsi2", S.rsi2_message),
                    ("2026-12-01T01:42", "d5", S.d5_message), ("2026-12-01T01:42", "keltner_dax", S.keltner_dax_message),
                    ("2026-12-01T01:42", "drop", S.drop_message), ("2026-12-01T07:36", "dax_open", S.dax_open_message),
                    ("2026-12-01T14:02", "us_open (tonight)", S.us_open_message)]:
    try:
        real = fn(at(t), False); full = fn(at(t), True)
    except Exception as e:
        real, full = None, f"ERROR {e!r}"
    print(f"\n######## {name} @ {t}: {'WOULD SEND' if real else 'silent (nothing to do)'}\n{full}")
