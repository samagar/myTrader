# Three new entry ideas: none have an edge. 8 November 2026

**None clear the gate.** All three lose money in the earlier and the held-back period. The live rules are unchanged.

Method as in the earlier retests: same risk plan, stops and targets as live. Swing judged before 2024, then 2024 onward; the day trade before 1 July 2026, then the rest. Reproduce with `spikes/new_setups.py`.

| Setup | Earlier | Held back | Trades | Target hit |
|---|---:|---:|---:|---:|
| `pullback_50_long` (swing, 2016+) | -0.099R | -0.101R | 57,499 | 5% |
| `squeeze_long` (swing, 2016+) | -0.105R | -0.060R | 3,648 | 3% |
| `gap_hold_long` (day, last year) | -0.258R | -0.110R | 1,128 | 8% |

- Pullback is negative in every one of 11 years (best -0.04R). With ~57k trades the standard error is 0.004R, so this is a firm "no edge", not noise.
- Squeeze improves over time and reached 0.00R in 2026, but is negative in the other 10 years.
- Gap-hold is worse than the plain Practice rule it narrows; holding half the gap did not help.
- Targets at 2x risk are rarely reached (3-8%), so these losses are mostly stop-outs and timeouts.
