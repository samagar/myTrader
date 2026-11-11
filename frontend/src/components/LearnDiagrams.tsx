import type { ReactNode } from "react";

type P = [number, number];
const path = (pts: P[]) => "M" + pts.map((p) => `${p[0]} ${p[1]}`).join(" L");

function Frame({ label, children }: { label: string; children: ReactNode }) {
  return (
    <svg className="diagram" viewBox="0 0 360 180" role="img" aria-label={label}>
      <defs>
        <marker id="dg-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" className="dg-fill-acc" />
        </marker>
      </defs>
      {children}
    </svg>
  );
}

function T({ x, y, children, anchor = "start", tone = "txt" }: { x: number; y: number; children: ReactNode; anchor?: "start" | "middle" | "end"; tone?: "txt" | "sub" | "up" | "down" | "acc" }) {
  return <text x={x} y={y} textAnchor={anchor} className={`dg-t dg-t-${tone}`}>{children}</text>;
}

const Line = ({ pts, tone = "txt", dash, w = 2.2 }: { pts: P[]; tone?: string; dash?: boolean; w?: number }) => (
  <path d={path(pts)} className={`dg-line dg-${tone}`} strokeWidth={w} strokeDasharray={dash ? "5 4" : undefined} fill="none" />
);
const H = ({ y, x1 = 20, x2 = 340, tone = "sub", dash = true }: { y: number; x1?: number; x2?: number; tone?: string; dash?: boolean }) => (
  <line x1={x1} x2={x2} y1={y} y2={y} className={`dg-line dg-${tone}`} strokeWidth={1.4} strokeDasharray={dash ? "5 4" : undefined} />
);
const Box = ({ x, y, w, h, tone = "acc", children }: { x: number; y: number; w: number; h: number; tone?: string; children?: ReactNode }) => (
  <g><rect x={x} y={y} width={w} height={h} rx={8} className={`dg-box dg-bx-${tone}`} />{children}</g>
);
const Arrow = ({ from, to }: { from: P; to: P }) => (
  <line x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} className="dg-line dg-acc" strokeWidth={2} markerEnd="url(#dg-arrow)" />
);
const Candle = ({ x, open, close, high, low, w = 16 }: { x: number; open: number; close: number; high: number; low: number; w?: number }) => {
  const up = close < open; // y grows downward: a lower y is a higher price
  return (
    <g>
      <line x1={x} x2={x} y1={high} y2={low} className={`dg-line ${up ? "dg-up" : "dg-down"}`} strokeWidth={2} />
      <rect x={x - w / 2} y={Math.min(open, close)} width={w} height={Math.max(4, Math.abs(open - close))} rx={2} className={up ? "dg-fill-up" : "dg-fill-down"} />
    </g>
  );
};

const price: P[] = [[20, 140], [50, 120], [80, 132], [110, 98], [140, 108], [170, 78], [200, 90], [230, 58], [260, 68], [290, 40], [320, 48], [340, 34]];
const smooth: P[] = [[20, 142], [80, 130], [140, 112], [200, 92], [260, 72], [340, 52]];

const DIAGRAMS: Record<string, () => ReactNode> = {
  ma: () => (
    <Frame label="Price rising above its slower, smoother moving average">
      <Line pts={price} tone="txt" /><Line pts={smooth} tone="acc" w={3} />
      <T x={24} y={26} tone="txt">Price</T><T x={24} y={44} tone="acc">50-day average (smoother, lags)</T>
      <T x={340} y={172} anchor="end" tone="sub">Price above a rising line = buyers in charge</T>
    </Frame>
  ),
  rsi: () => (
    <Frame label="RSI line between the 30 oversold and 70 overbought levels">
      <rect x={20} y={20} width={320} height={34} className="dg-zone-down" /><rect x={20} y={126} width={320} height={34} className="dg-zone-up" />
      <H y={54} /><H y={126} />
      <T x={26} y={38} tone="down">70 · overbought: caution, not a sell signal</T><T x={26} y={148} tone="up">30 · oversold</T>
      <Line pts={[[20, 110], [60, 90], [100, 70], [140, 44], [180, 36], [220, 62], [260, 100], [300, 140], [340, 120]]} tone="acc" w={2.6} />
    </Frame>
  ),
  macd: () => (
    <Frame label="MACD line crossing its signal line with a histogram below">
      <Line pts={[[20, 90], [80, 76], [140, 50], [200, 44], [260, 66], [340, 98]]} tone="acc" w={2.6} />
      <Line pts={[[20, 96], [80, 88], [140, 66], [200, 52], [260, 58], [340, 80]]} tone="txt" dash />
      {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => {
        const hgt = [4, 12, 22, 14, 6, -6, -14, -20][i];
        return <rect key={i} x={30 + i * 38} y={hgt >= 0 ? 150 - hgt : 150} width={20} height={Math.abs(hgt)} className={hgt >= 0 ? "dg-fill-up" : "dg-fill-down"} />;
      })}
      <H y={150} dash={false} /><T x={24} y={22} tone="acc">MACD</T><T x={74} y={22} tone="txt">signal</T><T x={340} y={174} anchor="end" tone="sub">Histogram shrinking = momentum fading</T>
    </Frame>
  ),
  boll: () => (
    <Frame label="Bollinger bands narrowing in a squeeze then price breaking out">
      <Line pts={[[20, 40], [100, 62], [180, 78], [240, 82], [300, 50], [340, 28]]} tone="sub" />
      <Line pts={[[20, 140], [100, 118], [180, 104], [240, 98], [300, 124], [340, 150]]} tone="sub" />
      <Line pts={[[20, 90], [100, 90], [180, 91], [240, 90], [300, 87], [340, 89]]} tone="acc" dash />
      <Line pts={[[20, 96], [60, 84], [100, 98], [140, 88], [180, 94], [220, 86], [260, 70], [300, 44], [340, 30]]} tone="txt" />
      <T x={190} y={172} anchor="middle" tone="sub">Tight squeeze, then a breakout</T>
    </Frame>
  ),
  volume: () => (
    <Frame label="Price breakout accompanied by a tall volume bar">
      <Line pts={[[20, 70], [60, 64], [100, 72], [140, 62], [180, 66], [220, 60], [260, 34], [300, 26]]} tone="txt" />
      {[10, 12, 9, 11, 10, 12, 34, 20].map((v, i) => <rect key={i} x={28 + i * 38} y={168 - v * 2.6} width={22} height={v * 2.6} className={i === 6 ? "dg-fill-up" : "dg-fill-mute"} />)}
      <T x={248} y={104} anchor="end" tone="up">Breakout on 3x volume</T><T x={20} y={96} tone="sub">Normal days</T>
    </Frame>
  ),
  atr: () => (
    <Frame label="Candles with a bracket showing the typical daily range">
      <Candle x={70} open={110} close={70} high={56} low={124} /><Candle x={140} open={72} close={104} high={60} low={118} /><Candle x={210} open={104} close={66} high={52} low={116} />
      <line x1={290} x2={290} y1={52} y2={124} className="dg-line dg-acc" strokeWidth={2} markerStart="url(#dg-arrow)" markerEnd="url(#dg-arrow)" />
      <T x={300} y={92} tone="acc">Typical</T><T x={300} y={108} tone="acc">move</T>
      <T x={20} y={160} tone="sub">Stops sit outside this noise; calm stocks need tighter stops.</T>
    </Frame>
  ),
  orb: () => (
    <Frame label="Opening range box with a breakout above it">
      <rect x={30} y={70} width={90} height={46} className="dg-zone-acc" />
      <Line pts={[[30, 92], [50, 74], [70, 112], [90, 80], [120, 96], [160, 82], [200, 54], [250, 38], [300, 28]]} tone="txt" />
      <H y={70} x1={30} x2={330} tone="up" /><H y={116} x1={30} x2={330} tone="down" />
      <T x={34} y={136} tone="sub">First 5 to 15 minutes</T><T x={330} y={64} anchor="end" tone="up">Break above = entry</T><T x={330} y={132} anchor="end" tone="down">Stop back inside the range</T>
    </Frame>
  ),
  r: () => (
    <Frame label="A ladder from minus 1R at the stop to plus 2R at the target">
      <H y={36} tone="up" dash={false} /><H y={78} tone="up" /><H y={120} tone="txt" dash={false} /><H y={158} tone="down" dash={false} />
      <T x={26} y={30} tone="up">+2R · target ($2 a share)</T><T x={26} y={72} tone="up">+1R</T>
      <T x={26} y={114} tone="txt">Entry · $50</T><T x={26} y={152} tone="down">−1R · stop ($49): the most you accept losing</T>
    </Frame>
  ),
  pdt: () => (
    <Frame label="Five trading days with three day trades used and a fourth flagged">
      {[0, 1, 2, 3, 4].map((i) => (
        <g key={i}>
          <Box x={24 + i * 62} y={50} w={54} h={70} tone={i < 3 ? "up" : i === 3 ? "down" : "mute"} />
          <T x={51 + i * 62} y={44} anchor="middle" tone="sub">Day {i + 1}</T>
          <T x={51 + i * 62} y={92} anchor="middle" tone={i < 3 ? "up" : i === 3 ? "down" : "sub"}>{i < 3 ? `Trade ${i + 1}` : i === 3 ? "4th: flag" : "—"}</T>
        </g>
      ))}
      <T x={180} y={150} anchor="middle" tone="sub">Under $25,000: a 4th day trade in 5 days can restrict the account</T>
    </Frame>
  ),
  short: () => (
    <Frame label="Short selling profit and loss against the price">
      <H y={92} dash={false} /><line x1={30} x2={30} y1={20} y2={160} className="dg-line dg-sub" />
      <Line pts={[[30, 30], [330, 160]]} tone="acc" w={3} />
      <rect x={30} y={20} width={150} height={72} className="dg-zone-up" /><rect x={180} y={92} width={150} height={68} className="dg-zone-down" />
      <T x={40} y={40} tone="up">Price falls: profit (at most to $0)</T><T x={326} y={150} anchor="end" tone="down">Price rises: loss has no cap</T>
      <T x={330} y={86} anchor="end" tone="sub">Sold at</T>
    </Frame>
  ),
  tlh: () => (
    <Frame label="Timeline showing a 30 day window before and after a sale">
      <rect x={30} y={70} width={300} height={36} rx={6} className="dg-zone-down" />
      <line x1={180} x2={180} y1={50} y2={126} className="dg-line dg-acc" strokeWidth={3} />
      <T x={180} y={44} anchor="middle" tone="acc">Sell at a loss</T>
      <T x={104} y={92} anchor="middle" tone="down">30 days before</T><T x={256} y={92} anchor="middle" tone="down">30 days after</T>
      <T x={180} y={148} anchor="middle" tone="sub">Same stock bought inside this window</T><T x={180} y={164} anchor="middle" tone="sub">= wash sale (loss disallowed)</T>
    </Frame>
  ),
  vwap: () => (
    <Frame label="Intraday price above and then pulling back to VWAP">
      <Line pts={[[20, 120], [60, 100], [100, 84], [140, 96], [180, 70], [220, 80], [260, 54], [300, 62], [340, 40]]} tone="txt" />
      <Line pts={[[20, 120], [100, 104], [180, 92], [260, 78], [340, 66]]} tone="acc" w={3} />
      <T x={24} y={24} tone="txt">Price</T><T x={24} y={42} tone="acc">VWAP (volume-weighted average)</T><T x={340} y={166} anchor="end" tone="sub">Above VWAP: buyers lead</T>
    </Frame>
  ),
  relvol: () => (
    <Frame label="Normal volume bars next to a much taller bar for today">
      {[1, 1.2, 0.9, 1.1, 1, 1.3, 1].map((v, i) => <rect key={i} x={30 + i * 38} y={150 - v * 22} width={24} height={v * 22} className="dg-fill-mute" />)}
      <rect x={300} y={150 - 66} width={30} height={66} className="dg-fill-up" />
      <H y={128} tone="sub" /><T x={32} y={122} tone="sub">Normal = 1x</T><T x={316} y={78} anchor="middle" tone="up">3x</T><T x={316} y={170} anchor="middle" tone="sub">Today</T>
    </Frame>
  ),
  sr: () => (
    <Frame label="Price bouncing between a support floor and a resistance ceiling">
      <H y={38} tone="down" /><H y={130} tone="up" />
      <Line pts={[[20, 120], [60, 130], [100, 70], [140, 40], [180, 80], [220, 130], [260, 84], [300, 38], [340, 62]]} tone="txt" />
      {[[60, 130], [220, 130], [140, 40], [300, 38]].map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={5} className={i < 2 ? "dg-fill-up" : "dg-fill-down"} />)}
      <T x={336} y={30} anchor="end" tone="down">Resistance (ceiling)</T><T x={336} y={150} anchor="end" tone="up">Support (floor)</T>
    </Frame>
  ),
  candles: () => (
    <Frame label="A green and a red candle with open, close, high and low marked">
      <Candle x={110} open={120} close={64} high={40} low={140} w={36} /><Candle x={250} open={64} close={120} high={40} low={140} w={36} />
      <T x={134} y={44} tone="sub">High</T><T x={134} y={146} tone="sub">Low</T><T x={134} y={66} tone="up">Close</T><T x={134} y={124} tone="up">Open</T>
      <T x={110} y={166} anchor="middle" tone="up">Up candle</T><T x={250} y={166} anchor="middle" tone="down">Down candle</T>
      <T x={274} y={72} tone="down">Open</T><T x={274} y={124} tone="down">Close</T>
    </Frame>
  ),
  gap: () => (
    <Frame label="A candle closing, then the next day opening far higher">
      <Candle x={70} open={120} close={92} high={80} low={130} w={20} />
      <H y={92} x1={70} x2={190} tone="sub" />
      <Candle x={190} open={60} close={44} high={34} low={66} w={20} /><Candle x={240} open={44} close={36} high={28} low={52} w={20} />
      <Arrow from={[190, 90]} to={[190, 64]} /><T x={204} y={84} tone="acc">Gap up</T><T x={70} y={152} anchor="middle" tone="sub">Yesterday's close</T>
      <T x={330} y={166} anchor="end" tone="sub">News + volume: may continue. No news: often fills.</T>
    </Frame>
  ),
  pullback: () => (
    <Frame label="An uptrend with a short pullback and an entry where it turns up">
      <Line pts={[[20, 140], [70, 110], [110, 120], [150, 84], [190, 100], [220, 74], [260, 90], [300, 56], [340, 40]]} tone="txt" />
      <Line pts={[[20, 150], [340, 60]]} tone="acc" dash />
      <circle cx={260} cy={90} r={6} className="dg-fill-up" /><T x={268} y={112} tone="up">Entry: turns up</T>
      <H y={126} x1={236} x2={330} tone="down" /><T x={330} y={142} anchor="end" tone="down">Stop under the dip</T>
    </Frame>
  ),
  breakdown: () => (
    <Frame label="Price breaking below support with entry, stop and target marked">
      <H y={80} tone="sub" />
      <Line pts={[[20, 50], [60, 76], [100, 58], [140, 80], [180, 62], [210, 84], [240, 108], [280, 124], [320, 140]]} tone="txt" />
      <T x={26} y={72} tone="sub">Support</T><circle cx={226} cy={96} r={6} className="dg-fill-down" /><T x={236} y={92} tone="down">Short entry</T>
      <H y={64} x1={200} x2={330} tone="up" dash /><T x={330} y={58} anchor="end" tone="up">Stop above the broken level</T>
      <H y={152} x1={240} x2={340} tone="acc" dash /><T x={340} y={168} anchor="end" tone="acc">Target: next support</T>
    </Frame>
  ),
  swingtrend: () => (
    <Frame label="A rising staircase over several days with a trailing stop">
      <Line pts={[[30, 140], [80, 112], [110, 122], [170, 84], [200, 94], [260, 58], [290, 66], [340, 32]]} tone="txt" />
      <Line pts={[[30, 150], [110, 132], [200, 104], [290, 76], [340, 62]]} tone="down" dash />
      {[0, 1, 2, 3, 4].map((i) => <T key={i} x={50 + i * 66} y={174} anchor="middle" tone="sub">Day {i + 1}</T>)}
      <T x={30} y={24} tone="txt">Higher highs, higher lows</T><T x={340} y={96} anchor="end" tone="down">Stop trails the swing lows</T>
    </Frame>
  ),
  sizing: () => (
    <Frame label="Account times risk percent divided by risk per share gives the share count">
      <Box x={14} y={50} w={90} h={64} tone="acc" /><T x={59} y={78} anchor="middle" tone="txt">$20,000</T><T x={59} y={98} anchor="middle" tone="sub">account × 0.5%</T>
      <T x={112} y={88} anchor="middle" tone="txt">=</T>
      <Box x={122} y={50} w={74} h={64} tone="down" /><T x={159} y={78} anchor="middle" tone="down">$100</T><T x={159} y={98} anchor="middle" tone="sub">risk at stop</T>
      <T x={206} y={88} anchor="middle" tone="txt">÷</T>
      <Box x={216} y={50} w={62} h={64} tone="mute" /><T x={247} y={78} anchor="middle" tone="txt">$1</T><T x={247} y={98} anchor="middle" tone="sub">entry − stop</T>
      <T x={286} y={88} anchor="middle" tone="txt">=</T>
      <Box x={296} y={50} w={52} h={64} tone="up" /><T x={322} y={78} anchor="middle" tone="up">100</T><T x={322} y={98} anchor="middle" tone="sub">shares</T>
      <T x={180} y={150} anchor="middle" tone="sub">Capped by the cash in the account</T>
    </Frame>
  ),
  stop: () => (
    <Frame label="Price near support with a stop placed just beyond the noise">
      <Line pts={[[20, 90], [60, 70], [100, 98], [140, 76], [180, 100], [220, 70], [260, 54], [300, 44], [340, 34]]} tone="txt" />
      <H y={104} tone="sub" /><T x={26} y={118} tone="sub">Support</T>
      <H y={128} tone="down" dash={false} /><T x={26} y={146} tone="down">Stop: below support and outside normal noise</T>
      <circle cx={180} cy={100} r={5} className="dg-fill-up" /><T x={190} y={92} tone="up">Entry</T>
    </Frame>
  ),
  rr: () => (
    <Frame label="A short red risk bar next to a bar twice as long for the reward">
      <Box x={30} y={54} w={80} h={36} tone="down" /><T x={70} y={77} anchor="middle" tone="down">Risk $1</T>
      <Box x={30} y={104} w={160} h={36} tone="up" /><T x={110} y={127} anchor="middle" tone="up">Reward $2</T>
      <T x={206} y={96} tone="txt">2:1</T><T x={206} y={116} tone="sub">break-even win</T><T x={206} y={132} tone="sub">rate = 1 ÷ 3 = 33%</T>
    </Frame>
  ),
  dayloss: () => (
    <Frame label="A gauge showing the daily loss limit being reached">
      <rect x={30} y={70} width={300} height={34} rx={17} className="dg-box dg-bx-mute" />
      <rect x={30} y={70} width={212} height={34} rx={17} className="dg-fill-down" />
      <line x1={330} x2={330} y1={56} y2={118} className="dg-line dg-acc" strokeWidth={3} />
      <T x={30} y={58} tone="sub">$0</T><T x={330} y={50} anchor="end" tone="acc">Limit reached: stop for the day</T>
      <T x={180} y={146} anchor="middle" tone="sub">Decide the limit before the open, not after a loss</T>
    </Frame>
  ),
  squeeze: () => (
    <Frame label="A price spiking upward as short sellers are forced to buy back">
      <Line pts={[[20, 140], [80, 134], [140, 128], [190, 112], [226, 80], [260, 44], [290, 24], [310, 30], [340, 70]]} tone="up" w={3} />
      <T x={20} y={170} tone="sub">Shorts forced to cover (buy) → price rises further</T>
      <T x={290} y={18} anchor="middle" tone="down">Then it collapses</T>
    </Frame>
  ),
  borrow: () => (
    <Frame label="Shares lent from an owner through the broker to the short seller">
      <Box x={14} y={56} w={92} h={52} tone="mute" /><T x={60} y={86} anchor="middle" tone="txt">Share owner</T>
      <Box x={134} y={56} w={92} h={52} tone="acc" /><T x={180} y={86} anchor="middle" tone="txt">Broker</T>
      <Box x={254} y={56} w={92} h={52} tone="down" /><T x={300} y={86} anchor="middle" tone="down">You (short)</T>
      <Arrow from={[106, 82]} to={[134, 82]} /><Arrow from={[226, 82]} to={[254, 82]} />
      <T x={180} y={134} anchor="middle" tone="sub">You pay a borrow fee, and the shares can be recalled</T>
    </Frame>
  ),
  failedbreak: () => (
    <Frame label="Price breaking above resistance then falling back below it">
      <H y={66} tone="sub" /><T x={26} y={58} tone="sub">Resistance</T>
      <Line pts={[[20, 110], [60, 88], [100, 70], [140, 64], [170, 50], [200, 70], [230, 94], [270, 118], [320, 136]]} tone="txt" />
      <circle cx={170} cy={50} r={5} className="dg-fill-up" /><T x={162} y={44} anchor="end" tone="up">Breakout</T>
      <circle cx={214} cy={82} r={6} className="dg-fill-down" /><T x={224} y={78} tone="down">Short entry: back under</T>
      <H y={46} x1={190} x2={330} tone="up" dash /><T x={330} y={38} anchor="end" tone="up">Stop above the failed high</T>
    </Frame>
  ),
  termgain: () => (
    <Frame label="A twelve month bar split into short term and long term">
      <Box x={30} y={66} w={190} h={44} tone="down" /><T x={125} y={92} anchor="middle" tone="down">Up to 1 year: short-term</T>
      <Box x={220} y={66} w={110} h={44} tone="up" /><T x={275} y={92} anchor="middle" tone="up">Over 1 yr: long-term</T>
      <T x={125} y={130} anchor="middle" tone="sub">Taxed as ordinary income</T><T x={275} y={130} anchor="middle" tone="sub">Lower federal rates</T>
      <T x={30} y={58} tone="sub">Buy</T><T x={220} y={58} anchor="middle" tone="sub">1 year</T>
    </Frame>
  ),
  daytax: () => (
    <Frame label="Gains minus losses give the net amount taxed">
      <Box x={20} y={56} w={92} h={56} tone="up" /><T x={66} y={82} anchor="middle" tone="up">+$4,000</T><T x={66} y={100} anchor="middle" tone="sub">winners</T>
      <T x={122} y={88} anchor="middle" tone="txt">−</T>
      <Box x={132} y={56} w={92} h={56} tone="down" /><T x={178} y={82} anchor="middle" tone="down">$1,500</T><T x={178} y={100} anchor="middle" tone="sub">losers</T>
      <T x={234} y={88} anchor="middle" tone="txt">=</T>
      <Box x={244} y={56} w={96} h={56} tone="acc" /><T x={292} y={82} anchor="middle" tone="txt">$2,500</T><T x={292} y={100} anchor="middle" tone="sub">short-term gain</T>
      <T x={180} y={146} anchor="middle" tone="sub">Your broker reports each sale on Form 1099-B</T>
    </Frame>
  ),
  lots: () => (
    <Frame label="Two purchase lots at different prices and the sale drawing on one">
      <Box x={20} y={50} w={96} h={56} tone="mute" /><T x={68} y={74} anchor="middle" tone="txt">Lot 1</T><T x={68} y={94} anchor="middle" tone="sub">10 @ $20</T>
      <Box x={132} y={50} w={96} h={56} tone="mute" /><T x={180} y={74} anchor="middle" tone="txt">Lot 2</T><T x={180} y={94} anchor="middle" tone="sub">10 @ $30</T>
      <Box x={252} y={50} w={88} h={56} tone="acc" /><T x={296} y={74} anchor="middle" tone="txt">Sell 10</T><T x={296} y={94} anchor="middle" tone="sub">@ $35</T>
      <T x={68} y={132} anchor="middle" tone="up">gain $150</T><T x={180} y={132} anchor="middle" tone="up">gain $50</T>
      <T x={180} y={160} anchor="middle" tone="sub">Which lot you sell decides the gain you report</T>
    </Frame>
  ),
};

export function hasDiagram(id: string): boolean {
  return id in DIAGRAMS;
}

export function LessonDiagram({ id }: { id: string }) {
  const draw = DIAGRAMS[id];
  return draw ? <figure className="diagram-wrap">{draw()}</figure> : null;
}
