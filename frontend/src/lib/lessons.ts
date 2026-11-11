import { MORE_LESSONS, MORE_WORKED } from "./lessons-more";

export interface Lesson {
  id: string;
  title: string;
  topic: "Indicators" | "Setups" | "Risk" | "Tax" | "Shorting";
  /** The reading in the Morning list this lesson explains, so today's real example can be shown. */
  reading?: string;
  summary: string;
  points: string[];
  mistake: string;
}

const BASE_LESSONS: Lesson[] = [
  {
    id: "ma", title: "Moving averages: the 50 and 200-day", topic: "Indicators", reading: "50-day average",
    summary: "An average of the last N closes. Price above it means buyers have been winning over that period.",
    points: [
      "50-day = medium-term trend. 200-day = long-term trend.",
      "The 20-day crossing above the 50-day shows momentum turning up; below shows it turning down.",
      "Averages lag. They confirm a trend after it starts; they do not predict turns.",
      "Price far above its 50-day (10%+) is stretched, and often pulls back toward it.",
    ],
    mistake: "Buying only because price crossed above the line, with no check on volume or the wider market.",
  },
  {
    id: "rsi", title: "RSI: momentum and stretch", topic: "Indicators", reading: "RSI (14)",
    summary: "A 0–100 gauge of how strong recent gains were against recent losses.",
    points: [
      "Above 70 is overbought: a strong run that is likely to pause. Below 30 is oversold.",
      "In a strong uptrend RSI can stay above 70 for weeks. It is a caution, not a sell signal.",
      "Best use: avoid chasing a buy at 75+, and avoid shorting something at 25.",
    ],
    mistake: "Shorting a stock only because RSI is above 70 while it is breaking out on heavy volume.",
  },
  {
    id: "macd", title: "MACD: is momentum building or fading?", topic: "Indicators", reading: "MACD (12,26,9)",
    summary: "The gap between a fast and a slow average, compared with its own 9-day average (the signal line).",
    points: [
      "MACD above its signal line: momentum is positive. Below: negative.",
      "A shrinking gap (fading) warns that the move is tiring before price turns.",
      "It works best in trends. In sideways markets it flips constantly and gives false signals.",
    ],
    mistake: "Trading every crossover in a choppy market.",
  },
  {
    id: "boll", title: "Bollinger bands and squeezes", topic: "Indicators", reading: "Bollinger (20,2)",
    summary: "Bands two standard deviations around the 20-day average. They widen when the stock is volatile.",
    points: [
      "Touching the upper band is strength, but also stretch. Context decides which.",
      "A squeeze (the narrowest bands in months) often comes before a large move. It does not say which way.",
      "Wait for the break and for volume to confirm the direction.",
    ],
    mistake: "Assuming a close outside the band must reverse. In breakouts price can walk along the band.",
  },
  {
    id: "volume", title: "Volume: who is behind the move", topic: "Indicators", reading: "Volume",
    summary: "Volume against its 20-day average shows how much money backs a move.",
    points: [
      "A breakout on 1.5x+ volume is more believable than one on thin volume.",
      "Heavy volume on a down day is distribution: sellers in size.",
      "Low volume rallies tend to fade.",
    ],
    mistake: "Trusting a breakout that happens on lighter-than-normal volume.",
  },
  {
    id: "atr", title: "Typical move (ATR): sizing a day trade", topic: "Risk", reading: "Typical move",
    summary: "Average true range is how far a stock normally travels in a day. It sets realistic stops and targets.",
    points: [
      "A stock that moves 1% a day will rarely give a 2% day trade. Pick stocks that move 2%+.",
      "Put stops outside normal noise, around 0.5–1 ATR, not at an arbitrary 1%.",
      "Your 2% goal is for the whole account, not each stock.",
    ],
    mistake: "Using the same stop percentage on a calm stock and a wild one.",
  },
  {
    id: "orb", title: "Opening range breakout", topic: "Setups",
    summary: "Mark the high and low of the first 5–15 minutes. A break above (or below) with volume can run.",
    points: [
      "Works best on a gap with news and high relative volume.",
      "The stop sits back inside the range; the target is a multiple of the risk.",
      "Many breakouts fail. This app tracks results, and no setup has passed its proof gate yet.",
    ],
    mistake: "Chasing a break that is already 1 ATR beyond the range.",
  },
  {
    id: "r", title: "R multiples and expectancy", topic: "Risk",
    summary: "1R is what you risk on a trade (entry to stop). Results measured in R compare trades of any size.",
    points: [
      "Expectancy = average win in R × win rate − average loss in R × loss rate.",
      "A 40% win rate is fine if wins average 2R and losses 1R.",
      "You need 100+ trades before expectancy means anything. Fewer is mostly luck.",
    ],
    mistake: "Judging a setup after five trades.",
  },
  {
    id: "pdt", title: "Pattern day trader rule", topic: "Risk",
    summary: "A margin account with under $25,000 equity is limited to 3 day trades in 5 trading days.",
    points: [
      "A day trade is buying and selling (or shorting and covering) the same stock the same day.",
      "Dropping below $25,000 can lock the account from day trading.",
      "Keep a cushion above the line. The Portfolio summary shows your distance.",
    ],
    mistake: "Running equity right at the line and losing it on one bad day.",
  },
  {
    id: "short", title: "Shorting: unlimited loss and borrow", topic: "Shorting",
    summary: "Selling borrowed shares to profit if the price falls. Risk is unlimited if it rises.",
    points: [
      "A stop is essential. Short squeezes can gap far past it.",
      "Hard-to-borrow stocks cost fees and can be recalled.",
      "Shorting after earnings or news halts is especially dangerous.",
    ],
    mistake: "Shorting a small cap that is rising on news, without a stop.",
  },
  {
    id: "tlh", title: "Tax-loss harvesting and the wash-sale rule", topic: "Tax",
    summary: "Selling a loser to realize the loss offsets gains (and up to $3,000 of ordinary income a year).",
    points: [
      "Buying the same or a substantially identical security within 30 days before or after the sale disallows the loss (wash sale).",
      "The wash-sale rule applies across all your accounts, including IRAs.",
      "A similar but not identical stock or ETF can keep your market exposure while the 30 days pass.",
      "Short-term losses (held under a year) offset short-term gains first, which are taxed higher.",
    ],
    mistake: "Selling in one account and buying back in another the same week.",
  },
];

export const LESSONS: Lesson[] = [...BASE_LESSONS, ...MORE_LESSONS];

/** One lesson per day, rotating through the list. */
export function lessonOfTheDay(date: Date): Lesson {
  const day = Math.floor(date.getTime() / 86_400_000);
  return LESSONS[day % LESSONS.length];
}

/** A worked example with numbers for each lesson. Shown under the lesson. */
const BASE_WORKED: Record<string, string> = {
  ma: "A stock closes at $52 with its 50-day average at $47. It is 10.6% above the line, so a pullback toward $47 is common. Buying there with a stop under $45 risks about $2 to make a move back to $52.",
  rsi: "RSI hits 78 after five up days and the stock is $60. Buying now means chasing. Waiting for RSI to cool to the 50s, perhaps a pullback to $57, gives a better entry and a closer stop.",
  macd: "MACD is above its signal line but the gap has shrunk for three days while price keeps rising. That fade often shows up before a pause. Tighten your stop or take part of the profit.",
  boll: "Band width falls to its narrowest in 6 months, then price closes outside the upper band on double volume. A squeeze that resolves with volume is more reliable than one that drifts out on thin trading.",
  volume: "A breakout above $40 on 3x average volume shows many buyers. The same break on half the usual volume is more likely to fail and fall back under $40.",
  atr: "A $50 stock moves about 3% ($1.50) a day. A day-trade stop under $0.40 sits inside normal noise and is hit by chance. A stop about 1x the typical move is $1.50 away, so size the shares to risk only what you chose.",
  orb: "The first 15 minutes trade between $98.20 and $99.40. A close above $99.40 on rising volume is the signal. The stop goes near the middle of the range, about $98.80, and the target is twice that risk.",
  r: "Risk $50 per trade. A win that makes $100 is +2R, a loss is -1R. If you win 40% of trades at +2R and lose 60% at -1R, the average is 0.4 x 2 - 0.6 x 1 = +0.2R per trade, or $10.",
  pdt: "Under $25,000 in a margin account, a fourth day trade within 5 business days flags you as a pattern day trader and can restrict the account for 90 days. Count your round trips before you open a new one.",
  short: "You short 100 shares at $20 with a stop at $21: the risk is $100. If a takeover pushes it to $35 overnight, the loss is $1,500. A short has no cap, so the stop and the size matter more than on a long.",
  tlh: "You hold a stock down $1,200 and sell it, then buy a similar ETF the same day. The loss offsets other gains, and you stay invested. Buying the same stock within 30 days before or after the sale would disallow the loss.",
};

export const WORKED: Record<string, string> = { ...BASE_WORKED, ...MORE_WORKED };
