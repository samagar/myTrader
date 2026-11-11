/** The plain-language explanation of each lesson: what the idea is and why traders use it. */
export const CONCEPT: Record<string, string[]> = {
  ma: [
    "A moving average adds up the last N closing prices and divides by N, then repeats that every day. The line it draws is a smoothed version of the price, with the daily noise taken out.",
    "Traders use it as a quick read on direction. A rising line with price above it says buyers have been in charge over that window. A falling line with price below it says the opposite.",
  ],
  rsi: [
    "The relative strength index compares the average size of recent up days with recent down days over 14 days and squeezes the result onto a scale from 0 to 100.",
    "A high number means the stock has been rising fast, and a low number means it has been falling fast. It shows how stretched a move is, not which way it goes next.",
  ],
  macd: [
    "MACD subtracts a slow average (26 days) from a fast one (12 days). When the fast average pulls away from the slow one, momentum is building. When it moves back toward it, momentum is fading.",
    "The signal line is a 9-day average of that gap. Crossings between the two are what people watch, and the histogram shows how wide the gap is.",
  ],
  boll: [
    "Bollinger bands draw a line two standard deviations above and below the 20-day average. In calm periods the bands pinch together, and in wild periods they spread apart.",
    "Because the width follows volatility, the bands help you tell a quiet stock from a restless one, and a squeeze shows quiet that often gives way to a move.",
  ],
  volume: [
    "Volume is the number of shares that changed hands. Price shows where traders agreed to trade, while volume shows how many of them cared.",
    "A move that comes with lots of shares is backed by real money. A move on few shares can be reversed by a handful of orders.",
  ],
  atr: [
    "Average true range measures how far a stock usually travels in a day, counting gaps from the previous close. It is shown as a dollar amount or as a percent of the price.",
    "It answers a practical question: how much room does this stock need? A calm stock needs a tight stop. A wild one needs a wide stop, and fewer shares to keep the risk the same.",
  ],
  orb: [
    "The opening range is the high and low of the first few minutes of trading. Early on, buyers and sellers are still sorting out the day, so the range is where that fight happens.",
    "A decisive break out of the range, with extra volume, suggests one side has won. The trade is to join that side, with the stop back inside the range if you were wrong.",
  ],
  r: [
    "R is your own yardstick for risk. If you buy at $50 with a stop at $49, then 1R is $1 a share. A trade that makes $2 a share made 2R, and a stop-out lost 1R.",
    "Measuring in R lets you compare a 10-share trade with a 1,000-share one on equal terms. Averaging the R of many trades gives your expectancy, the edge you have per trade.",
  ],
  pdt: [
    "The pattern day trader rule is a US regulation. A margin account that makes four or more day trades in five business days is flagged, and it must keep at least $25,000 in equity.",
    "Rules at brokers and regulators can change, so check what your broker applies today. The Portfolio page shows how far your equity is above the line.",
  ],
  short: [
    "Short selling means borrowing shares, selling them now, and buying them back later. If the price falls, you buy back cheaper and keep the difference. If it rises, you lose.",
    "A long position can lose at most what you paid. A short can lose more than the price you sold at, because a stock can keep rising. That is why shorts need a firm stop and smaller size.",
  ],
  tlh: [
    "When you sell a stock for less than you paid, you realize a loss. That loss can cancel gains from other sales, which lowers your tax bill for the year.",
    "The wash-sale rule blocks a trick: selling a loser and buying it right back. If you buy the same or a very similar security within 30 days before or after the sale, the loss is pushed into the new shares instead of counting now.",
  ],
  vwap: [
    "VWAP adds up price times shares for every trade since the open, then divides by the total shares. It is the average price paid by everyone today, with big trades counting more.",
    "Big funds often try to buy below it and sell above it. So traders treat it as the line between a good price and a poor one for the day.",
  ],
  relvol: [
    "Raw volume is hard to judge by itself: a million shares is huge for one stock and nothing for another. Relative volume fixes this by comparing today's volume with that stock's own normal.",
    "The reading is a multiple. 1x is a normal day, 3x means three times as busy. Stocks that are far busier than normal are the ones with something going on.",
  ],
  sr: [
    "Price tends to remember where it turned before. Buyers who missed the last bounce wait for it again, and holders who got stuck at a high sell when it comes back. That repeats at the same prices.",
    "Support is a floor under the price and resistance is a ceiling over it. They are zones, not exact lines, so allow a little room around them.",
  ],
  candles: [
    "A candle summarizes one period, such as a day or five minutes. The body spans the open and the close. The wicks above and below show how far price went before returning.",
    "Long wicks tell you a move was rejected. Big bodies with short wicks tell you one side controlled the whole period.",
  ],
  gap: [
    "A gap happens when the stock opens away from the previous close, with no trading in between. Usually it is news that changed what people will pay while the market was shut.",
    "If the news is strong and many traders pile in, the gap tends to continue. If it was just a small blip, the price often drifts back to close the gap.",
  ],
  pullback: [
    "Trends do not move in a straight line. They climb, rest, and climb again. The rest is a pullback.",
    "A pullback lets you buy a strong stock closer to support instead of at the top of a run, so your stop can be tighter and your reward larger for the same risk.",
  ],
  breakdown: [
    "A support level holds because buyers keep stepping in there. When it finally breaks, those buyers are wrong and many of them sell, which adds to the move down.",
    "The breakdown short tries to ride that selling. Because the break turns support into resistance, a bounce back up to the old level is a natural place to enter.",
  ],
  swingtrend: [
    "A swing trade holds for days, not hours. It uses the stock's larger trend, which moves more slowly but further than a single day's range.",
    "You are paid for the bigger move, but you carry the stock overnight. News and gaps can happen while the market is closed, so position size matters more.",
  ],
  sizing: [
    "Position sizing decides how much you can lose before you decide anything else. Pick a small fixed percent of the account, such as 0.5%, as the loss you accept on one trade.",
    "Then the stop distance sets the share count. A far stop means fewer shares, so the dollar loss at the stop is always the same.",
  ],
  stop: [
    "A stop-loss is an order, or a rule you follow, that closes the trade when price reaches a chosen level. It limits the loss before you are tempted to hope.",
    "A good stop sits at the point where your reason for the trade stops being true. Everything before that point is noise.",
  ],
  rr: [
    "Reward to risk compares the distance to your target with the distance to your stop. Risking $1 to make $2 is 2:1.",
    "It decides how often you have to be right. With 2:1 you can lose twice for every win and still break even.",
  ],
  dayloss: [
    "A daily loss limit is a rule you set before the market opens: if I lose this much, I am done for the day.",
    "It exists because judgment gets worse after losses. A fixed limit takes the decision away from a stressed version of you.",
  ],
  squeeze: [
    "Short sellers have to buy shares back eventually. When the price rises against many of them at once, their buying pushes it up further, which forces more of them to buy.",
    "The loop can run far past anything the company's value justifies, and then collapse. That is the danger of being short, and the reason it is risky to trade either side.",
  ],
  borrow: [
    "A short sale needs shares from someone's account. Your broker lends them to you from its own or its clients' inventory. When few shares are available, borrowing gets expensive.",
    "The rate can change every day, and the lender can ask for the shares back. A short you planned to hold for a week can be forced shut early.",
  ],
  failedbreak: [
    "A breakout draws in buyers who expect a run. If price cannot hold above the level, those buyers are underwater, and they have to sell.",
    "The failed breakout short bets on that exit. You wait until price is back under the level instead of guessing the top.",
  ],
  termgain: [
    "In the US, how long you hold a stock decides how the profit is taxed. One year or less is short-term, and the gain is added to your income. More than one year is long-term, with lower rates.",
    "The count starts the day after you buy. Because day and swing trades are always short-term, active trading is usually taxed at the highest rate for the money it makes.",
  ],
  daytax: [
    "Your broker reports every sale to the tax authority and to you on Form 1099-B, with proceeds and, usually, cost. You add the totals to your return.",
    "Trading a lot makes the paperwork bigger, not different. The same rules on gains, losses and wash sales apply to every trade, however short.",
  ],
  lots: [
    "Every time you buy a stock, that purchase is a separate lot with its own date and price. A sale draws from those lots in an order your broker applies.",
    "Because the lots cost different amounts, the order changes the profit that is reported. It is worth knowing what your broker's default is.",
  ],
};
