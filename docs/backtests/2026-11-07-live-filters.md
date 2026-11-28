# Retest with the live filters: 7 November 2026

**All six setups stay off.** One narrow rule looks promising but isn't proven: `orb_long`, on stocks
that gapped 3% or more, with a score of 80 or more. The app's gate and saved results are unchanged.

This follows [the first run](2026-11-06-first-run.md). The live app scans in-play names and scores
each signal. The score ranks signals and sets alerts, but it only drops weak shorts in an uptrend.
So this retest asked two things: do in-play stocks do better, and do higher scores do better?

## Method

- **Intraday:** the last 365 days. The 100 most liquid names on every session, plus the 500 names
  that gap most often, on sessions they gapped 3% or more. That covers 76% of in-play days.
- **Swing:** all 2,829 names, from 2016. Shorts in an uptrend are dropped, as they are live.
- **Holdback:** rules were judged on the earlier period only: intraday before 1 July 2026, swing
  before 2024. One rule was then checked once on the later data.

## Earlier period

| Setup | All trades | Gap 3%+ | Gap 3%+, score 80+ |
|---|---:|---:|---:|
| `orb_long` | -0.206R (2,840) | -0.195R (1,786) | **+0.056R (81)** |
| `orb_short` | -0.217R (1,842) | -0.162R (1,073) | -0.802R (6) |
| `vwap_reclaim_long` | -0.419R (7,884) | -0.371R (4,284) | -0.368R (278) |
| `vwap_loss_short` | -0.421R (5,099) | -0.333R (2,470) | -0.351R (53) |

| Swing setup | All trades | Score 80+ |
|---|---:|---:|
| `base_breakout_long` | -0.077R (3,654) | -0.028R (211) |
| `base_breakdown_short` | -0.147R (2,939) | -0.004R (72) |

- **In-play stocks do a little better,** and target hits rise, but every setup stays negative.
- **The score doesn't sort winners from losers.** Across the bands, higher is usually no better. In
  `vwap_reclaim_long`, scores under 50 did best. Swing longs under 50 also led, at +0.037R (248).

## The one rule that was checked

`orb_long`, gap 3% or more, score 80 or more:

| Period | Trades | Win rate | Hit target | Average | Standard error |
|---|---:|---:|---:|---:|---:|
| Earlier | 81 | 46.9% | 11.1% | +0.056R | 0.115R |
| Held back | 20 | 60.0% | 20.0% | +0.247R | 0.239R |
| Whole year | 101 | 49.5% | 12.9% | +0.094R | 0.104R |

The held-back result went the right way, and the whole-year figures would clear the numeric gate.
That isn't proof:

- **It was the best of about 50 groups,** so some good luck is expected in the one picked.
- **The average is under one standard error from zero,** so it can't be told apart from no edge.
- **The held-back sample is 20 trades,** and its first half was -0.285R, its second +0.779R.

## Limits

- The names were picked by how often they gapped over this same year, and 24% of in-play days are
  missing. The gap uses the opening price, not the premarket quote.
- Past regime readings can't use VIX. Earnings and short-interest facts are unknown.
- The live limits of 5 trades a day and the loss guardrails aren't applied.
- About 100 trades a year is roughly 2 a week, so a 2 to 4 week paper run would give only 4 to 8.

To repeat this, run `spikes/filtered_backtest.py` from `backend/`. It saves nothing to the app.
