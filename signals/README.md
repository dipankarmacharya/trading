# Trading signal bot (Telegram)

Runs free on GitHub Actions. Your computer can be off.

| When (Nepal time) | Message |
|---|---|
| Weekdays ~9:50am (winter) / ~8:50am (summer) | USDJPY buy-stop and sell-stop levels for the day |
| Saturday ~7:45am | Turnaround Tuesday check for the Dow and Nasdaq |
| Tuesday ~8:45pm | Reminder to sell, only if there was a signal |
| Tue–Sat ~7:15am | RSI(2) pullback on the Nasdaq 100 and S&P 500: buy signal, daily hold/take-profit update, or exit notice. No message on quiet days. |

| Tue–Sat ~7:15am | Keltner (Kevin Davey S&P algo) on US500: buy/short signal, hold, close or stop notice. No message on quiet days. |
| Tue–Sat ~7:15am | IBS on US500 and NAS100: buy, hold, close or stop notice. No message on quiet days. |
| Tue–Sat ~7:15am | Turn of the Month on US500: buy, hold, close or stop notice. No message on quiet days. |

### Keltner rules (US500 only)
- Keltner channel = 5-day average ± 0.5 × ATR(5). "Keltner stochastic" = where the close sits in it, 0 (bottom) to 100 (top).
- **Buy** at the next open when the close is above the close 100 days ago and the stochastic is below 30.
- **Short** at the next open when the close is below the close 50 days ago and the stochastic is above 70.
- **Stop loss**: longs 4 × ATR(14), shorts 1 × ATR(14). The message gives it as a % of price.
- **Exit** at the next open when the stochastic goes above 70 (long) or below 30 (short). The bot tells you.
- Backtest (SPY daily, 2008–2021): about 25 trades a year, ~63% winners, profit factor 1.4; all 48 parameter combinations tested were profitable. Doesn't work on gold, EURUSD or BTC.

### IBS rules (US500 and NAS100)
- IBS = (close − low) / (high − low) of the US cash session (9:30am–4pm New York). 0 = closed at the low, 1 = at the high.
- Buy at the next US open (~8:15pm Nepal in winter) when IBS < 0.2.
- Close at the next open after a day with IBS > 0.8. Typical hold 2–4 days.
- Emergency stop 5% below your fill.
- Your MT5 daily candle covers ~23 hours, so its IBS is different. Follow the bot, not the chart.
- Backtest SPY 2008–2021, open to open with costs: about 27 trades a year, 66% winners, +9.2% a year, 13 of 14 years positive, worst drawdown −21%.

### Turn of the Month rules (US500 only)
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
