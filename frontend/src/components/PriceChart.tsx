/** A live chart for one symbol, from TradingView's free embed. It loads in a frame and only
 *  the ticker is sent to it; nothing else from the app. */
export function PriceChart({ symbol }: { symbol: string }) {
  const theme = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  const src = `https://s.tradingview.com/widgetembed/?symbol=${encodeURIComponent(symbol)}&interval=15&theme=${theme}&style=1&hide_side_toolbar=1&allow_symbol_change=0&withdateranges=1&saveimage=0&hideideas=1&locale=en`;
  return (
    <div className="price-chart">
      <iframe key={`${symbol}${theme}`} title={`${symbol} chart`} src={src} loading="lazy" referrerPolicy="no-referrer" />
    </div>
  );
}
