"""Daily trading signals sent to Telegram.

1. USDJPY morning range breakout (weekdays, just after 06:00 broker time)
   Range = 03:00-06:00 broker time. Buy stop at the high, sell stop at the low,
   stop = other side, one cancels the other, close everything at 18:00 broker time.
2. Turnaround Tuesday (Saturday check, Tuesday reminder)
   If Friday's close is below the 25-day SMA: buy Monday open, sell Tuesday close.

Broker time = New York time + 7h (GMT+2 winter / GMT+3 summer, standard for MT brokers).
Data: Yahoo Finance via yfinance (free, can occasionally fail or differ slightly from your broker).
"""
import os
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests
import yfinance as yf

NY = "America/New_York"
NPT = "Asia/Kathmandu"
BROKER_OFFSET = pd.Timedelta(hours=7)

FX_SYMBOL = "JPY=X"                       # USDJPY on Yahoo
TT_SYMBOLS = {"Dow 30": "^DJI", "Nasdaq 100": "^NDX"}
SMA_LEN = 25
EMERGENCY_STOP_PCT = 5.0

ACCOUNT_SIZE = float(os.environ.get("ACCOUNT_SIZE") or 0)   # optional, in USD
RISK_PCT = float(os.environ.get("RISK_PCT") or 1.0)


# ---------------------------------------------------------------- helpers
def send(text: str) -> None:
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    print(text, "\n")
    if not token or not chat:
        print("(TELEGRAM_TOKEN / TELEGRAM_CHAT_ID not set, message printed only)")
        return
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": text}, timeout=30)
    if not r.ok:
        print("Telegram error:", r.status_code, r.text)


def broker_now(now_utc: datetime) -> pd.Timestamp:
    return pd.Timestamp(now_utc).tz_convert(NY).tz_localize(None) + BROKER_OFFSET


def broker_to_npt(ts_broker: pd.Timestamp) -> str:
    t = (ts_broker - BROKER_OFFSET).tz_localize(NY).tz_convert(NPT)
    return t.strftime("%-I:%M%p").lower()


def fetch(symbol: str, period: str, interval: str) -> pd.DataFrame:
    df = yf.Ticker(symbol).history(period=period, interval=interval, auto_adjust=False)
    if df is None or df.empty:
        raise RuntimeError(f"no data returned for {symbol}")
    return df


# ---------------------------------------------------------------- USDJPY
def usdjpy_levels(df: pd.DataFrame, day: pd.Timestamp):
    """df: 5-minute bars with a tz-aware index. day: broker date (normalized)."""
    idx = df.index.tz_convert(NY).tz_localize(None) + BROKER_OFFSET
    b = df.set_axis(idx)
    rng = b[(b.index.normalize() == day) & (b.index.hour >= 3) & (b.index.hour < 6)]
    if len(rng) < 24:                                   # expect 36 five-minute bars
        raise RuntimeError(f"only {len(rng)} bars in the 03:00-06:00 range")
    return float(rng["High"].max()), float(rng["Low"].min())


def usdjpy_message(now_utc: datetime, test: bool = False) -> str:
    bnow = broker_now(now_utc)
    day = bnow.normalize()
    if test and bnow.hour < 6:                          # manual run before 06:00: use the last full range
        day -= pd.Timedelta(days=1)
    while day.dayofweek >= 5:
        day -= pd.Timedelta(days=1)
    df = fetch(FX_SYMBOL, "5d", "5m")
    hi, lo = usdjpy_levels(df, day)
    pips = (hi - lo) * 100
    close_t = broker_to_npt(day + pd.Timedelta(hours=18))
    lines = [
        f"{'[TEST] ' if test else ''}USDJPY morning breakout, {day:%a %d %b}",
        f"Range 03:00-06:00 broker time: {pips:.1f} pips",
        "",
        f"BUY STOP  {hi:.3f}  (stop loss {lo:.3f})",
        f"SELL STOP {lo:.3f}  (stop loss {hi:.3f})",
        "When one fills, cancel the other. No take profit.",
        f"Close anything open and cancel unfilled orders at {close_t} Nepal time (18:00 broker).",
    ]
    if ACCOUNT_SIZE > 0:
        risk_usd = ACCOUNT_SIZE * RISK_PCT / 100
        loss_per_lot = 100_000 * (hi - lo) / hi             # USD lost per 1.00 lot if stopped
        lines.append(f"Size for ${ACCOUNT_SIZE:,.0f} at {RISK_PCT}% risk: {risk_usd / loss_per_lot:.2f} lots")
    lines.append("Levels are from Yahoo data. Check them against your broker's chart; small differences are normal.")
    return "\n".join(lines)


# ---------------------------------------------------------------- Turnaround Tuesday
def tt_signal(df: pd.DataFrame, today: pd.Timestamp, max_age_days: int):
    """Return (friday_date, close, sma) for the latest Friday within max_age_days, or None."""
    d = df.copy()
    d.index = d.index.tz_localize(None) if d.index.tz is not None else d.index
    d["sma"] = d["Close"].rolling(SMA_LEN).mean()
    fridays = d[(d.index.dayofweek == 4) & (d.index.normalize() <= today)
                & (d.index.normalize() >= today - pd.Timedelta(days=max_age_days))]
    if fridays.empty:
        return None
    row = fridays.iloc[-1]
    return fridays.index[-1], float(row["Close"]), float(row["sma"])


def tt_message(now_utc: datetime, reminder: bool, test: bool = False) -> str | None:
    today = pd.Timestamp(now_utc).tz_convert(NY).tz_localize(None).normalize()
    lines, any_signal = [], False
    for name, sym in TT_SYMBOLS.items():
        try:
            res = tt_signal(fetch(sym, "6mo", "1d"), today, max_age_days=6)
        except Exception as e:
            lines.append(f"{name}: couldn't get data ({e}). Check the chart by hand.")
            continue
        if res is None:
            lines.append(f"{name}: no Friday close found this week (holiday?). No trade.")
            continue
        fri, close, sma = res
        if close < sma:
            any_signal = True
            stop = close * (1 - EMERGENCY_STOP_PCT / 100)
            if reminder:
                lines.append(f"{name}: you should be in a trade. SELL at Tuesday's close "
                             f"(US close is ~2:45am Wednesday Nepal time in winter, ~1:45am in summer).")
            else:
                lines.append(f"{name}: BUY at Monday's open. Friday close {close:,.1f} < SMA{SMA_LEN} {sma:,.1f}. "
                             f"Emergency stop ~{EMERGENCY_STOP_PCT:.0f}% below entry (index level ~{stop:,.0f}).")
        else:
            lines.append(f"{name}: no trade (Friday close {close:,.1f} >= SMA{SMA_LEN} {sma:,.1f}).")
    if reminder and not any_signal and not test:
        return None                                       # nothing to remind about
    head = "Turnaround Tuesday reminder" if reminder else "Turnaround Tuesday weekly check"
    if not reminder and any_signal:
        lines.append("Market reopens about 3:45am Monday Nepal time; buy as soon as you can after that. "
                     "Sell Tuesday at the close.")
    return f"{'[TEST] ' if test else ''}{head}\n\n" + "\n".join(lines)


# ---------------------------------------------------------------- main
def main() -> None:
    now = datetime.now(timezone.utc)
    test = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" or "--test" in sys.argv
    bnow = broker_now(now)
    jobs = []
    if test:
        jobs = ["usdjpy", "tt"]
    else:
        if bnow.dayofweek <= 4 and bnow.hour == 6:
            jobs.append("usdjpy")
        if now.weekday() == 5:
            jobs.append("tt")
        if now.weekday() == 1 and now.hour >= 12:
            jobs.append("tt_reminder")
    if not jobs:
        print(f"Nothing to do at {now:%Y-%m-%d %H:%M} UTC (broker {bnow:%a %H:%M}).")
        return
    for job in jobs:
        try:
            if job == "usdjpy":
                send(usdjpy_message(now, test))
            else:
                msg = tt_message(now, reminder=(job == "tt_reminder"), test=test)
                if msg:
                    send(msg)
        except Exception as e:
            send(f"Signal bot problem ({job}): {e}\nCheck the chart by hand today.")


if __name__ == "__main__":
    main()
