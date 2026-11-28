import type { Lesson } from "./lessons";

/** More lessons, same shape as the first set. General education, not advice. */
export const MORE_LESSONS: Lesson[] = [
  // ---------- Indicators ----------
  {
    id: "vwap", title: "VWAP: the day's fair price", topic: "Indicators",
    summary: "The average price of the day, weighted by volume. Above it, buyers are in control; below it, sellers are.",
    points: [
      "VWAP resets every morning, so it only matters for day trades.",
      "Long ideas are cleaner above VWAP, and shorts are cleaner below it.",
      "In an uptrend, the first pullback to VWAP is a common place to look for an entry.",
      "Early in the session VWAP is still moving a lot, so give it 20 to 30 minutes to settle.",
    ],
    mistake: "Treating VWAP as solid support in the first minutes, when only a handful of trades have set it.",
  },
  {
    id: "relvol", title: "Relative volume: is today unusual?", topic: "Indicators",
    summary: "Volume so far today compared with what is normal for this time of day. 1x is normal, 2x or more means the stock is in play.",
    points: [
      "Compare like with like: volume by 10:30 against typical volume by 10:30, not against a full day.",
      "High relative volume plus news is what makes a good day-trade candidate.",
      "A move on low relative volume is easy to fade and often reverses.",
      "The Top movements drawer shows this as a multiple, for example 4.2× volume.",
    ],
    mistake: "Comparing the first hour's volume with a full-day average and thinking nothing is happening.",
  },
  {
    id: "sr", title: "Support and resistance", topic: "Indicators",
    summary: "Price levels where a stock has repeatedly stopped falling (support) or stopped rising (resistance).",
    points: [
      "The more times a level has held, the more traders watch it, and the stronger it tends to be.",
      "When resistance breaks, it often turns into support, and the reverse.",
      "Use levels for stops and targets: a stop just beyond support, a target just before resistance.",
      "The Technicals section of each idea lists its nearest support and resistance.",
    ],
    mistake: "Putting a stop exactly on the level. Price often pokes through by a few cents first. Leave some room.",
  },
  {
    id: "candles", title: "Reading a candle", topic: "Indicators",
    summary: "One bar shows open, high, low and close. The body is open to close; the thin wicks reach the high and low.",
    points: [
      "A green candle closed above where it opened. A red one closed below.",
      "A long lower wick means sellers pushed price down and buyers took it all back.",
      "A tiny body with long wicks (a doji) means indecision.",
      "What a candle means depends on where it appears: after a long fall is different from after a long rise.",
    ],
    mistake: "Memorizing pattern names and trading them without looking at the trend, the level, or the volume.",
  },

  // ---------- Setups ----------
  {
    id: "gap", title: "Gap and go", topic: "Setups",
    summary: "A stock opens well above (or below) yesterday's close on news and keeps going in that direction.",
    points: [
      "Strongest with a clear catalyst, a gap of 3% or more, and high relative volume.",
      "Wait for the first 5 to 15 minutes. The opening seconds are noise.",
      "Gaps with no news tend to fill, meaning price drifts back to yesterday's close.",
      "Your stop goes back under the opening range or the pre-market low.",
    ],
    mistake: "Buying the very first candle of the open, right at the high of the spike.",
  },
  {
    id: "pullback", title: "Pullback in an uptrend", topic: "Setups",
    summary: "In a rising stock, buy a short dip back to a moving average or support rather than chasing the high.",
    points: [
      "Look for a stock above its 50-day average that has pulled back 3 to 8% on lighter volume.",
      "Enter when it turns up again, with a stop just under the dip's low.",
      "The target is the previous high. A move to a new high is a bonus.",
      "If the dip comes on heavy volume or breaks the 50-day, skip it.",
    ],
    mistake: "Buying a falling stock because it is cheaper than yesterday, before it has shown it can turn.",
  },
  {
    id: "breakdown", title: "Breakdown short", topic: "Setups",
    summary: "A stock loses a support level on heavy volume and keeps falling. The short goes in after the break.",
    points: [
      "Best when the wider market is weak and the stock has been making lower highs.",
      "Enter on the break, or on a weak bounce back up to the broken level.",
      "The stop goes just above the broken level. If price gets back above it, the idea is wrong.",
      "The target is the next support, ideally at least twice the distance to your stop.",
    ],
    mistake: "Shorting a stock that is already far below support, where a sharp bounce is more likely than more selling.",
  },
  {
    id: "swingtrend", title: "Swing trend continuation", topic: "Setups",
    summary: "Hold a stock for 2 to 5 days while a clear trend carries it, instead of trading in and out within a day.",
    points: [
      "Ideas are marked Swing when the trend is clear and agrees with the move.",
      "The stop sits under the most recent swing low, not at a random percentage.",
      "Overnight gaps are the price you pay for a larger move. Size the position for that.",
      "Take some profit at the first target and trail the stop on the rest.",
    ],
    mistake: "Turning a failed day trade into a swing hold because you do not want to take the loss.",
  },

  // ---------- Risk ----------
  {
    id: "sizing", title: "Position sizing: the 0.5% rule", topic: "Risk",
    summary: "Decide how much you will lose if the stop hits, then work out how many shares fit that amount.",
    points: [
      "Shares = account size × risk percent ÷ (entry − stop).",
      "This app uses 0.5% of the account per trade, then caps the count by the cash available.",
      "A wider stop means fewer shares. A tight stop means more shares. The dollar risk stays the same.",
      "The share counts in each idea's details use this rule for every day-trading account.",
    ],
    mistake: "Picking the number of shares first, then putting the stop wherever it fits.",
  },
  {
    id: "stop", title: "Stops: where and why", topic: "Risk",
    summary: "A stop is the price where your idea is proven wrong. You get out there, whatever you hoped.",
    points: [
      "Place it where the idea fails (under support or the opening range), not at a round dollar amount.",
      "Keep it outside normal noise: roughly half to one typical daily move away.",
      "Never move a stop further away to give a losing trade more room.",
      "A fast gap can jump past a stop, so the loss can be larger than planned.",
    ],
    mistake: "Widening the stop after the trade goes against you, turning a small planned loss into a large one.",
  },
  {
    id: "rr", title: "Reward to risk", topic: "Risk",
    summary: "How much you aim to make compared with how much you risk. 2:1 means the target is twice as far as the stop.",
    points: [
      "The win rate you need to break even is 1 ÷ (1 + reward-to-risk).",
      "At 1:1 you need to win half the time. At 2:1, one trade in three. At 3:1, one in four.",
      "A big ratio on paper is useless if price rarely reaches the target.",
      "Most ideas here aim for at least 2:1. Skip setups that cannot offer it.",
    ],
    mistake: "Setting a very distant target to make the ratio look good, when price almost never gets there.",
  },
  {
    id: "dayloss", title: "The daily loss limit", topic: "Risk",
    summary: "A fixed amount you can lose in one day. When you hit it, you stop trading until tomorrow.",
    points: [
      "The header shows how much of the limit you have used and whether you are still open for signals.",
      "Losses make people trade bigger and faster to win it back. The limit is there to stop that.",
      "One bad day should never wipe out a week of good ones.",
      "The limit is set in Settings. Keep it small enough that hitting it is annoying, not painful.",
    ],
    mistake: "Deciding the limit does not count today because the next trade is a sure thing.",
  },

  // ---------- Shorting ----------
  {
    id: "squeeze", title: "The short squeeze", topic: "Shorting",
    summary: "Heavily shorted shares rise, shorts are forced to buy them back, and that buying pushes the price up further.",
    points: [
      "Shorts must cover when losses grow, and covering is buying. That feeds the rise.",
      "It is fastest in small, heavily shorted stocks with a surprise catalyst.",
      "A stop can fill far beyond its price because of the gap, so the loss can be much bigger than planned.",
      "In January 2021 GameStop rose from under $20 to over $300 within weeks, catching many shorts.",
    ],
    mistake: "Shorting a heavily shorted small cap that is already rising on news, and assuming it must come back down.",
  },
  {
    id: "borrow", title: "Borrowing shares, fees and recalls", topic: "Shorting",
    summary: "To short, your broker has to find shares to borrow. That costs money and is not always possible.",
    points: [
      "Short selling needs a margin account, and availability varies by stock and broker.",
      "Hard-to-borrow stocks carry high fees that build up every day you hold.",
      "The lender can recall the shares, forcing you to close the position at a bad time.",
      "Check that a short is available and what it costs before you build a plan around it.",
    ],
    mistake: "Planning a swing short in a hard-to-borrow stock and finding out the fee afterwards.",
  },
  {
    id: "failedbreak", title: "Failed breakout short", topic: "Shorting",
    summary: "A stock pushes above resistance, fails to hold, and drops back below. Buyers who chased the break are now trapped.",
    points: [
      "The signal is a close back under the level that was just broken.",
      "Trapped buyers sell to cut losses, which adds to the fall.",
      "The stop goes just above the failed high. If price takes that out, the setup is wrong.",
      "Works best when the breakout happened on light volume.",
    ],
    mistake: "Shorting at the first touch of resistance, before the breakout has actually failed.",
  },

  // ---------- Tax (United States) ----------
  {
    id: "termgain", title: "Short-term and long-term gains", topic: "Tax",
    summary: "Profit on shares held a year or less is taxed like ordinary income. Held longer than a year, it gets lower rates.",
    points: [
      "Day trades and swing trades are always short-term, so they are taxed at your regular rate.",
      "Federal long-term rates are 0%, 15% or 20%, depending on income. Your state may tax both.",
      "Holding a winner just past one year can cut the tax on it considerably.",
      "This is general information, not tax advice. Ask a tax professional about your situation.",
    ],
    mistake: "Selling a big winner a few days before it turns one year old without checking the date.",
  },
  {
    id: "daytax", title: "Day trading and your tax return", topic: "Tax",
    summary: "All your quick trades are short-term, and each sale is reported by your broker on a Form 1099-B.",
    points: [
      "Net losses offset gains. Up to $3,000 a year of extra losses can offset other income, and the rest carries forward.",
      "A loss on a stock you re-buy within 30 days can be disallowed under the wash-sale rule.",
      "Active traders can sometimes qualify for trader tax status, which changes how losses are treated. It has strict tests and deadlines.",
      "Keep your own records of each trade. They are useful if a figure on the 1099-B looks wrong.",
    ],
    mistake: "Ignoring the tax on short-term gains and spending profits before the bill arrives.",
  },
  {
    id: "lots", title: "Cost basis and tax lots", topic: "Tax",
    summary: "Each purchase of a stock is a lot with its own price and date. Which lot you sell decides the gain you report.",
    points: [
      "If you bought a stock three times, you hold three lots at three prices.",
      "Brokers use a default method, often first-in, first-out. Many let you pick specific lots.",
      "Selling the highest-cost lot realizes the smallest gain, or the biggest loss.",
      "A wash sale adds the disallowed loss to the cost of the replacement shares.",
    ],
    mistake: "Never checking which lots were sold, then being surprised by the gain reported.",
  },
];

/** A worked example with numbers for each new lesson. */
export const MORE_WORKED: Record<string, string> = {
  vwap: "A stock opens at $50, rises to $51, then dips back to $50.40 where VWAP is $50.45. It holds above VWAP and turns up. A long here with a stop at $50.20 risks $0.20 for a first target near $51.",
  relvol: "A stock normally trades 500,000 shares by 10:30. Today it has traded 1.5 million. That is 3x relative volume, a sign that many traders care today.",
  sr: "A stock has bounced off $48 three times and stalled at $53 twice. Buying near $48.20 with a stop at $47.60 risks $0.60, with a target at $52.70 for a gain of $4.50. That is a reward of 7.5 times the risk.",
  candles: "A candle opens at $20.00, drops to $19.40, and closes at $19.95. The long lower wick shows buyers took back almost everything. After a fall to support, that is a hint that selling is running out.",
  gap: "A stock closed at $30 and opens at $31.20 on an earnings beat, a 4% gap on 4x normal volume. After 10 minutes it holds above $31. A long with a stop under $30.80 risks $0.40, targeting $32.",
  pullback: "A stock above its 50-day average climbs to $60, dips to $56.50 on light volume, and turns up. Buying at $57 with a stop at $55.80 risks $1.20 to retest $60, which pays $3.00. That is 2.5 times the risk.",
  breakdown: "A stock has held $24 four times. It closes at $23.60 on 2x volume. Shorting a weak bounce to $23.90 with a stop at $24.20 risks $0.30, aiming for the next support at $22.80, which pays $1.10.",
  swingtrend: "A stock in a clear uptrend closes at $82 with its last swing low at $78. A swing long with a stop at $77.60 risks $4.40 per share. Size for the overnight gap risk and hold for 2 to 5 days.",
  sizing: "Account $20,000, risk 0.5% = $100. Entry $50, stop $49, so $1 risk per share. Shares = 100 ÷ 1 = 100. If cash allows only 60 shares, the cap wins and the real risk is $60.",
  stop: "You buy at $50 because support is at $49.50. The stop goes at $49.30, just under support. Placing it at $49.90 for a small loss would be inside normal noise and likely trigger on a wiggle.",
  rr: "Entry $50, stop $49, target $52. You risk $1 to make $2, a reward-to-risk of 2:1. Break-even win rate = 1 ÷ (1 + 2) = 33%. Winning 45% of such trades leaves a profit.",
  dayloss: "Loss limit $500. After two losing trades down $520, the app marks you closed for signals. Walking away keeps the day at -$520. Chasing more trades to win it back is how a small loss becomes a large one.",
  squeeze: "You short 200 shares at $12 with a stop at $13. News lifts it to $15 at the open and the stop fills at $15.20. The planned $200 loss is now $640, more than three times what you intended.",
  borrow: "You short 500 shares of a hard-to-borrow stock at $8 and the fee is 40% a year. Holding 10 days costs about $4,000 × 0.40 × 10/365, near $44. It matters more on a longer swing hold than on a day trade.",
  failedbreak: "A stock peaks at $41.50 and breaks above $41 resistance on light volume, then closes back at $40.70. Shorting at $40.70 with a stop at $41.60 risks $0.90 for a target of $39.20, a gain of $1.50.",
  termgain: "You buy at $20 and sell at $30 after 6 months, a $10 gain taxed as ordinary income. Selling after 13 months gets the lower long-term rate on the same gain, which can leave you with hundreds of dollars more on a large position.",
  daytax: "You make $4,000 on winners and lose $1,500 on losers in a year. The net gain is $2,500, taxed as short-term. If losses were $8,000 instead, the net loss is $4,000: you could use $3,000 against other income and carry the remaining $1,000 forward.",
  lots: "You bought 10 shares at $20 and 10 more at $30, and now sell 10 at $35. Selling the $20 lot reports a $150 gain. Selling the $30 lot reports $50. The method decides which one you get.",
};
