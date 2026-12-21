import { ChatDock } from "./ChatDock";
import { ChatFocusProvider } from "./ChatFocus";
import { useEffect, useRef, useState } from "react";
import type { Levels } from "./PriceChart";
import { useNewsBadge } from "../lib/useNewsBadge";
import type { LiveState } from "../api/types";
import { Learn } from "../pages/Learn";
import { News } from "../pages/News";
import { Strategy } from "../pages/Strategy";
import { Trade } from "../pages/Trade";
import { useTheme } from "../lib/theme";
import { AccountsModal } from "./AccountsModal";
import { Clock } from "./Clock";
import { MAX_WINDOWS, TickerWindows, type TickerWindow } from "./TickerWindows";
import { GuardBar } from "./GuardBar";
import { HealthMenu } from "./HealthMenu";
import { MarketBar } from "./MarketBar";
import { MoversDrawer } from "./TopMovers";

const TABS = [
  { id: "trade", label: "Trade" },
  { id: "strategy", label: "Strategy" },
  { id: "learn", label: "Learn" },
  { id: "news", label: "News" },
] as const;
type TabId = (typeof TABS)[number]["id"];

function tabFromHash(): TabId {
  const id = window.location.hash.replace(/^#/, "");
  return TABS.find((t) => t.id === id)?.id ?? "trade";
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

function Page({ tab, live, moversOpen, onMovers, open, onPopOut, popped }: { tab: TabId; live: LiveState; moversOpen: boolean; onMovers: () => void; open: { symbol: string; n: number } | null; onPopOut: (s: string, l?: Levels, swing?: boolean) => void; popped: string[] }) {
  if (tab === "trade") return <Trade live={live} moversOpen={moversOpen} onMovers={onMovers} open={open} onPopOut={onPopOut} popped={popped} />;
  if (tab === "strategy") return <Strategy />;
  if (tab === "news") return <News />;
  if (tab === "learn") return <Learn />;
  return <Trade live={live} moversOpen={moversOpen} onMovers={onMovers} open={open} onPopOut={onPopOut} popped={popped} />;
}

export function AppShell({ live }: { live: LiveState }) {
  const [tab, setTab] = useState<TabId>(tabFromHash);
  const [theme, toggleTheme] = useTheme();
  const [movers, setMovers] = useState(false);
  const [accountsOpen, setAccountsOpen] = useState(false);
  const badge = useNewsBadge();
  const [windows, setWindows] = useState<TickerWindow[]>([]);
  const nextWin = useRef(1);
  const popOut = (symbol: string, levels?: Levels, swing?: boolean) => setWindows((ws) => {
    const n = ws.length;
    if (ws.some((w) => w.symbol === symbol)) return ws.map((w) => (w.symbol === symbol ? { ...w, minimized: false } : w));
    if (n >= MAX_WINDOWS) return ws;
    return [...ws, { id: nextWin.current++, symbol, levels, swing, minimized: false, x: Math.max(8, window.innerWidth - 520 - n * 28), y: 90 + n * 28 }];
  });
  const [open, setOpen] = useState<{ symbol: string; n: number } | null>(null); // a mover picked: Trade shows it in its details

  useEffect(() => {
    const onHash = () => setTab(tabFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const select = (id: TabId) => {
    window.location.hash = id;
    setTab(id);
  };

  return (
    <ChatFocusProvider>
      {(focus) => (
    <div className="shell">
      <header className="topbar">
        <span className="brand">myTrader</span>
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
        <div className="topbar-right">
          <Clock marketOpen={live.status?.market_open} />
          {live.status?.demo && <span className="pill demo">Demo data</span>}
          <button type="button" className="icon-btn theme-btn" onClick={toggleTheme} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} title={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
            {theme === "dark" ? (
              <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><circle cx="12" cy="12" r="4.2" fill="currentColor" /><g stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M12 2.5v2.4M12 19.1v2.4M2.5 12h2.4M19.1 12h2.4M5.3 5.3L7 7M17 17l1.7 1.7M5.3 18.7L7 17M17 7l1.7-1.7" /></g></svg>
            ) : (
              <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5a8.5 8.5 0 1 0 10.7 10.7z" fill="currentColor" /></svg>
            )}
          </button>
          <button type="button" className="icon-btn" aria-haspopup="dialog" aria-expanded={accountsOpen} onClick={() => setAccountsOpen(true)}>Accounts</button>
          <HealthMenu connected={live.connected} status={live.status} />
        </div>
      </header>
      <MarketBar />
      <Banners live={live} />
      <div className="with-drawer">
        <div className="main-col"><Page tab={tab} live={live} moversOpen={movers} onMovers={() => setMovers((m) => !m)} open={open} onPopOut={popOut} popped={windows.map((w) => w.symbol)} /></div>
        {movers && <MoversDrawer inPlay={live.in_play} onOpen={(s) => { setOpen((o) => ({ symbol: s, n: (o?.n ?? 0) + 1 })); if (tab !== "trade") { window.location.hash = "trade"; setTab("trade"); } }} onClose={() => setMovers(false)} />}
      </div>
      {accountsOpen && <AccountsModal onClose={() => setAccountsOpen(false)} />}
      <TickerWindows windows={windows} live={live} onChange={setWindows} onClose={(id) => setWindows((ws) => ws.filter((w) => w.id !== id))} />
      <ChatDock tab={tab} symbol={focus} />
    </div>
      )}
    </ChatFocusProvider>
  );
}
