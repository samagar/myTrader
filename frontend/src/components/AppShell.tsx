import { useEffect, useState } from "react";
import type { LiveState, StatusView } from "../api/types";
import { Learn } from "../pages/Learn";
import { Booked } from "../pages/Booked";
import { Portfolio } from "../pages/Portfolio";
import { Settings } from "../pages/Settings";
import { Trade } from "../pages/Trade";
import { useTheme } from "../lib/theme";
import { GuardBar } from "./GuardBar";
import { MarketBar } from "./MarketBar";
import { NewsDrawer } from "./NewsDrawer";
import { SymbolPanel } from "./TickerSearch";
import { MoversDrawer } from "./TopMovers";
import { WatchlistModal } from "./WatchlistModal";

const TABS = [
  { id: "trade", label: "Play Trade" },
  { id: "booked", label: "Booked trades" },
  { id: "portfolio", label: "Portfolio" },
  { id: "learn", label: "Learn" },
  { id: "settings", label: "Settings" },
] as const;
type TabId = (typeof TABS)[number]["id"];

function tabFromHash(): TabId {
  const id = window.location.hash.replace(/^#/, "");
  return TABS.find((t) => t.id === id)?.id ?? "trade";
}

type Tone = "ok" | "warn" | "bad";

function sourcePill(connected: boolean, status: StatusView | null): { text: string; tone: Tone } {
  if (!connected) return { text: "Offline", tone: "bad" };
  if (!status) return { text: "Waiting for data", tone: "warn" };
  const states = Object.values(status.sources);
  if (states.some((s) => s.state === "reauth")) return { text: "Robinhood needs reconnecting", tone: "bad" };
  const down = states.filter((s) => s.state === "down").length;
  if (down > 0) return { text: `${down} ${down === 1 ? "source" : "sources"} down`, tone: "warn" };
  if (states.length === 0) return { text: "Waiting for data", tone: "warn" };
  return { text: "All sources live", tone: "ok" };
}

function Banners({ live }: { live: LiveState }) {
  const { connected, portfolio, status } = live;
  const reauth =
    connected && status && (status.robinhood_paused || status.sources.robinhood?.state === "reauth");
  const stale = !connected || portfolio?.is_stale === true;
  return (
    <>
      {reauth && status && (
        <div className="banner reauth" role="alert">
          <strong>Reconnect Robinhood.</strong> The session has expired, so account numbers are paused. Run{" "}
          <code>{status.reconnect_command}</code> in a terminal, then check back here.
        </div>
      )}
      {stale && (
        <div className="banner" role="status">
          <strong>{connected ? "Data is out of date." : "Connection lost."}</strong>{" "}
          {connected
            ? "Portfolio numbers have not refreshed recently."
            : "Showing the last numbers received, which may be out of date. Retrying."}
        </div>
      )}
    </>
  );
}

function Page({ tab, live }: { tab: TabId; live: LiveState }) {
  if (tab === "trade") return <Trade live={live} />;
  if (tab === "booked") return <Booked live={live} />;
  if (tab === "portfolio") return <Portfolio live={live} />;
  if (tab === "learn") return <Learn />;
  if (tab === "settings") return <Settings live={live} />;
  return <Trade live={live} />;
}

/** A collapsed drawer: a thin strip that expands on click. */
function Strip({ label, onOpen }: { label: string; onOpen: () => void }) {
  return <button type="button" className="drawer-strip" onClick={onOpen} aria-label={`Open ${label}`}><span>{label}</span></button>;
}

export function AppShell({ live }: { live: LiveState }) {
  const [tab, setTab] = useState<TabId>(tabFromHash);
  const [theme, toggleTheme] = useTheme();
  const [news, setNews] = useState(() => window.innerWidth >= 1200);
  const [movers, setMovers] = useState(() => window.innerWidth >= 1500);
  const [watch, setWatch] = useState(false);
  const [symbol, setSymbol] = useState<string | null>(null);

  useEffect(() => {
    const onHash = () => setTab(tabFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const select = (id: TabId) => {
    window.location.hash = id;
    setTab(id);
  };
  const toggle = (which: "news" | "movers") => {
    const narrow = window.innerWidth < 1200; // drawers overlay the page here, so keep one open at a time
    if (which === "news") { setNews((n) => !n); if (narrow) setMovers(false); }
    else { setMovers((m) => !m); if (narrow) setNews(false); }
  };
  const pill = sourcePill(live.connected, live.status);

  return (
    <div className="shell">
      <header className="topbar">
        <span className="brand">myTrader</span>
        <div className="topbar-right">
          {live.status?.demo && <span className="pill demo">Demo data</span>}
          <button type="button" className="icon-btn" aria-pressed={movers} onClick={() => toggle("movers")}>Movers</button>
          <button type="button" className="icon-btn" aria-pressed={news} onClick={() => toggle("news")}>News</button>
          <button type="button" className="icon-btn" onClick={() => setWatch(true)}>Watchlist</button>
          <button type="button" className="icon-btn" onClick={toggleTheme} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
            {theme === "dark" ? "Light" : "Dark"}
          </button>
          <span className="pill" data-tone={pill.tone} data-testid="source-pill">
            <span className="dot" aria-hidden="true" />
            {pill.text}
          </span>
        </div>
      </header>
      <div className="tabbar">
      <nav className="tabs" aria-label="Main">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            className="tab"
            aria-current={tab === t.id ? "page" : undefined}
            onClick={() => select(t.id)}
          >
            {t.label}
          </button>
        ))}
      </nav>
        <GuardBar guard={live.guard} />
      </div>
      <MarketBar />
      <Banners live={live} />
      <div className="with-drawer">
        <div className="main-col"><Page tab={tab} live={live} /></div>
        {movers ? <MoversDrawer inPlay={live.in_play} onOpen={setSymbol} onClose={() => setMovers(false)} /> : <Strip label="Movers" onOpen={() => toggle("movers")} />}
        {news ? <NewsDrawer onClose={() => setNews(false)} /> : <Strip label="News" onOpen={() => toggle("news")} />}
      </div>
      {watch && <WatchlistModal onClose={() => setWatch(false)} onOpen={setSymbol} />}
      {symbol && <SymbolPanel symbol={symbol} onClose={() => setSymbol(null)} onChange={() => {}} />}
    </div>
  );
}
