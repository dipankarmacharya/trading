"""Daily trading signals sent to Telegram.

1. USDJPY morning range breakout (weekdays, just after 06:00 broker time)
   Range = 03:00-06:00 broker time. Buy stop at the high, sell stop at the low,
   stop loss 0.8 x the range from the entry (just inside the other side; tested Dec 2026 on
   1-minute data 2015-2026: ~+32% more profit per $ risked than a stop at the other side),
   one cancels the other, close everything at 18:00 broker time.
2. Turnaround Tuesday (Saturday check, Tuesday reminder)
   If Friday's close is below the 25-day SMA: buy Monday open, sell Tuesday close.

3. RSI(2) pullback on the Nasdaq 100 and S&P 500 (checked every weekday morning, Nepal time)
   Buy at the next US open when RSI(2) < 10 and the close is above the 200-day EMA.
   Stop loss 5% below entry. Take profit = the close at which RSI(2) would cross 50
   (moves each day, the bot sends the new level). Exit at the close after 10 days if neither hits.

4. Keltner (Kevin Davey S&P algo) on the S&P 500, see README.
5. Turn of the Month on the S&P 500: buy the open after the 5th-last trading day of the month,
   sell the open after the 3rd trading day of the next month. 5% emergency stop.

6. Crypto trend (long only), Bitcoin + Ethereum half each: hold BTCUSD / ETHUSD while the daily close is above its 50-day average,
   cash when below. Checked daily ~6:07am Nepal. Position value max 15% of account, no leverage.

7. Sharp drop, 1-day trade on the S&P 500 and Nasdaq 100: when the close is more than 2.5 x the
   25-day average range below the 10-day high and in the bottom 30% of the day's range,
   buy the next US open and sell the open after.

9. Double-5 (Connors) on NAS100, half size; RSI(2) on NAS100 also half size.
8. Turnaround Tuesday on the DAX (GER40): same rule, buy Monday's DAX open, sell Tuesday's DAX close.
   Half size when the US version fires the same week.
7. Keltner long-only on the DAX (GER40), same rules as 4 but buys only. Signals in the morning,
   trade at the DAX open (~1:45pm Nepal in winter, ~12:45pm in summer).

Broker time = New York time + 7h (GMT+2 winter / GMT+3 summer, standard for MT brokers).
Data: Yahoo Finance via yfinance (free, can occasionally fail or differ slightly from your broker).
"""
import math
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
    "S&P 500": "SPX500",                  # Elev8 calls the S&P 500 CFD SPX500
    "Bitcoin": "BTCUSD",
    "Ethereum": "ETHUSD",
    "DAX 40": "GER40",
}


NOTRADE = "If you don't have this trade, do nothing."


def stop_hint(price: float, pct: float, side: int = 1) -> str:
    """'= ~116 points: if you fill near 7,190, put the stop at ~7,306'"""
    pts = price * pct / 100
    stop = price - pts if side == 1 else price + pts
    return f" = ~{pts:,.0f} points. If you fill near {price:,.0f}, put the stop at ~{stop:,.0f}"


def label(name: str) -> str:
    """'Nasdaq 100' -> 'NAS100 (Nasdaq 100)'."""
    mt5 = MT5_NAME.get(name, name)
    return mt5 if mt5 == name else f"{mt5} ({name})"


# Which account to use. Only these markets fit the small real account at 0.01 lot; everything else goes on the demo.
# Checked Dec 2026: USDJPY 0.01 lot ~ $0.06/pip (a normal stop ~ $1-2); US30 0.01 lot = $0.10/point (a normal loss $50-100).
REAL_OK = {"USDJPY": "REAL account OK (lot below)"}
DEMO_NOTE = "DEMO account only (0.01 lot is too big for your real account)"


def account_line(names) -> str:
    keys = [MT5_NAME.get(n, n) for n in names]
    if keys and all(k in REAL_OK for k in keys):
        return "Account: " + REAL_OK[keys[0]]
    return "Account: " + DEMO_NOTE


def header(strategy: str, names, test: bool) -> str:
    names = list(names)
    assets = ", ".join(MT5_NAME.get(n, n) for n in names)
    return f"{'[TEST] ' if test else ''}{strategy}\nTrade on MT5: {assets}\n{account_line(names)}\n"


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


USDJPY_STOP_FRAC = float(os.environ.get("USDJPY_STOP_FRAC") or 0.8)   # stop distance as a share of the range


def usdjpy_stops(hi: float, lo: float):
    """Stop-loss prices for the buy stop and the sell stop."""
    d = (hi - lo) * USDJPY_STOP_FRAC
    return hi - d, lo + d


def usdjpy_after_range(df: pd.DataFrame, day: pd.Timestamp, hi: float, lo: float):
    """What price did after 06:00 broker. Returns (first_side, first_time, stopped, last_price).
    first_side: +1 if the range high broke first, -1 if the low broke first, 0 if neither yet.
    stopped: after that break, price already reached that trade's stop loss."""
    idx = df.index.tz_convert(NY).tz_localize(None) + BROKER_OFFSET
    b = df.set_axis(idx)
    after = b[(b.index.normalize() == day) & (b.index.hour >= 6)]
    if after.empty:
        return 0, None, False, None
    up = after.index[after["High"] >= hi]
    dn = after.index[after["Low"] <= lo]
    last = float(after["Close"].iloc[-1])
    if len(up) == 0 and len(dn) == 0:
        return 0, None, False, last
    if len(dn) == 0 or (len(up) and up[0] < dn[0]):
        side, t0 = 1, up[0]
    else:
        side, t0 = -1, dn[0]
    buy_sl, sell_sl = usdjpy_stops(hi, lo)
    later = after[after.index >= t0]
    stopped = bool((later["Low"] <= buy_sl).any()) if side == 1 else bool((later["High"] >= sell_sl).any())
    return side, t0, stopped, last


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
    ]
    try:
        side, t0, both, last = usdjpy_after_range(df, day, hi, lo)
    except Exception:
        side, t0, both, last = 0, None, False, None
    buy_sl, sell_sl = usdjpy_stops(hi, lo)
    if side == 0:
        lines += [
            usdjpy_lot_line(pips * USDJPY_STOP_FRAC, hi),
            f"BUY STOP  {hi:.3f}  (stop loss {buy_sl:.3f})",
            f"SELL STOP {lo:.3f}  (stop loss {sell_sl:.3f})",
            "When one fills, cancel the other. No take profit.",
        ]
    elif both:
        first = "high" if side == 1 else "low"
        lines += [
            f"NO TRADE TODAY: price already broke the range {first} at {t0:%H:%M} broker "
            f"and then hit that trade's stop loss. Don't place any orders.",
        ]
    else:
        lvl, stp, word = (hi, buy_sl, "BUY") if side == 1 else (lo, sell_sl, "SELL")
        late = abs(last - lvl) * 100
        risk = abs(last - stp) * 100
        lines += [
            f"BREAKOUT ALREADY HAPPENED: price broke the range {'high' if side == 1 else 'low'} "
            f"{lvl:.3f} at {t0:%H:%M} broker, so MT5 won't accept a {'buy' if side == 1 else 'sell'} stop there.",
            f"{word} AT MARKET now (last price ~{last:.3f}, {late:.1f} pips past the level), "
            f"stop loss {stp:.3f} (~{risk:.0f} pips risk).",
            usdjpy_lot_line(risk, last),
            f"Do NOT place the {'sell' if side == 1 else 'buy'} stop. No take profit.",
            "If price has already run far past the level, skipping today is fine.",
        ]
    lines.append(f"Close anything open and cancel unfilled orders at {close_t} Nepal time (18:00 broker).")
    if ACCOUNT_SIZE > 0:
        risk_usd = ACCOUNT_SIZE * RISK_PCT / 100
        loss_per_lot = 100_000 * (hi - lo) * USDJPY_STOP_FRAC / hi   # USD lost per 1.00 lot if stopped
        lines.append(f"Size for ${ACCOUNT_SIZE:,.0f} at {RISK_PCT}% risk: {risk_usd / loss_per_lot:.2f} lots")
    lines.append("Levels are from Yahoo data. Check them against your broker's chart; small differences are normal.")
    return "\n".join(lines)


def usdjpy_lot_line(stop_pips: float, price: float) -> str:
    """One line: stop distance and a lot that keeps a full loss near USDJPY_RISK_USD (default $6.5)."""
    risk_usd = float(os.environ.get("USDJPY_RISK_USD") or 6.5)
    per_pip_001 = 1000 * 0.01 / price                      # $ per pip at 0.01 lot (~$0.062)
    lot = int(risk_usd / (stop_pips * per_pip_001 * 100) * 100) / 100
    lot = min(max(lot, 0.01), 0.05)
    loss = stop_pips * per_pip_001 * lot * 100
    return f"Stop distance: {stop_pips:.0f} pips -> use {lot:.2f} lot (lose ~${loss:.1f} if stopped)"


# ---------------------------------------------------------------- Turnaround Tuesday
def tt_signal(df: pd.DataFrame, today: pd.Timestamp, max_age_days: int):
    """Return (friday_date, close, sma) for the latest Friday within max_age_days, or None."""
    d = df.copy()
    d.index = d.index.tz_localize(None) if d.index.tz is not None else d.index
    raw_fridays = d[(d.index.dayofweek == 4) & (d.index.normalize() <= today)
                    & (d.index.normalize() >= today - pd.Timedelta(days=max_age_days))]
    d = d.dropna(subset=["Close"])               # Yahoo sometimes returns a row with no prices
    d["sma"] = d["Close"].rolling(SMA_LEN).mean()
    fridays = d[(d.index.dayofweek == 4) & (d.index.normalize() <= today)
                & (d.index.normalize() >= today - pd.Timedelta(days=max_age_days))]
    if fridays.empty:
        if not raw_fridays.empty:                # Friday row exists but its prices are missing
            raise RuntimeError("Friday's close is missing in the data feed")
        return None
    row = fridays.iloc[-1]
    close, sma = float(row["Close"]), float(row["sma"])
    if not (math.isfinite(close) and math.isfinite(sma)):
        raise RuntimeError(f"bad price data (close={close}, SMA{SMA_LEN}={sma})")
    return fridays.index[-1], close, sma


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
                lines.append(f"{label(name)}: CLOSE your BUY at Tuesday's US close "
                             f"(~2:45am Wednesday Nepal time in winter, ~1:45am in summer). {NOTRADE}")
            else:
                lines.append(f"{label(name)}: OPEN BUY at Monday's open. Friday close {close:,.1f} < SMA{SMA_LEN} {sma:,.1f}.\n"
                             f"  Stop loss: ~{EMERGENCY_STOP_PCT:.0f}% below your fill (emergency only, index ~{stop:,.0f}). "
                             f"No take profit. Close: Tuesday at the US close.")
        else:
            lines.append(f"{label(name)}: no trade (Friday close {close:,.1f} >= SMA{SMA_LEN} {sma:,.1f}).")
    us_signal = any_signal
    if not reminder and any_signal:
        lines.append("US: market reopens about 3:45am Monday Nepal time; open the BUY as soon as you can after that. "
                     "Close it Tuesday at the US close.")
    dax_line, dax_signal = tt_dax_line(now_utc, reminder)
    lines.append("")
    lines.append(dax_line)
    any_signal = any_signal or dax_signal
    if us_signal and dax_signal:
        lines.append("\nBoth the US and the DAX fired this week: it's mostly the same bet, "
                     "so use HALF your normal size on each.")
    if reminder and not any_signal and not test:
        return None                                       # nothing to remind about
    head = "Turnaround Tuesday reminder" if reminder else "Turnaround Tuesday weekly check"
    return header(head, list(TT_SYMBOLS) + [TT_DAX_SYMBOL[0]], test) + "\n" + "\n".join(lines)


TT_DAX_SYMBOL = ("DAX 40", "^GDAXI")


def de_time_npt(day: pd.Timestamp, hhmm: str) -> str:
    t = pd.Timestamp(f"{day:%Y-%m-%d} {hhmm}").tz_localize("Europe/Berlin").tz_convert(NPT)
    return t.strftime("%a %-I:%M%p").replace("AM", "am").replace("PM", "pm")


def tt_dax_line(now_utc: datetime, reminder: bool):
    """Turnaround Tuesday on the DAX: Friday close < SMA25 -> buy Monday's DAX open, sell Tuesday's DAX close."""
    name, sym = TT_DAX_SYMBOL
    lab = label(name)
    today = pd.Timestamp(now_utc).tz_convert("Europe/Berlin").tz_localize(None).normalize()
    try:
        res = tt_signal(fetch(sym, "6mo", "1d"), today, max_age_days=6)
    except Exception as e:
        return f"{lab}: couldn't get data ({e}). Check the chart by hand.", False
    if res is None:
        return f"{lab}: no Friday close found this week (holiday?). No trade.", False
    fri, close, sma = res
    if close >= sma:
        return f"{lab}: no trade (Friday close {close:,.1f} >= SMA{SMA_LEN} {sma:,.1f}).", False
    mon = next_xetra_session(fri)
    if mon.dayofweek != 0:
        return f"{lab}: signal, but Monday is a German market holiday, so no trade this week.", False
    tue = next_xetra_session(mon)
    if reminder:
        return (f"{lab}: CLOSE your BUY at the DAX close today, {de_time_npt(tue, '17:30')} Nepal time. {NOTRADE}",
                True)
    stop = close * (1 - EMERGENCY_STOP_PCT / 100)
    return (f"{lab}: OPEN BUY at the DAX open, {de_time_npt(mon, '09:00')} Nepal time. "
            f"Friday close {close:,.1f} < SMA{SMA_LEN} {sma:,.1f}.\n"
            f"  Stop loss: ~{EMERGENCY_STOP_PCT:.0f}% below your fill (emergency only, index ~{stop:,.0f}). No take profit.\n"
            f"  Close: Tuesday at the DAX close, {de_time_npt(tue, '17:30')} Nepal time.", True)


# ---------------------------------------------------------------- RSI(2) pullback
RSI2_SYMBOLS = {"Nasdaq 100": "^NDX", "S&P 500": "^GSPC"}
RSI2_ENTRY = 10          # buy when RSI(2) is below this
RSI2_EMA = 200           # only when the close is above this EMA
RSI2_STOP_PCT = 5.0
RSI2_MAX_DAYS = 10
RSI2_HALF = {"Nasdaq 100"}   # NAS100 shares its slot with Double-5: half size each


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


def nyse_holidays(years) -> set:
    import holidays
    return {pd.Timestamp(d) for d in holidays.financial_holidays("NYSE", years=list(years))}


def trading_days(start: pd.Timestamp, end: pd.Timestamp) -> pd.DatetimeIndex:
    """NYSE trading days between start and end (weekdays minus exchange holidays)."""
    days = pd.bdate_range(start.normalize(), end.normalize())
    hol = nyse_holidays(range(start.year, end.year + 1))
    return days[~days.isin(list(hol))]


def next_session(after: pd.Timestamp) -> pd.Timestamp:
    d = after.normalize() + pd.Timedelta(days=1)
    hol = nyse_holidays({d.year, d.year + 1})
    while d.dayofweek >= 5 or d in hol:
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
                f"{label(name)}: OPEN BUY at the open, {us_open_npt(day)} Nepal time"
                f"{' (HALF size: NAS100 is split with Double-5)' if name in RSI2_HALF else ''}.\n"
                f"  RSI(2) {s['rsi']:.1f} < {RSI2_ENTRY}, close {s['close']:,.1f} above EMA{RSI2_EMA} {s['ema']:,.1f}.\n"
                f"  Stop loss: {RSI2_STOP_PCT:.0f}% below your fill{stop_hint(s['close'], RSI2_STOP_PCT)}.\n"
                f"  Take profit: {(s['tp'] / s['close'] - 1) * 100:+.2f}% from yesterday's close (index {s['tp']:,.1f}). It moves: I'll send a new level each morning while you're in.")
            if ACCOUNT_SIZE > 0:
                notional = ACCOUNT_SIZE * RISK_PCT / RSI2_STOP_PCT
                lines.append(f"  Position size for {RISK_PCT}% risk: about ${notional:,.0f} of the index.")
        elif s["state"] == "open":
            anything = True
            day = next_session(last_day)
            if s["tp"] <= s["close"]:
                lines.append(
                    f"{label(name)}: CLOSE your BUY at the open, {us_open_npt(day)} Nepal time. "
                    f"The exit level {s['tp']:,.1f} is already below the price. {NOTRADE}")
                continue
            lines.append(
                f"{label(name)}: HOLD your BUY (day {s['day_no']} of {RSI2_MAX_DAYS}, opened {s['entry_day']:%a %d %b} ~{s['entry']:,.1f}). {NOTRADE}\n"
                f"  Move take profit to {(s['tp'] / s['close'] - 1) * 100:+.2f}% from yesterday's close (index {s['tp']:,.1f}).\n"
                f"  Stop loss stays at {RSI2_STOP_PCT:.0f}% below your fill.")
            if s["day_no"] == RSI2_MAX_DAYS - 1:
                lines.append("  If neither hits today, close at the US close tonight (last day).")
        elif s["state"] == "closed":
            anything = True
            pct = (s["px"] / s["entry"] - 1) * 100
            lines.append(f"{label(name)}: BUY closed yesterday by {s['how']} ({pct:+.2f}%). "
                         f"If yours is still open, CLOSE it now. {NOTRADE}")
        else:
            lines.append(f"{label(name)}: no trade (RSI(2) {s['rsi']:.1f}, "
                         f"{'above' if s['close'] > s['ema'] else 'below'} EMA{RSI2_EMA}).")
    if not anything and not test:
        return None                               # quiet days: no message
    return header("RSI(2) pullback", RSI2_SYMBOLS, test) + "\n" + "\n".join(lines) + (
        "\n\nLevels are from the cash index (Yahoo). Your MT5 price can be a bit different, "
        "so use the % distances on your own price.")


# ---------------------------------------------------------------- Double-5 (Larry Connors, QS version) on NAS100
D5_SYMBOL = ("Nasdaq 100", "^NDX")
D5_N = 5                 # buy when the close is the lowest close of the last 5 days...
D5_SMA = 200             # ...and above the 200-day simple average
D5_STOP_PCT = 5.0
D5_MAX_DAYS = 10


def d5_state(df: pd.DataFrame) -> dict:
    """Replay Double-5 over completed daily bars. Entry next open after a signal close; exit at the next open after
    a close at the 5-day high, after 10 days, or at the 5% stop. Returns the state after the last bar."""
    c = df["Close"]
    sma = c.rolling(D5_SMA).mean()
    lo, hi = c.rolling(D5_N).min(), c.rolling(D5_N).max()
    sig = ((c <= lo) & (c > sma)).values
    O, L, C, HI = df["Open"].values, df["Low"].values, c.values, hi.values
    n, i, last = len(df), D5_SMA, None
    while i < n:
        if not sig[i]:
            i += 1
            continue
        if i == n - 1:
            return dict(state="new", close=C[i], low5=lo.iloc[i], sma=sma.iloc[i])
        e = O[i + 1]
        stop = e * (1 - D5_STOP_PCT / 100)
        j = i + 1
        while True:
            day_no = j - i
            if L[j] <= stop:
                last = dict(how="stop loss", px=min(O[j], stop), exit_day=df.index[j], entry=e)
                break
            if C[j] >= HI[j] or day_no >= D5_MAX_DAYS:
                why = "5-day high close" if C[j] >= HI[j] else f"{D5_MAX_DAYS}-day time exit"
                if j == n - 1:
                    return dict(state="exit", why=why, entry=e, entry_day=df.index[i + 1], close=C[j])
                last = dict(how=why, px=O[j + 1], exit_day=df.index[j + 1], entry=e)
                j += 1
                break
            if j == n - 1:
                return dict(state="open", entry=e, entry_day=df.index[i + 1], day_no=day_no, close=C[j], high5=HI[j])
            j += 1
        i = j + 1 if last["exit_day"] != df.index[j] else j
    if last and last["exit_day"] == df.index[-1] and last["how"] == "stop loss":
        return dict(state="stopped", **last)
    return dict(state="flat", close=C[-1], low5=lo.iloc[-1], sma=sma.iloc[-1])


def d5_message(now_utc: datetime, test: bool = False) -> str | None:
    name, sym = D5_SYMBOL
    lab = label(name)
    try:
        df = completed_daily(sym, now_utc)
        s = d5_state(df)
    except Exception as e:
        return header("Double-5 (Connors) on NAS100", [name], test) + f"\n{lab}: couldn't get data ({e}). Check by hand."
    day = us_open_npt(next_session(df.index[-1].normalize()))
    if s["state"] == "new":
        body = (f"{lab}: OPEN BUY at the open, {day} Nepal time (HALF size: NAS100 is split with RSI(2)).\n"
                f"  Close {s['close']:,.1f} is the lowest close of the last {D5_N} days and above SMA{D5_SMA} {s['sma']:,.1f}.\n"
                f"  Stop loss: {D5_STOP_PCT:.0f}% below your fill{stop_hint(s['close'], D5_STOP_PCT)}.\n"
                f"  No take profit: I'll tell you when to close.")
    elif s["state"] == "exit":
        pct = (s["close"] / s["entry"] - 1) * 100
        body = f"{lab}: CLOSE your BUY at the open, {day} Nepal time ({s['why']}; {pct:+.2f}% so far from ~{s['entry']:,.1f}). {NOTRADE}"
    elif s["state"] == "open":
        pct = (s["close"] / s["entry"] - 1) * 100
        body = (f"{lab}: HOLD your BUY (day {s['day_no']} of {D5_MAX_DAYS}, bought {s['entry_day']:%a %d %b} ~{s['entry']:,.1f}, {pct:+.2f}%).\n"
                f"  Close signal comes when the index closes at a {D5_N}-day high (now {s['high5']:,.1f}). Stop stays {D5_STOP_PCT:.0f}% below your fill.")
    elif s["state"] == "stopped":
        body = f"{lab}: BUY hit its stop loss yesterday ({(s['px'] / s['entry'] - 1) * 100:+.2f}%). If yours is still open, CLOSE it now. {NOTRADE}"
    else:
        if not test:
            return None
        body = f"{lab}: no trade (close {s['close']:,.1f}, {D5_N}-day low {s['low5']:,.1f}, SMA{D5_SMA} {s['sma']:,.1f})."
    return header("Double-5 (Connors) on NAS100", [name], test) + "\n" + body + \
        "\n\nLevels are from the cash index (Yahoo). Use the % on your own MT5 price."


# ---------------------------------------------------------------- Williams %R dip-buy (US30)
WR_SYMBOL = ("Dow 30", "^DJI")
WR_LB = 5                # range = highest high / lowest low of the last 5 days (incl. today)
WR_THR = 0.10            # buy when the close is in the bottom 10% of that range...
WR_SMA = 200             # ...and above the 200-day simple average
WR_STOP_PCT = 5.0
WR_MAX_DAYS = 10


def wr_state(df: pd.DataFrame, trades: list | None = None) -> dict:
    """Replay the Williams %R dip-buy over completed daily bars. Entry next open after a signal close; exit at the next
    open after a close above the middle of the 5-day range, after 10 days, or at the 5% stop."""
    c = df["Close"]
    sma = c.rolling(WR_SMA).mean()
    hh, ll = df["High"].rolling(WR_LB).max(), df["Low"].rolling(WR_LB).min()
    rng = (hh - ll).replace(0, float("nan"))
    sig = ((c > sma) & ((c - ll) / rng <= WR_THR)).values
    O, L, C, HH, LL = df["Open"].values, df["Low"].values, c.values, hh.values, ll.values
    n, i, last = len(df), WR_SMA, None
    while i < n:
        if not sig[i]:
            i += 1
            continue
        if i == n - 1:
            return dict(state="new", close=C[i], low=LL[i], high=HH[i], sma=sma.iloc[i])
        e = O[i + 1]
        stop = e * (1 - WR_STOP_PCT / 100)
        j = i + 1
        while True:
            day_no = j - i
            mid = (HH[j] + LL[j]) / 2
            if L[j] <= stop:
                last = dict(how="stop loss", px=min(O[j], stop), exit_day=df.index[j], entry=e)
                if trades is not None: trades.append((df.index[i], e, last["px"]))
                break
            if C[j] > mid or day_no >= WR_MAX_DAYS:
                why = "closed above the middle of the 5-day range" if C[j] > mid else f"{WR_MAX_DAYS}-day time exit"
                if j == n - 1:
                    return dict(state="exit", why=why, entry=e, entry_day=df.index[i + 1], close=C[j])
                last = dict(how=why, px=O[j + 1], exit_day=df.index[j + 1], entry=e)
                if trades is not None: trades.append((df.index[i], e, last["px"]))
                j += 1
                break
            if j == n - 1:
                return dict(state="open", entry=e, entry_day=df.index[i + 1], day_no=day_no, close=C[j], mid=mid)
            j += 1
        i = j + 1 if last["exit_day"] != df.index[j] else j
    if last and last["exit_day"] == df.index[-1] and last["how"] == "stop loss":
        return dict(state="stopped", **last)
    return dict(state="flat", close=C[-1], low=LL[-1], high=HH[-1], sma=sma.iloc[-1])


def wr_message(now_utc: datetime, test: bool = False) -> str | None:
    name, sym = WR_SYMBOL
    lab = label(name)
    title = "Williams %R dip-buy on US30"
    try:
        df = completed_daily(sym, now_utc)
        s = wr_state(df)
    except Exception as e:
        return header(title, [name], test) + f"\n{lab}: couldn't get data ({e}). Check by hand."
    day = us_open_npt(next_session(df.index[-1].normalize()))
    if s["state"] == "new":
        pos = (s["close"] - s["low"]) / (s["high"] - s["low"]) * 100
        body = (f"{lab}: OPEN BUY at the open, {day} Nepal time.\n"
                f"  Close {s['close']:,.1f} is in the bottom {pos:.0f}% of the last {WR_LB} days' range "
                f"({s['low']:,.1f}-{s['high']:,.1f}) and above SMA{WR_SMA} {s['sma']:,.1f}.\n"
                f"  Stop loss: {WR_STOP_PCT:.0f}% below your fill{stop_hint(s['close'], WR_STOP_PCT)}.\n"
                f"  No take profit: I'll tell you when to close.")
    elif s["state"] == "exit":
        pct = (s["close"] / s["entry"] - 1) * 100
        body = f"{lab}: CLOSE your BUY at the open, {day} Nepal time ({s['why']}; {pct:+.2f}% so far from ~{s['entry']:,.1f}). {NOTRADE}"
    elif s["state"] == "open":
        pct = (s["close"] / s["entry"] - 1) * 100
        body = (f"{lab}: HOLD your BUY (day {s['day_no']} of {WR_MAX_DAYS}, opened {s['entry_day']:%a %d %b} ~{s['entry']:,.1f}, {pct:+.2f}%).\n"
                f"  Close signal comes when the index closes above {s['mid']:,.1f} (middle of the {WR_LB}-day range). "
                f"Stop stays {WR_STOP_PCT:.0f}% below your fill.")
    elif s["state"] == "stopped":
        body = f"{lab}: BUY hit its stop loss yesterday ({(s['px'] / s['entry'] - 1) * 100:+.2f}%). If yours is still open, CLOSE it now. {NOTRADE}"
    else:
        if not test:
            return None
        body = (f"{lab}: no trade (close {s['close']:,.1f}, {WR_LB}-day range {s['low']:,.1f}-{s['high']:,.1f}, "
                f"SMA{WR_SMA} {s['sma']:,.1f}).")
    return header(title, [name], test) + "\n" + body + \
        "\n\nLevels are from the cash index (Yahoo). Use the % on your own MT5 price."


# ---------------------------------------------------------------- Keltner (Kevin Davey ES algo)
KELT_SYMBOL = ("S&P 500", "^GSPC")
KELT_LONG_LOOKBACK = 100     # long only if close > close 100 days ago
KELT_SHORT_LOOKBACK = 50     # short only if close < close 50 days ago
KELT_T = 30                  # buy when Keltner stochastic < 30, short when > 70
KELT_STOP_ATR = {1: 4.0, -1: 1.0}


def keltner_state(df: pd.DataFrame, long_only: bool = False) -> dict:
    """Replay the strategy over completed daily bars; return where things stand after the last bar."""
    o, h, l, c = (df[k].values for k in ("Open", "High", "Low", "Close"))
    pc = pd.Series(c).shift(1).values
    tr = pd.Series(h - l).combine(pd.Series(abs(h - pc)), max).combine(pd.Series(abs(l - pc)), max).values
    atr5 = pd.Series(tr).rolling(5).mean().values
    atr14 = pd.Series(tr).rolling(14).mean().values
    mid = pd.Series(c).rolling(5).mean().values
    up, lo = mid + 0.5 * atr5, mid - 0.5 * atr5
    ks = 100 * (c - lo) / (up - lo)
    n, T = len(c), KELT_T
    pos, i = 0, max(KELT_LONG_LOOKBACK, KELT_SHORT_LOOKBACK, 20)
    entry = stop = None
    entry_day = None
    last_exit = None
    while i < n:
        if pos == 0:
            sig = 0
            if c[i] > c[i - KELT_LONG_LOOKBACK] and ks[i] < T:
                sig = 1
            elif not long_only and c[i] < c[i - KELT_SHORT_LOOKBACK] and ks[i] > 100 - T:
                sig = -1
            if sig:
                if i == n - 1:
                    return dict(state="new", side=sig, close=c[i], ks=ks[i], atr=atr14[i],
                                stop_dist=KELT_STOP_ATR[sig] * atr14[i])
                pos, entry, entry_day = sig, o[i + 1], df.index[i + 1]
                stop = entry - sig * KELT_STOP_ATR[sig] * atr14[i]
            i += 1
            continue
        # in a trade during bar i
        if (pos == 1 and l[i] <= stop) or (pos == -1 and h[i] >= stop):
            px = min(o[i], stop) if pos == 1 else max(o[i], stop)
            last_exit = dict(how="stop loss", px=px, entry=entry, side=pos, day=df.index[i])
            pos = 0
            i += 1
            continue
        if (pos == 1 and ks[i] > 100 - T) or (pos == -1 and ks[i] < T):
            if i == n - 1:
                return dict(state="exit", side=pos, entry=entry, entry_day=entry_day, close=c[i])
            last_exit = dict(how="exit signal", px=o[i + 1], entry=entry, side=pos, day=df.index[i + 1])
            pos = 0
            i += 2          # out at the next open; no new entry that bar
            continue
        if i == n - 1:
            return dict(state="open", side=pos, entry=entry, entry_day=entry_day, stop=stop,
                        close=c[i], ks=ks[i])
        i += 1
    if last_exit and last_exit["day"] == df.index[-1] and last_exit["how"] == "stop loss":
        return dict(state="stopped", **last_exit)
    return dict(state="flat", ks=ks[-1])


def keltner_message(now_utc: datetime, test: bool = False) -> str | None:
    return _keltner_message(now_utc, test, "Keltner (Kevin Davey S&P algo)", KELT_SYMBOL,
                            completed_daily, lambda d: us_open_npt(next_session(d)), False)


# ---------------------------------------------------------------- Keltner on the DAX (long only)
KELT_DAX_SYMBOL = ("DAX 40", "^GDAXI")


def xetra_holidays(years) -> set:
    import holidays
    return {pd.Timestamp(d) for d in holidays.financial_holidays("XETR", years=list(years))}


def next_xetra_session(after: pd.Timestamp) -> pd.Timestamp:
    d = after.normalize() + pd.Timedelta(days=1)
    hol = xetra_holidays({d.year, d.year + 1})
    while d.dayofweek >= 5 or d in hol:
        d += pd.Timedelta(days=1)
    return d


def dax_open_npt(day: pd.Timestamp) -> str:
    t = pd.Timestamp(f"{day:%Y-%m-%d} 09:00").tz_localize("Europe/Berlin").tz_convert(NPT)
    return t.strftime("%a %-I:%M%p").replace("AM", "am").replace("PM", "pm")


def completed_daily_dax(symbol: str, now_utc: datetime) -> pd.DataFrame:
    df = fetch(symbol, "2y", "1d")
    df.index = df.index.tz_localize(None) if df.index.tz is not None else df.index
    de_now = pd.Timestamp(now_utc).tz_convert("Europe/Berlin").tz_localize(None)
    if de_now.hour < 18:                         # Xetra closes 17:30 Frankfurt time
        df = df[df.index.normalize() < de_now.normalize()]
    return df.dropna(subset=["Open", "High", "Low", "Close"])


def keltner_dax_message(now_utc: datetime, test: bool = False) -> str | None:
    return _keltner_message(now_utc, test, "Keltner DAX (long only)", KELT_DAX_SYMBOL,
                            completed_daily_dax, lambda d: dax_open_npt(next_xetra_session(d)), True,
                            note="Levels are from the DAX index (Yahoo). Use the % on your GER40 price. "
                                 "Trade GER40, not GER40.daily.")


def _keltner_message(now_utc, test, title, symbol, get_daily, open_str, long_only,
                     note="Levels are from the cash index (Yahoo). Use the % on your own MT5 price.") -> str | None:
    name, sym = symbol
    lab = label(name)
    try:
        df = get_daily(sym, now_utc)
        s = keltner_state(df, long_only=long_only)
    except Exception as e:
        return header(title, [name], test) + \
            f"\n{lab}: couldn't get data ({e}). Check by hand."
    day = open_str(df.index[-1].normalize())
    word = {1: "OPEN BUY", -1: "OPEN SELL (short)"}
    if s["state"] == "new":
        pct = s["stop_dist"] / s["close"] * 100
        body = (f"{lab}: {word[s['side']]} at the open, {day} Nepal time.\n"
                f"  Keltner stochastic {s['ks']:.0f} ({'below' if s['side'] == 1 else 'above'} "
                f"{KELT_T if s['side'] == 1 else 100 - KELT_T}).\n"
                f"  Stop loss: {s['stop_dist']:,.0f} points {'below' if s['side'] == 1 else 'above'} your fill "
                f"({pct:.2f}%, {KELT_STOP_ATR[s['side']]:.0f}x ATR). If you fill near {s['close']:,.0f}, "
                f"put the stop at ~{s['close'] - s['side'] * s['stop_dist']:,.0f}.\n"
                f"  No fixed take profit: I'll tell you when to close.")
    elif s["state"] == "open":
        dist = abs(s["close"] - s["stop"]) / s["close"] * 100
        body = (f"{lab}: HOLD your {'BUY' if s['side'] == 1 else 'SELL'} "
                f"(opened {s['entry_day']:%a %d %b} ~{s['entry']:,.1f}). "
                f"Stop stays where you set it (now {dist:.2f}% away on the index). {NOTRADE}")
    elif s["state"] == "exit":
        body = f"{lab}: CLOSE your {'BUY' if s['side'] == 1 else 'SELL'} at the open, {day} Nepal time. {NOTRADE}"
    elif s["state"] == "stopped":
        pct = s["side"] * (s["px"] / s["entry"] - 1) * 100
        body = f"{lab}: {'BUY' if s['side'] == 1 else 'SELL'} hit its stop loss yesterday ({pct:+.2f}%). If yours is still open, CLOSE it now. {NOTRADE}"
    else:
        if not test:
            return None
        body = f"{lab}: no trade (Keltner stochastic {s['ks']:.0f})."
    return header(title, [name], test) + "\n" + body + "\n\n" + note


# ---------------------------------------------------------------- Turn of the Month (Quantified Strategies)
TOM_SYMBOL = ("S&P 500", "^GSPC")
TOM_ENTER = 5                # buy at the open after the 5th-last trading day of the month
TOM_EXIT = 3                 # sell at the open after the 3rd trading day of the new month
TOM_STOP_PCT = 5.0


def tom_marks(index: pd.DatetimeIndex):
    """For each bar: position from the end of its month (1 = last day) and from the start (1 = first)."""
    cal = trading_days(index[0] - pd.Timedelta(days=5), index[-1] + pd.Timedelta(days=40))
    cal = pd.Series(1, index=cal)
    ym = cal.index.to_period("M")
    from_start = cal.groupby(ym).cumsum()
    from_end = cal[::-1].groupby(ym[::-1]).cumsum()[::-1]
    days = index.normalize()
    return from_end.reindex(days).values, from_start.reindex(days).values


def tom_state(df: pd.DataFrame) -> dict:
    fe, fs = tom_marks(df.index)
    O, L, C = (df[k].values for k in ("Open", "Low", "Close"))
    n, i, last = len(df), 0, None
    while i < n:
        if fe[i] != TOM_ENTER:
            i += 1
            continue
        if i == n - 1:
            return dict(state="new", close=C[i])
        e = O[i + 1]
        stop = e * (1 - TOM_STOP_PCT / 100)
        month = df.index[i].to_period("M")
        j = i + 1
        while True:
            if L[j] <= stop:
                last = dict(how="stop loss", px=min(O[j], stop), entry=e, day=df.index[j])
                break
            if df.index[j].to_period("M") != month and fs[j] >= TOM_EXIT:
                if j == n - 1:
                    return dict(state="exit", entry=e, entry_day=df.index[i + 1], close=C[j])
                break
            if j == n - 1:
                return dict(state="open", entry=e, entry_day=df.index[i + 1], stop=stop, close=C[j])
            j += 1
        i = j + 1
    if last and last["day"] == df.index[-1]:
        return dict(state="stopped", **last)
    return dict(state="flat", to_end=fe[-1])


def tom_message(now_utc: datetime, test: bool = False) -> str | None:
    name, sym = TOM_SYMBOL
    lab = label(name)
    title = "Turn of the Month"
    try:
        df = completed_daily(sym, now_utc)
        s = tom_state(df)
    except Exception as e:
        return header(title, [name], test) + f"\n{lab}: couldn't get data ({e}). Check by hand."
    day = us_open_npt(next_session(df.index[-1]))
    if s["state"] == "new":
        body = (f"{lab}: OPEN BUY at the open, {day} Nepal time.\n"
                f"  Month-end window starts (hold about 7 trading days).\n"
                f"  Stop loss (emergency only): {TOM_STOP_PCT:.0f}% below your fill{stop_hint(s['close'], TOM_STOP_PCT)}.\n"
                f"  No take profit: I'll tell you when to close (after the 3rd trading day of next month).")
    elif s["state"] == "open":
        body = (f"{lab}: HOLD your BUY (opened {s['entry_day']:%a %d %b} ~{s['entry']:,.1f}, "
                f"now {(s['close'] / s['entry'] - 1) * 100:+.2f}%). {NOTRADE}")
    elif s["state"] == "exit":
        body = (f"{lab}: CLOSE your BUY at the open, {day} Nepal time "
                f"({(s['close'] / s['entry'] - 1) * 100:+.2f}% so far). {NOTRADE}")
    elif s["state"] == "stopped":
        body = (f"{lab}: BUY hit its {TOM_STOP_PCT:.0f}% stop yesterday "
                f"({(s['px'] / s['entry'] - 1) * 100:+.2f}%). If yours is still open, CLOSE it now. {NOTRADE}")
    else:
        if not test:
            return None
        body = f"{lab}: no trade ({int(s['to_end'])} trading days left in the month)."
    return header(title, [name], test) + "\n" + body + \
        "\n\nUse the % on your own MT5 price."


# ---------------------------------------------------------------- Bitcoin trend (long only)
BTC_SYMBOL = ("Bitcoin", "BTC-USD")
BTC_SMA = 50                 # hold while the daily close is above the 50-day average, cash when below
BTC_MAX_ACCOUNT_PCT = 15     # position value at most this % of the account, no leverage


def btc_state(c: pd.Series) -> dict:
    sma = c.rolling(BTC_SMA).mean()
    above = c > sma
    now, before = bool(above.iloc[-1]), bool(above.iloc[-2])
    since = above[above != now].index
    start = above.index[0] if len(since) == 0 else above.index[above.index > since[-1]][0]
    return dict(state={(True, False): "buy", (False, True): "sell"}.get((now, before), "long" if now else "flat"),
                close=c.iloc[-1], sma=sma.iloc[-1], since=start)


CRYPTO_SYMBOLS = [("Bitcoin", "BTC-USD"), ("Ethereum", "ETH-USD")]   # the crypto slot is split 50/50


def btc_message(now_utc: datetime, test: bool = False) -> str | None:
    """Trend rule on Bitcoin and Ethereum, half size each (crypto slot split 50/50)."""
    title = f"Crypto trend: Bitcoin + Ethereum (above {BTC_SMA}-day average)"
    names = [n for n, _ in CRYPTO_SYMBOLS]
    half = BTC_MAX_ACCOUNT_PCT / 2
    size = (f"\n  Size: HALF of your crypto slot, position value at most {half:g}% of your account, no leverage "
            f"(crypto can fall 60%+).")
    lines, anything = [], False
    today = pd.Timestamp(now_utc).tz_convert("UTC").tz_localize(None).normalize()
    for name, sym in CRYPTO_SYMBOLS:
        lab = label(name)
        try:
            df = fetch(sym, "1y", "1d")
            c = df["Close"].dropna()
            c.index = c.index.tz_localize(None) if c.index.tz is not None else c.index
            c = c[c.index.normalize() < today]
            st = btc_state(c)
        except Exception as e:
            lines.append(f"{lab}: couldn't get data ({e}). Check by hand.")
            anything = True
            continue
        gap = (st["close"] / st["sma"] - 1) * 100
        if st["state"] == "buy":
            anything = True
            lines.append(f"{lab}: OPEN BUY now (as soon as you see this).\n"
                         f"  This morning's daily close {st['close']:,.0f} went above the {BTC_SMA}-day average {st['sma']:,.0f}.\n"
                         f"  No stop loss and no take profit: hold until I send CLOSE." + size)
        elif st["state"] == "sell":
            anything = True
            lines.append(f"{lab}: CLOSE your BUY now. This morning's daily close {st['close']:,.0f} fell below "
                         f"the {BTC_SMA}-day average {st['sma']:,.0f}. Stay in cash until the next OPEN BUY. {NOTRADE}")
        elif st["since"] == c.index[-2]:      # repeat yesterday's signal once, in case a run was missed
            anything = True
            lines.append(f"{lab}: reminder, yesterday's signal was "
                         f"{'OPEN BUY (hold until I send CLOSE)' if st['state'] == 'long' else 'CLOSE your BUY (stay in cash)'}. "
                         f"If you already did it, ignore this." + (size if st["state"] == "long" else ""))
        else:
            lines.append(f"{lab}: {'HOLD your BUY' if st['state'] == 'long' else 'no trade, stay in cash'} "
                         f"(since {st['since']:%d %b}; close {st['close']:,.0f} is {gap:+.1f}% vs the {BTC_SMA}-day average).")
    if not anything and not test:
        return None
    return header(title, names, test) + "\n" + "\n".join(lines) + \
        "\n\nBased on the daily close at 5:45am Nepal time (Yahoo BTC-USD / ETH-USD). " \
        "Each coin is half of the crypto slot. If the CFD is closed on MT5 at the weekend, act when it opens."


# ---------------------------------------------------------------- Sharp drop, 1-day hold (Quantified Strategies overnight #1)
DROP_SYMBOLS = {"S&P 500": "^GSPC", "Nasdaq 100": "^NDX"}
DROP_ATR_LEN = 25            # average daily range (high - low) over 25 days
DROP_K = 2.5                 # close more than 2.5 x that range below the 10-day high
DROP_IBS = 0.3               # and the close in the bottom 30% of the day's range


def drop_signals(df: pd.DataFrame) -> pd.Series:
    h, l, c = df["High"], df["Low"], df["Close"]
    rng = h - l
    band = h.rolling(10).max() - DROP_K * rng.rolling(DROP_ATR_LEN).mean()
    ibs = ((c - l) / rng.replace(0, float("nan"))).fillna(0.5)
    return (c < band) & (ibs < DROP_IBS)


def drop_message(now_utc: datetime, test: bool = False) -> str | None:
    lines, anything = [], False
    for name, sym in DROP_SYMBOLS.items():
        lab = label(name)
        try:
            df = completed_daily(sym, now_utc)
            sig = drop_signals(df)
        except Exception as e:
            lines.append(f"{lab}: couldn't get data ({e}). Check by hand.")
            anything = True
            continue
        last_day = df.index[-1]
        d1 = next_session(last_day)
        d2 = next_session(d1)
        new, prev = bool(sig.iloc[-1]), bool(sig.iloc[-2])
        if new and prev:
            anything = True
            lines.append(f"{lab}: HOLD your BUY. Another signal, so DON'T close it at the {us_open_npt(d1)} Nepal open. "
                         f"CLOSE it at the open {us_open_npt(d2)} Nepal time instead. {NOTRADE}")
        elif new:
            anything = True
            lines.append(f"{lab}: OPEN BUY at the open, {us_open_npt(d1)} Nepal time.\n"
                         f"  Close: at the next open, {us_open_npt(d2)} Nepal time (1-day trade).\n"
                         f"  Stop loss: none (time exit). No take profit. Keep the size moderate: a bad overnight gap can cost 5-10%.")
        elif prev:
            anything = True
            lines.append(f"{lab}: CLOSE your BUY (1-day trade) at the open, {us_open_npt(d1)} Nepal time. "
                         f"This is NOT a new sell. {NOTRADE}")
        else:
            lines.append(f"{lab}: no trade.")
    if not anything and not test:
        return None
    return header("Sharp drop (1-day trade)", DROP_SYMBOLS, test) + "\n" + "\n".join(lines) + \
        "\n\nSignal uses the US cash session (Yahoo). Trade at the US open on your MT5 symbol."


# ---------------------------------------------------------------- main
# ---------------------------------------------------------------- reminders (sent only when a job is asked for by name)
import re as _re
_ACTION = _re.compile(r": (OPEN BUY|OPEN SELL|CLOSE)\b.*\bat the (DAX )?open")
_HOLD = _re.compile(r": HOLD your (BUY|SELL)\b")


def _open_actions(msgs, pattern=_ACTION) -> list:
    """Pull the 'BUY/SELL/CLOSE ... at the open' blocks (with their indented detail lines) out of morning messages."""
    out = []
    for title, text in msgs:
        if not text:
            continue
        lines = text.split("\n")
        i = 0
        while i < len(lines):
            ln = lines[i]
            if pattern.search(ln) and not ln.startswith(" "):
                block = [ln]
                j = i + 1
                while j < len(lines) and lines[j].startswith("  "):
                    block.append(lines[j]); j += 1
                out.append(f"[{title}] " + "\n".join(block))
                i = j
            else:
                i += 1
    return out


def usdjpy_close_message(now_utc: datetime, test: bool = False) -> str | None:
    bnow = broker_now(now_utc)
    if bnow.dayofweek >= 5 and not test:
        return None
    close_t = broker_to_npt(bnow.normalize() + pd.Timedelta(hours=18))
    return (header("USDJPY: time to close", ["USDJPY"], test) + "\n"
            f"Close any open USDJPY trade from this morning's breakout and DELETE any unfilled buy stop / sell stop "
            f"now, by {close_t} Nepal time (18:00 broker).\n"
            "Then log the result in your journal (exit price and P/L from MT5).")


def us_open_message(now_utc: datetime, test: bool = False) -> str | None:
    today = pd.Timestamp(now_utc).tz_convert(NY).tz_localize(None).normalize()
    if not test and (today.dayofweek >= 5 or today in nyse_holidays({today.year})):
        return None
    msgs = []
    for title, fn in (("RSI(2)", rsi2_message), ("Double-5", d5_message), ("Keltner", keltner_message),
                      ("Turn of the Month", tom_message), ("Sharp drop", drop_message)):
        try:
            msgs.append((title, fn(now_utc, False)))
        except Exception as e:
            msgs.append((title, f"X: couldn't check ({e}). Look at this morning's message."))
    acts = _open_actions(msgs)
    holds = _open_actions(msgs, _HOLD)
    if not acts and not holds and not test:
        return None
    body = "\n\n".join(acts) if acts else "No new orders at tonight's open."
    if holds:
        body += "\n\nKEEP OPEN tonight, don't close (only if you have these trades):\n\n" + "\n\n".join(holds)
    assets = [a for a, code in (("S&P 500", "SPX500"), ("Nasdaq 100", "NAS100")) if code in body] or ["S&P 500", "Nasdaq 100"]
    return (header(f"US open in ~30 min ({us_open_npt(today)} Nepal): tonight's orders",
                   assets, test) + "\n" + body +
            "\n\nSame orders as this morning's messages. If you already placed them, ignore this.")


def dax_open_message(now_utc: datetime, test: bool = False) -> str | None:
    today = pd.Timestamp(now_utc).tz_convert("Europe/Berlin").tz_localize(None).normalize()
    if not test and (today.dayofweek >= 5 or today in xetra_holidays({today.year})):
        return None
    msgs = []
    try:
        msgs.append(("Keltner DAX", keltner_dax_message(now_utc, False)))
    except Exception as e:
        msgs.append(("Keltner DAX", f"X: couldn't check ({e}). Look at this morning's message."))
    if today.dayofweek == 0:                               # Monday: Turnaround Tuesday on the DAX buys at today's open
        try:
            line, sig = tt_dax_line(now_utc, False)
            if sig:
                msgs.append(("Turnaround Tuesday", line))
        except Exception as e:
            msgs.append(("Turnaround Tuesday", f"X: couldn't check ({e})."))
    acts = _open_actions(msgs)
    holds = _open_actions(msgs, _HOLD)
    if not acts and not holds and not test:
        return None
    body = "\n\n".join(acts) if acts else "No new orders at today's DAX open."
    if holds:
        body += "\n\nKEEP OPEN today, don't close (only if you have these trades):\n\n" + "\n\n".join(holds)
    return (header(f"DAX open in ~30 min ({dax_open_npt(today)} Nepal): today's orders", ["DAX 40"], test) + "\n" + body +
            "\n\nSame orders as the earlier messages. If you already placed them, ignore this.")


def main() -> None:
    now = datetime.now(timezone.utc)
    # Manual "Run workflow" = test messages. An external scheduler can send mode=auto to act like a scheduled run.
    manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
    test = (manual and os.environ.get("SIGNAL_MODE", "test") != "auto") or "--test" in sys.argv
    bnow = broker_now(now)
    jobs = []
    forced = os.environ.get("SIGNAL_JOB", "").strip()
    if forced:                                              # a backup task asked for one job by name
        jobs = [j.strip() for j in forced.split(",") if j.strip()]
    elif test:
        jobs = ["usdjpy", "tt", "rsi2", "d5", "keltner", "keltner_dax", "tom", "btc", "drop"]
    else:
        if now.weekday() in (1, 2, 3, 4, 5) and now.hour == 1:
            jobs.append("rsi2")
            jobs.append("d5")
            # "wr" (Williams %R on US30) is on hold: too big for the real account at 0.01 lot. Re-add here to switch it on.
            jobs.append("keltner")
            jobs.append("keltner_dax")
            jobs.append("tom")
            jobs.append("drop")
        if bnow.dayofweek <= 4 and bnow.hour == 6:
            jobs.append("usdjpy")
        if now.hour == 0:                                  # every day ~6:07am Nepal (Bitcoin trades 7 days)
            jobs.append("btc")
        if now.weekday() == 5 and now.hour == 2:          # only the 02:xx run (01:30 run is RSI(2))
            jobs.append("tt")
        if now.weekday() == 1 and now.hour == 15:          # only the 15:xx run, so other Tuesday runs don't repeat it
            jobs.append("tt_reminder")
    if not jobs:
        print(f"Nothing to do at {now:%Y-%m-%d %H:%M} UTC (broker {bnow:%a %H:%M}).")
        return
    for job in jobs:
        try:
            if job == "usdjpy":
                send(usdjpy_message(now, test))
            elif job in ("usdjpy_close", "us_open", "dax_open"):
                msg = {"usdjpy_close": usdjpy_close_message, "us_open": us_open_message,
                       "dax_open": dax_open_message}[job](now, test)
                if msg:
                    send(msg)
            elif job in ("rsi2", "d5", "wr", "keltner", "keltner_dax", "tom", "btc", "drop"):
                msg = {"rsi2": rsi2_message, "d5": d5_message, "wr": wr_message, "keltner": keltner_message, "keltner_dax": keltner_dax_message,
                       "tom": tom_message, "btc": btc_message, "drop": drop_message}[job](now, test)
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
