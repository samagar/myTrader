import { ChatDock } from "./ChatDock";
import { ChatFocusProvider } from "./ChatFocus";
import { useEffect, useState } from "react";
import { useNewsBadge } from "../lib/useNewsBadge";
import type { LiveState, StatusView } from "../api/types";
import { Learn } from "../pages/Learn";
import { News } from "../pages/News";
import { Strategy } from "../pages/Strategy";
import { Booked } from "../pages/Booked";
import { Portfolio } from "../pages/Portfolio";
import { Settings } from "../pages/Settings";
import { Trade } from "../pages/Trade";
import { useTheme } from "../lib/theme";
import { GuardBar } from "./GuardBar";
import { MarketBar } from "./MarketBar";
import { SymbolPanel } from "./TickerSearch";
import { MoversDrawer } from "./TopMovers";
import { WatchlistModal } from "./WatchlistModal";

const TABS = [
  { id: "trade", label: "Trade" },
  { id: "strategy", label: "Strategy" },
  { id: "learn", label: "Learn" },
  { id: "news", label: "News" },
] as const;
// pages that are not main tabs, reached from the More menu
const MORE = [
  { id: "booked", label: "Booked trades" },
  { id: "portfolio", label: "Portfolio" },
  { id: "settings", label: "Settings" },
] as const;
type TabId = (typeof TABS)[number]["id"] | (typeof MORE)[number]["id"];

function tabFromHash(): TabId {
  const id = window.location.hash.replace(/^#/, "");
  return [...TABS, ...MORE].find((t) => t.id === id)?.id ?? "trade";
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
  if (tab === "strategy") return <Strategy />;
  if (tab === "news") return <News />;
  if (tab === "portfolio") return <Portfolio live={live} />;
  if (tab === "learn") return <Learn />;
  if (tab === "settings") return <Settings live={live} />;
  return <Trade live={live} />;
}

export function AppShell({ live }: { live: LiveState }) {
  const [tab, setTab] = useState<TabId>(tabFromHash);
  const [theme, toggleTheme] = useTheme();
  const [movers, setMovers] = useState(false);
  const [more, setMore] = useState(false);
  const badge = useNewsBadge();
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
  const pill = sourcePill(live.connected, live.status);

  return (
    <ChatFocusProvider>
      {(focus) => (
    <div className="shell">
      <header className="topbar">
        <span className="brand">myTrader</span>
        <div className="topbar-right">
          {live.status?.demo && <span className="pill demo">Demo data</span>}
          <button type="button" className="icon-btn" aria-pressed={movers} onClick={() => setMovers((m) => !m)}>Movers</button>
          <button type="button" className="icon-btn" onClick={() => setWatch(true)}>Watchlist</button>
          <span className="more">
            <button type="button" className="icon-btn" aria-haspopup="menu" aria-expanded={more} onClick={() => setMore((m) => !m)}>More ▾</button>
            {more && (
              <ul className="more-menu" role="menu">
                {MORE.map((m) => <li key={m.id} role="none"><button type="button" role="menuitem" className="more-item" onClick={() => { select(m.id); setMore(false); }}>{m.label}</button></li>)}
              </ul>
            )}
          </span>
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
            {t.id === "news" && (badge.count > 0 || badge.mine) && <span className="tab-badge" aria-label={`${badge.count} new${badge.mine ? ", one of your stocks reports soon" : ""}`}>{badge.count > 0 ? badge.count : "•"}</span>}
          </button>
        ))}
      </nav>
        <GuardBar guard={live.guard} />
      </div>
      <MarketBar />
      <Banners live={live} />
      <div className="with-drawer">
        <div className="main-col"><Page tab={tab} live={live} /></div>
        {movers && <MoversDrawer inPlay={live.in_play} onOpen={setSymbol} onClose={() => setMovers(false)} />}
      </div>
      {watch && <WatchlistModal onClose={() => setWatch(false)} onOpen={setSymbol} />}
      {symbol && <SymbolPanel symbol={symbol} onClose={() => setSymbol(null)} onChange={() => {}} />}
      <ChatDock tab={tab} symbol={focus} />
    </div>
      )}
    </ChatFocusProvider>
  );
}
