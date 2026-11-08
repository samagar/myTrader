"""Does the daily chart (50-day, RSI, tilt) sort winning day trades from losing ones?

    .venv/bin/python -m spikes.daily_filter_study intraday.csv

Reads the CSV from spikes.filtered_backtest. Rules are judged on trades before 1 July 2026 and
checked once on the rest."""
import csv
import math
import sys
from collections import defaultdict

SPLIT = "2026-07-01"


def stats(rs):
    n = len(rs)
    if n == 0:
        return "n=0"
    m = sum(rs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in rs) / (n - 1)) if n > 1 else 0
    return f"{m:+.3f}R  n={n}  se={sd / math.sqrt(n):.3f}  win={sum(1 for x in rs if x > 0) / n:.0%}"


def main(path):
    rows = list(csv.DictReader(open(path)))
    by = defaultdict(list)
    for r in rows:
        if not r["tilt"]:
            continue
        side = 1 if r["setup"].endswith("long") else -1
        tilt = float(r["tilt"]) * side  # + means the daily chart agrees with the trade
        rsi = float(r["rsi"]) if r["rsi"] else None
        ma = r["ma50"]
        agree_ma = ma and ((ma == "bull") == (side == 1))
        score = int(r["score"]) if r["score"] else 0
        groups = {
            "all": True,
            "daily agrees (tilt>=0.3)": tilt >= 0.3,
            "daily neutral": -0.3 < tilt < 0.3,
            "daily against (tilt<=-0.3)": tilt <= -0.3,
            "50-day agrees": bool(agree_ma),
            "50-day against": bool(ma) and not agree_ma,
            "rsi stretched with trade": rsi is not None and ((side == 1 and rsi >= 70) or (side == -1 and rsi <= 30)),
            "rsi room (30-70)": rsi is not None and 30 < rsi < 70,
            "agrees + score>=70": tilt >= 0.3 and score >= 70,
            "against + score>=70": tilt <= -0.3 and score >= 70,
        }
        period = "earlier" if r["entered_at"] < SPLIT else "held back"
        for name, on in groups.items():
            if on:
                by[(r["setup"], name, period)].append(float(r["r"]))
    for setup in sorted({k[0] for k in by}):
        print(f"\n{setup}")
        for name in dict.fromkeys(k[1] for k in by if k[0] == setup):
            print(f"  {name:30s} earlier: {stats(by[(setup, name, 'earlier')]):40s} held back: {stats(by[(setup, name, 'held back')])}")


if __name__ == "__main__":
    main(sys.argv[1])
