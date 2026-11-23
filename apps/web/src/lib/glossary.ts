/**
 * Plain-English explanations for trading words shown across TraderOS.
 * Keep each one to a sentence or two a complete beginner can follow.
 */
export const GLOSSARY = {
  entry: "The price where you'd buy.",
  stopLoss:
    "The price where you'd sell to cut your loss if the trade goes against you. Decide it before you buy.",
  target: "The price where you'd sell to take your profit.",
  positionSize: "How many shares to buy, so a loss at your stop-loss stays within your limit.",
  plannedRisk: "How much money you'd lose if the price falls to your stop-loss.",
  setup:
    "A chart pattern traders watch for. A match means 'worth a closer look' — never 'buy now'.",
  scanner:
    "Checks thousands of stocks for chart patterns and lists the ones that match.",
  universe: "The full list of stocks the scanner checks.",
  dailyScan:
    "Looks at each stock's daily closing prices. Best run before the market opens (9:30am New York time).",
  orb: "Opening Range Breakout: the price breaks above its high from the first minutes of the trading day.",
  breakout20d: "The stock closed higher than any close in the last 20 trading days.",
  bullFlag: "A sharp rise followed by a calm pause — sometimes the rise continues afterwards.",
  reclaimMa20:
    "The price climbed back above its 20-day average (the average closing price of the last 20 days).",
  oversold:
    "The price fell fast. RSI (a 0–100 momentum score) is below 30, which can come before a bounce — or keep falling.",
  oversoldBounce: "An oversold stock that has started to tick back up.",
  rsi: "Relative Strength Index: a 0–100 score of recent momentum. Under 30 = fell hard, over 70 = rose hard.",
  minPrice: "Skip stocks cheaper than this. Very cheap stocks jump around a lot.",
  minVolume:
    "Skip stocks that trade fewer shares than this per day. Busy stocks are easier to buy and sell.",
  scanLimit: "Only check this many stocks — faster, but you may miss some.",
  tickers: "A ticker is a stock's short code, e.g. AAPL = Apple, TSLA = Tesla.",
  paperTrade: "A pretend trade with pretend money, for practice. Nothing real is bought or sold.",
  classroom:
    "Saved example market data the tools replay, so you can practice any time — even when the market is closed. Not today's prices.",
  live: "Today's market data from Yahoo Finance. Free data can be delayed by a few minutes.",
  ticket: "A trade written down and waiting for your yes or no before it's practiced.",
  fill: "When a (pretend) order is completed at a price.",
  timeMachine:
    "Replays a trade thousands of times using the stock's own recent price moves, to show the range of possible outcomes. Not a prediction.",
  riskCheck:
    "Checks the trade against your limits (like max loss per trade). PASS means it fits your rules — not that it's a good trade.",
  dataAsOf: "When the data was captured. Older data may not match today's market.",
  catalyst: "News that can move a stock, like earnings or a big announcement.",
  filing8k: "An 8-K is an official notice a company files with the SEC when something important happens.",
  congressTrade:
    "US politicians must publicly report their stock trades. Reports arrive weeks later, so they're not trading signals.",
  fingerprint: "A short ID for one exact trade plan, so the same plan can be recognised later.",
} as const;

export type GlossaryKey = keyof typeof GLOSSARY;
