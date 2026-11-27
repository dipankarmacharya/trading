# Backtests

Strategies tested so far (November 2026). Not financial advice.

## Live on the signal bot (`signals/`), paper trading on MT5 demo

### USDJPY morning range breakout: `usdjpy_breakout/backtest.py`
Range 03:00–06:00 broker time, buy stop at the high / sell stop at the low (OCO), stop = other side, no take profit, close 18:00 broker time, 1% risk.
Data: HistData.com USDJPY 1-minute bars, Jan 2018 – Nov 13, 2026, 1.2 pips cost per trade.

| | Result |
|---|---|
| Trades | 2,276 |
| Win rate | 43% |
| Profit factor | 1.23 |
| Total | +246R (~27%/year at 1% risk) |
| Max drawdown | −28.5% at 1% risk, worst losing streak 11 |
| Losing years | 1 of 9 (2019) |

Robust to: range window ±1h (PF 1.18–1.23), costs up to 2 pips (PF 1.15).
Take profit makes it worse (1R: PF 1.05, 2R: 1.09, 3R: 1.15). Keep no TP.

### Turnaround Tuesday (Dow 30 / Nasdaq 100): TradingView Pine script
Friday close below 25-day SMA → buy Monday open, sell Tuesday close. Long only.
TradingView, OANDA daily data, 2015–Nov 2026, 1 contract:

| Test | Trades | Win % | Profit factor | Max DD |
|---|---|---|---|---|
| US30, SMA 25 | 231 | 60.2% | 1.69 | 5.3% |
| US30, SMA 30 | 219 | 58.9% | 1.59 | 5.5% |
| NAS100, SMA 30 | 202 | 58.9% | 1.70 | 2.3% |
| NAS100, SMA 25, 5% stop | 210 | 59.1% | 1.54 | 2.4% |

Weak spot: March 2020 crash (no stop helps much on gap days). Keep size small.

## Rejected
- **Nasdaq 15-min opening range breakout**: ~break-even (TradingView 5m, Nov 2026, PF 0.99; independent replications also ~0 after costs).
- **Daily long bias (Nasdaq)**: basically buy-and-hold, no separate edge.
- **Crypto trend (Zarattini/Pagani/Barbon 2025)**: −4.2%/yr after publication (Apr 2025 →), though far smaller drawdown than holding Bitcoin.

## Running the USDJPY backtest
```
pip install pandas numpy
python backtests/usdjpy_breakout/backtest.py /folder/with/HISTDATA_COM_MT_USDJPY_zip_files
```
