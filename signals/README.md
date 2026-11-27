# Trading signal bot (Telegram)

Runs free on GitHub Actions. Your computer can be off.

| When (Nepal time) | Message |
|---|---|
| Weekdays ~9:50am (winter) / ~8:50am (summer) | USDJPY buy-stop and sell-stop levels for the day |
| Saturday ~7:45am | Turnaround Tuesday check for the Dow and Nasdaq |
| Tuesday ~8:45pm | Reminder to sell, only if there was a signal |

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
