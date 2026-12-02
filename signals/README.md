# Trading signal bot (Telegram)

Runs free on GitHub Actions. Your computer can be off.

| When (Nepal time) | Message |
|---|---|
| Weekdays ~9:50am (winter) / ~8:50am (summer) | USDJPY buy-stop and sell-stop levels for the day |
| Saturday ~7:45am | Turnaround Tuesday check for the Dow and Nasdaq |
| Tuesday ~8:45pm | Reminder to sell, only if there was a signal |
| Tue–Sat ~7:15am | RSI(2) pullback on the Nasdaq 100 and S&P 500: buy signal, daily hold/take-profit update, or exit notice. No message on quiet days. |

| Tue–Sat ~7:15am | Keltner (Kevin Davey S&P algo) on SPX500: buy/short signal, hold, close or stop notice. No message on quiet days. |
| Tue–Sat ~7:15am | Keltner DAX (long only) on GER40: buy, hold, close or stop notice. Trade at the DAX open (~1:45pm Nepal in winter, ~12:45pm in summer). No message on quiet days. |
| Tue–Sat ~7:15am | Turn of the Month on SPX500: buy, hold, close or stop notice. No message on quiet days. |
| Tue–Sat ~7:15am | Sharp drop (1-day trade) on SPX500 and NAS100: BUY at tonight's open and SELL at the next open, or a SELL reminder. No message on quiet days. |
| Every day ~6:07am | Bitcoin trend on BTCUSD: BUY or CLOSE when the trend flips (about 9 times a year), plus a one-time reminder the next day. |

### Keltner rules (SPX500 only)
- Keltner channel = 5-day average ± 0.5 × ATR(5). "Keltner stochastic" = where the close sits in it, 0 (bottom) to 100 (top).
- **Buy** at the next open when the close is above the close 100 days ago and the stochastic is below 30.
- **Short** at the next open when the close is below the close 50 days ago and the stochastic is above 70.
- **Stop loss**: longs 4 × ATR(14), shorts 1 × ATR(14). The message gives it as a % of price.
- **Exit** at the next open when the stochastic goes above 70 (long) or below 30 (short). The bot tells you.
- Backtest (SPY daily, 2008–2021): about 25 trades a year, ~63% winners, profit factor 1.4; all 48 parameter combinations tested were profitable. Doesn't work on gold, EURUSD or BTC.

### Double-5 (Larry Connors) on NAS100, half size
- Buy at the next US open when the Nasdaq 100's close is the **lowest close of the last 5 days** and above its **200-day simple average**.
- Close at the next open after a close at a **5-day high**, or after 10 days. 5% emergency stop.
- NAS100 is **split**: Double-5 and RSI(2) each trade at **half size** (RSI(2) on SPX500 stays full size).
- Why: replaying the bot's exact RSI(2) showed NAS100 RSI(2) was weak 2008–21 (PF 1.12, 0.95 without its 5 best trades) though strong since 2022 (2.32). Double-5 on NAS100: PF 1.43 / 1.41 before/after 2022, 1.28 / 1.07 without the 5 best, ~16 trades/yr; monthly correlation with RSI(2) only 0.18, so the two halves diversify each other. On SPX500 the exact RSI(2) is excellent (PF 1.74 / 2.73, max DD −5.5%) and is kept.

### Turnaround Tuesday on the DAX (GER40)
- Same rule as the US version: if the DAX's Friday close is below its 25-day average, **buy at Monday's DAX open** (09:00 Frankfurt, ~1:45pm Nepal in winter / ~12:45pm summer) and **sell at Tuesday's DAX close** (17:30 Frankfurt, ~10:15pm / ~9:15pm Nepal). 5% emergency stop. Skipped if Monday is a German holiday.
- Sent in the same Saturday message as the US check; the Tuesday-evening reminder covers it too.
- **If the US and the DAX both fire the same week, use half size on each** (they share ~60% of signal weeks, monthly correlation 0.63).
- Backtest (DAX 2008–Nov 2026, 4bp costs): ~19 trades/yr, PF 1.43 (2008–21) and 1.74 (2022–now), 1.13 / 1.19 without the 5 best trades, max DD −17.5% / −11.7%, 11/14 and 5/5 profitable years; 11 of 12 nearby settings profitable in both periods. Sharp drop and Turn of the Month did not hold up on the DAX.

### Keltner DAX rules (GER40, long only)
- Same channel, entry, 4 × ATR(14) stop and exit as the SPX500 Keltner, but **buys only** (no shorts).
- Signal from the DAX close (17:30 Frankfurt). Buy or close at the next DAX open, 09:00 Frankfurt = ~1:45pm Nepal in winter, ~12:45pm in summer. Skips Xetra holidays.
- Use the **GER40** symbol on MT5 (not GER40.daily).
- Backtest (DAX daily, 2008–Nov 2026, open-to-open, 4bp costs): ~18 trades a year, held ~6 days. PF 1.37 (2008–21) and 1.78 (2022–now), still 1.25 / 1.45 without the 5 best trades; max drawdown −18% / −7%; profitable 9/14 and 5/5 years. 27 of 36 nearby settings profitable in both periods without their best trades (weak only with a 50-day trend lookback). Monthly correlation with the SPX500 Keltner 0.29. The long+short version and RSI(2) did not hold up on the DAX.

### Crypto trend: Bitcoin + Ethereum (half each)
- Same rule on both coins: hold while the daily close is above the 50-day average, cash when below. No stop, no target.
- The crypto slot is split 50/50: each coin's position value is at most 7.5% of the account (15% in total, as before), no leverage.
- Why: Ethereum on the same rule since 2022 had Sharpe 0.68 vs 0.10 for holding it (max DD −43% vs −74%). BTC+ETH 50/50 vs BTC alone: Sharpe 1.44 → 1.46 (2018–21) and 0.74 → 0.78 (2022–now); max drawdown −54% → −49% and −50% → −41%. Correlation of the two trend streams 0.67, so the gain is modest.

### Sharp drop rules (SPX500 and NAS100, 1-day trade)
- Signal when the US close is more than 2.5 x the 25-day average daily range (high − low) below the 10-day high, and the close is in the bottom 30% of the day's range.
- Buy at the next US open (~8:15pm Nepal in winter), sell at the following open. If a new signal comes while holding, hold one more day.
- No stop. Worst single trade since 2008 was about −9% (S&P) / −11% (Nasdaq) in crash gaps, so size moderately.
- Backtest 2008–Nov 2026, open to open with costs: ~25 trades a year per index, PF ~1.5 both before and after 2022, all 27 nearby settings profitable; last 12 months about +9–10% per index. About 70% of signals come on days RSI(2) doesn't trigger.

### Bitcoin trend rules (BTCUSD, long only)
- Hold while the daily close (00:00 UTC = 5:45am Nepal) is above the 50-day average. Go to cash when it closes below. Never short.
- No stop loss or take profit: the average is the exit.
- Size: position value at most 15% of the account, no leverage. Bitcoin trend still had a −60% drawdown.
- Backtest 2017–2025: Sharpe 1.30 vs 1.17 for holding, worst fall −62% vs −83%, ~8 trades a year, ~30% winners (a few big trends pay for many small losses).

### Turn of the Month rules (SPX500 only)
- Buy at the open after the 5th-last trading day of the month.
- Sell at the open after the 3rd trading day of the next month (about 7 trading days held).
- Emergency stop 5% below your fill. Uses the NYSE holiday calendar.
- Backtest SPY 2008–2021: 12 trades a year, +7.3% a year, 13 of 14 years positive, worst drawdown −9%.

### RSI(2) pullback rules
- **Buy** at the next US open (~8:15pm Nepal in winter, ~7:15pm in summer) when RSI(2) closes below 10 and the index is above its 200-day EMA.
- **Stop loss** 5% below your fill.
- **Take profit** = the price where RSI(2) would cross back above 50. It moves every day, so update it from each morning's message. If it's already below the price, the message says close at the open.
- **Time exit**: close at the US close on day 10 if neither has hit.
- Backtest (SPY daily, 2008–2021, these exact rules): about 8–9 trades a year, 78% winners, profit factor 1.75, holding about 2 days, profitable in 11 of 13 years.

GitHub can start scheduled runs 5–30 minutes late. If market data fails, you get a "check by hand" message.

## One-time setup

### 1. Create the Telegram bot
1. In Telegram, search for **@BotFather** and open it.
2. Send `/newbot`, choose any name, then a username ending in `bot`.
3. BotFather replies with a **token** like `123456789:AAH...`. Copy it.
4. Open your new bot and press **Start**, then send it any message (e.g. "hi").
5. In a browser, open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates`
   (paste your token in place of `<YOUR_TOKEN>`). Find `"chat":{"id":123456789` and copy that number. That's your **chat ID**.

### 2. Add the secrets to GitHub
In this repo: **Settings → Secrets and variables → Actions**
- **Secrets** tab → **New repository secret**
  - `TELEGRAM_TOKEN` = the token from BotFather
  - `TELEGRAM_CHAT_ID` = your chat ID
- Optional, **Variables** tab → **New repository variable** (for lot sizes in the USDJPY message)
  - `ACCOUNT_SIZE` = your account size in USD, e.g. `10000`
  - `RISK_PCT` = risk per trade in %, e.g. `0.5`

### 3. Test it
**Actions** tab → **Trading signals** → **Run workflow**. Within a minute you should get two `[TEST]` messages in Telegram.

## Notes
- Prices come from Yahoo Finance and can differ slightly from your broker. Check the levels on your broker's chart.
- Broker time = New York time + 7 hours (GMT+2 winter / GMT+3 summer), the standard for MT4/MT5 brokers.
- Not financial advice. Paper trade first.


### Williams %R dip-buy rules (US30, long only) — ON HOLD (not sent)
- Switched off Dec 2026: 0.01 lot of US30 on Elev8 is $0.10/point, too big for the small real account. The code stays in signals.py (wr_message); add "wr" back to the Tue–Sat job list to switch it on.
- From Larry Williams, *A Winning Futures Trading Strategy* (1989), using a 5-day range instead of his 10 days.
- Signal: the Dow's close is in the **bottom 10% of the last 5 days' high–low range** and **above its 200-day simple average**.
- Buy at the next US open (~8:15pm Nepal in winter). Close at the next open after a close **above the middle of the 5-day range**, or after 10 days. 5% emergency stop.
- Backtest (Dow daily, 2008–Nov 2026, open-to-open, 3 bp costs): ~9.5 trades a year, 80% winners, PF 1.88 (1.99 before 2022, 1.65 after), 1.71 without its 5 best trades, max drawdown −8%.
  Every nearby setting passed in both periods (trigger 5–25%, trend filter 100–250 days, range 5–20 days, three exits); random bull-market entries with the same exits averaged +0.05% a trade vs +0.39%; still PF 1.66+ at 3× costs. Monthly correlation with Turnaround Tuesday on US30: 0.09.
- Gold version also passed but is on hold (0.01 lot is too big for a small real account).


### Which account (line in every message)
Every message now says **Account: REAL account OK, 0.01-0.02 lot** (USDJPY only) or **Account: DEMO account only**.
On Elev8 at 0.01 lot, US30 moves $0.10 per point, so a normal index loss is $50-100: too big for the small real account.
To move a market to the real account later, add its MT5 name to `REAL_OK` in signals.py.
