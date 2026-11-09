# Stricter comparison, monthly rankings, sector rotation. 8 November 2026

**Nothing beats the market clearly.** One idea, 12-1 month momentum, leans positive but is not statistically firm.
Reproduce with `spikes/market_relative.py`. Today's survivors only, so every figure runs optimistic.
Earlier period is before 2024, held back is 2024 on. Costs: 0.1% per short trade, 0.2% per monthly rebalance.

## Short-term patterns against buying all liquid stocks for the same days

| Pattern | Period | Raw per trade | Against the market |
|---|---|---:|---:|
| RSI(2) below 10 | earlier | +0.15% | -0.08% (t -5.4) |
| RSI(2) below 10 | held back | +0.34% | -0.26% (t -11.2) |
| New 52-week high, hold 20 days | earlier | +0.21% | -0.37% (t -7.1) |
| New 52-week high, hold 20 days | held back | +0.72% | -1.28% (t -14.7) |

The raw gains were market drift. Against the market both lose, in both periods.

## Monthly rankings, long the top tenth, held a month

| Ranking | Period | Top tenth per month | Against all stocks |
|---|---|---:|---:|
| 12-1 month momentum | earlier (84 months) | +1.37% | +0.54% (t 1.5) |
| 12-1 month momentum | held back (34 months) | +2.05% | +0.93% (t 0.9) |
| Closeness to 52-week high | earlier | +0.25% | -0.58% (t -1.6) |
| Closeness to 52-week high | held back | +0.47% | -0.66% (t -1.8) |

- Momentum beat the market in 8 of 10 years (best 2020 +2.5%, worst 2021 -0.7%), but neither period is significant on its own. Survivors-only data flatters it.
- Closeness to the 52-week high lagged the market in every year.

## Sector ETF rotation (top 3 of 9 by 6-month return, monthly)

| Period | Rotation | With 10-month trend filter | SPY | All 9 sectors |
|---|---:|---:|---:|---:|
| earlier | +8.4%/yr | +6.1%/yr | +11.3%/yr | +9.1%/yr |
| held back | +3.5%/yr | +2.5%/yr | +16.1%/yr | +13.1%/yr |

Rotation lowered the drawdown a little and lost to simply holding SPY in both periods.

## Rerun with delisted stocks included

Alpaca keeps price history for stocks that were delisted (checked on SIVB, FRC, TWTR, ATVI). `spikes/delisted_fetch.py`
downloaded 1,884 delisted tickers with 300+ days of bars from 2016, and `market_relative.py --delisted` adds them.

| Result | Survivors only | With delisted |
|---|---:|---:|
| Momentum vs all stocks, earlier | +0.54% a month | +0.50% |
| Momentum vs all stocks, held back | +0.93% | +0.91% |
| RSI(2) vs market, held back | -0.26% | -0.27% |
| 52-week high vs market, held back | -1.28% | -1.30% |

Survivorship bias was small here. Nothing changed the conclusions. Limits: a bankrupt stock's last bars may
stop before its final collapse, and reused tickers can join two different companies. Those would push results
slightly optimistic.
