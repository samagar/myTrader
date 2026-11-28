# Do daily-chart readings improve the day-trade setups? 8 November 2026

**No.** Splitting the last year's intraday trades by the daily chart (50-day average, RSI, overall
tilt) did not turn any group positive in both the earlier period and the held-back period. The live
rules are unchanged.

Method as in [the live-filters retest](2026-11-07-live-filters.md): the 100 most liquid names on every
session plus gap names on gap days, 27,180 trades, earlier period before 1 July 2026, rest held back.
Reproduce with `spikes/filtered_backtest.py` then `spikes/daily_filter_study.py`.

| Setup | All trades | Daily chart agrees | Daily chart against |
|---|---:|---:|---:|
| `orb_long` | -0.21R / -0.25R | -0.23R / -0.24R | -0.25R / -0.22R |
| `orb_short` | -0.21R / -0.17R | -0.23R / -0.12R | -0.28R / -0.19R |
| `vwap_reclaim_long` | -0.42R / -0.41R | -0.42R / -0.55R | -0.40R / -0.37R |
| `vwap_loss_short` | -0.42R / -0.41R | -0.45R / -0.42R | -0.41R / -0.38R |

(earlier / held back.) Agreeing and opposing groups are indistinguishable, so the daily readings do
not sort winners from losers for these setups. The one positive-looking cell (`orb_short`, agrees,
score 70+) was -0.54R earlier and +0.07R held back: noise. Daily readings stay on the Morning list
as ideas and context, not as Trade now gates.
