"""Daily trading signals sent to Telegram.

1. USDJPY morning range breakout (weekdays, just after 06:00 broker time)
   Range = 03:00-06:00 broker time. Buy stop at the high, sell stop at the low,
   stop = other side, one cancels the other, close everything at 18:00 broker time.
2. Turnaround Tuesday (Saturday check, Tuesday reminder)
   If Friday's close is below the 25-day SMA: buy Monday open, sell Tuesday close.

3. RSI(2) pullback on the Nasdaq 100 and S&P 500 (checked every weekday morning, Nepal time)
   Buy at the next US open when RSI(2) < 10 and the close is above the 200-day EMA.
   Stop loss 5% below entry. Take profit = the close at which RSI(2) would cross 50
   (moves each day, the bot sends the new level). Exit at the close after 10 days if neither hits.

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

# What each market is called on your MT5 (Elev8). Change the right side if your symbol differs.
MT5_NAME = {
    "USDJPY": "USDJPY",
    "Dow 30": "US30",
    "Nasdaq 100": "NAS100",
    "S&P 500": "US500",
}


def label(name: str) -> str:
    """'Nasdaq 100' -> 'NAS100 (Nasdaq 100)'."""
    mt5 = MT5_NAME.get(name, name)
    return mt5 if mt5 == name else f"{mt5} ({name})"


def header(strategy: str, names, test: bool) -> str:
    assets = ", ".join(MT5_NAME.get(n, n) for n in names)
    return f"{'[TEST] ' if test else ''}{strategy}\nTrade on MT5: {assets}\n"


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
        header(f"USDJPY morning breakout, {day:%a %d %b}", ["USDJPY"], test),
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
            lines.append(f"{label(name)}: couldn't get data ({e}). Check the chart by hand.")
            continue
        if res is None:
            lines.append(f"{label(name)}: no Friday close found this week (holiday?). No trade.")
            continue
        fri, close, sma = res
        if close < sma:
            any_signal = True
            stop = close * (1 - EMERGENCY_STOP_PCT / 100)
            if reminder:
                lines.append(f"{label(name)}: you should be in a trade. SELL at Tuesday's close "
                             f"(US close is ~2:45am Wednesday Nepal time in winter, ~1:45am in summer).")
            else:
                lines.append(f"{label(name)}: BUY at Monday's open. Friday close {close:,.1f} < SMA{SMA_LEN} {sma:,.1f}. "
                             f"Emergency stop ~{EMERGENCY_STOP_PCT:.0f}% below entry (index level ~{stop:,.0f}).")
        else:
            lines.append(f"{label(name)}: no trade (Friday close {close:,.1f} >= SMA{SMA_LEN} {sma:,.1f}).")
    if reminder and not any_signal and not test:
        return None                                       # nothing to remind about
    head = "Turnaround Tuesday reminder" if reminder else "Turnaround Tuesday weekly check"
    if not reminder and any_signal:
        lines.append("Market reopens about 3:45am Monday Nepal time; buy as soon as you can after that. "
                     "Sell Tuesday at the close.")
    return header(head, TT_SYMBOLS, test) + "\n" + "\n".join(lines)


# ---------------------------------------------------------------- RSI(2) pullback
RSI2_SYMBOLS = {"Nasdaq 100": "^NDX", "S&P 500": "^GSPC"}
RSI2_ENTRY = 10          # buy when RSI(2) is below this
RSI2_EMA = 200           # only when the close is above this EMA
RSI2_STOP_PCT = 5.0
RSI2_MAX_DAYS = 10


def rsi2_state(df: pd.DataFrame) -> dict:
    """Replay the strategy over daily bars and return where things stand after the last bar.

    df: completed daily bars with Open/High/Low/Close. No memory needed between runs:
    the position is worked out from price history every time.
    """
    c = df["Close"]
    d = c.diff()
    au = d.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    ad = (-d.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
    rsi = 100 - 100 / (1 + au / ad)
    ema = c.ewm(span=RSI2_EMA, adjust=False).mean()
    tp = c + (ad - au).clip(lower=0)            # close needed next day for RSI(2) > 50
    sig = (rsi < RSI2_ENTRY) & (c > ema)
    O, H, L, C = (df[k].values for k in ("Open", "High", "Low", "Close"))
    n, i = len(df), RSI2_EMA
    last = None
    while i < n:
        if not sig.iloc[i]:
            i += 1
            continue
        if i == n - 1:                          # signal on the last bar: buy at the next open
            return dict(state="new", signal_day=df.index[i], close=C[i], rsi=rsi.iloc[i],
                        ema=ema.iloc[i], tp=tp.iloc[i])
        e = O[i + 1]
        stop = e * (1 - RSI2_STOP_PCT / 100)
        j = i + 1
        while True:
            day_no = j - i
            if L[j] <= stop:
                last = dict(how="stop loss", px=min(O[j], stop))
                break
            x = tp.iloc[j - 1]
            if H[j] >= x and (j > i + 1 or x > e):
                last = dict(how="exit level (take profit)", px=max(O[j], x) if j > i + 1 else x)
                break
            if day_no >= RSI2_MAX_DAYS:
                last = dict(how=f"{RSI2_MAX_DAYS}-day time exit", px=C[j])
                break
            if j == n - 1:                      # still open after the last completed bar
                return dict(state="open", entry_day=df.index[i + 1], entry=e, stop=stop,
                            tp=tp.iloc[j], day_no=day_no, close=C[j])
            j += 1
        last.update(entry_day=df.index[i + 1], entry=e, exit_day=df.index[j])
        i = j + 1
    if last and last["exit_day"] == df.index[-1]:
        return dict(state="closed", **last)
    return dict(state="flat", rsi=rsi.iloc[-1], close=C[-1], ema=ema.iloc[-1])


def us_open_npt(day: pd.Timestamp) -> str:
    t = pd.Timestamp(f"{day:%Y-%m-%d} 09:30").tz_localize(NY).tz_convert(NPT)
    return t.strftime("%a %-I:%M%p").replace("AM", "am").replace("PM", "pm")


def next_session(after: pd.Timestamp) -> pd.Timestamp:
    d = after + pd.Timedelta(days=1)
    while d.dayofweek >= 5:
        d += pd.Timedelta(days=1)
    return d


def completed_daily(symbol: str, now_utc: datetime) -> pd.DataFrame:
    df = fetch(symbol, "2y", "1d")
    df.index = df.index.tz_localize(None) if df.index.tz is not None else df.index
    ny_now = pd.Timestamp(now_utc).tz_convert(NY).tz_localize(None)
    if ny_now.hour < 17:                         # drop today's bar if the session isn't finished
        df = df[df.index.normalize() < ny_now.normalize()]
    return df.dropna(subset=["Open", "High", "Low", "Close"])


def rsi2_message(now_utc: datetime, test: bool = False) -> str | None:
    lines, anything = [], False
    for name, sym in RSI2_SYMBOLS.items():
        try:
            df = completed_daily(sym, now_utc)
            s = rsi2_state(df)
        except Exception as e:
            lines.append(f"{label(name)}: couldn't get data ({e}). Check RSI(2) by hand.")
            anything = True
            continue
        last_day = df.index[-1].normalize()
        if s["state"] == "new":
            anything = True
            day = next_session(last_day)
            lines.append(
                f"{label(name)}: BUY at the open, {us_open_npt(day)} Nepal time.\n"
                f"  RSI(2) {s['rsi']:.1f} < {RSI2_ENTRY}, close {s['close']:,.1f} above EMA{RSI2_EMA} {s['ema']:,.1f}.\n"
                f"  Stop loss: {RSI2_STOP_PCT:.0f}% below your fill price.\n"
                f"  Take profit: {(s['tp'] / s['close'] - 1) * 100:+.2f}% from yesterday's close (index {s['tp']:,.1f}). It moves: I'll send a new level each morning while you're in.")
            if ACCOUNT_SIZE > 0:
                notional = ACCOUNT_SIZE * RISK_PCT / RSI2_STOP_PCT
                lines.append(f"  Position size for {RISK_PCT}% risk: about ${notional:,.0f} of the index.")
        elif s["state"] == "open":
            anything = True
            day = next_session(last_day)
            if s["tp"] <= s["close"]:
                lines.append(
                    f"{label(name)}: CLOSE at the open, {us_open_npt(day)} Nepal time. "
                    f"The exit level {s['tp']:,.1f} is already below the price.")
                continue
            lines.append(
                f"{label(name)}: HOLD (day {s['day_no']} of {RSI2_MAX_DAYS}, bought {s['entry_day']:%a %d %b} ~{s['entry']:,.1f}).\n"
                f"  Move take profit to {(s['tp'] / s['close'] - 1) * 100:+.2f}% from yesterday's close (index {s['tp']:,.1f}).\n"
                f"  Stop loss stays at {RSI2_STOP_PCT:.0f}% below your fill.")
            if s["day_no"] == RSI2_MAX_DAYS - 1:
                lines.append("  If neither hits today, close at the US close tonight (last day).")
        elif s["state"] == "closed":
            anything = True
            pct = (s["px"] / s["entry"] - 1) * 100
            lines.append(f"{label(name)}: trade closed yesterday by {s['how']} ({pct:+.2f}%). "
                         f"If yours is still open, close it.")
        else:
            lines.append(f"{label(name)}: no trade (RSI(2) {s['rsi']:.1f}, "
                         f"{'above' if s['close'] > s['ema'] else 'below'} EMA{RSI2_EMA}).")
    if not anything and not test:
        return None                               # quiet days: no message
    return header("RSI(2) pullback", RSI2_SYMBOLS, test) + "\n" + "\n".join(lines) + (
        "\n\nLevels are from the cash index (Yahoo). Your MT5 price can be a bit different, "
        "so use the % distances on your own price.")


# ---------------------------------------------------------------- main
def main() -> None:
    now = datetime.now(timezone.utc)
    # Manual "Run workflow" = test messages. An external scheduler can send mode=auto to act like a scheduled run.
    manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
    test = (manual and os.environ.get("SIGNAL_MODE", "test") != "auto") or "--test" in sys.argv
    bnow = broker_now(now)
    jobs = []
    if test:
        jobs = ["usdjpy", "tt", "rsi2"]
    else:
        if now.weekday() in (1, 2, 3, 4, 5) and now.hour == 1:
            jobs.append("rsi2")
        if bnow.dayofweek <= 4 and bnow.hour == 6:
            jobs.append("usdjpy")
        if now.weekday() == 5 and now.hour == 2:          # only the 02:xx run (01:30 run is RSI(2))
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
            elif job == "rsi2":
                msg = rsi2_message(now, test)
                if msg:
                    send(msg)
            else:
                msg = tt_message(now, reminder=(job == "tt_reminder"), test=test)
                if msg:
                    send(msg)
        except Exception as e:
            send(f"Signal bot problem ({job}): {e}\nCheck the chart by hand today.")


if __name__ == "__main__":
    main()
