import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import type { MorningEntry, Signal } from "../api/types";
import { live, stubFetch } from "../test-fixtures";
import { Trade } from "./Trade";

const entry = (symbol: string, over: Partial<MorningEntry> = {}): MorningEntry => ({
  symbol, side: "buy", style: "day", conviction: 70, close: "100.00", change_pct: "2.0", atr_pct: "3.0", two_pct_days: "40",
  support: "95", resistance: "105", as_of: "2026-11-09", news_lean: "neutral", why: ["Closed above the 50-day average"], against: [],
  plan: { entry: "100.00", stop: "97.00", target: "106.00", risk_pct: "3.0", reward_risk: "2", hold: "close the same day" },
  source: "scan", readings: [], news: [], ...over,
});

const names = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG"];
const picks = [
  ...names.map((s, i) => entry(s, { conviction: 90 - i })),
  entry("SHRT", { side: "short", style: "swing", conviction: 60, change_pct: "-3.0" }),
];
const morning = { as_of: "2026-11-09", picks, watchlist: [entry("WATC", { source: "watchlist" })], building: false };

const signal = (over: Partial<Signal> = {}): Signal => ({
  id: 1, day: "2026-11-09", symbol: "CCC", setup: "orb_long", style: "intraday", side: "long",
  entry_low: "142.10", entry_high: "142.60", stop: "141.40", target: "145.45", reward_risk: "2.37",
  shares: 211, risk_usd: "253.2", valid_until: "2026-11-09T15:15:00+00:00", invalidate_price: "143.85",
  warnings: [], reasons: [], score: 86, checklist: [], created_at: "2026-11-09T15:00:00+00:00",
  state: "open", touched_at: null, last_price: null, resolved_at: null, exit_price: null,
  r_multiple: null, paper: true, action: null, opinion_verdict: null, opinion_text: null, ...over,
});

const symbolView = {
  info: { symbol: "AAA", name: "Triple A Corp", price: "100", change_pct: "2.0", previous_close: "98", market_cap: 5e9, pe: null, beta: null, avg_volume: null, high_52w: null, low_52w: null, dividend_yield: null, sector: "Tech", industry: null, type: null, summary: "Triple A makes widgets. It sells them worldwide." },
  technicals: { symbol: "AAA", as_of: "2026-11-09", close: "100", atr_pct: "3", two_pct_days: "40", support: "95", resistance: "105", readings: [{ name: "RSI", value: "62", stance: "bull", note: "Strong" }] },
  analysis: picks[0], news: [], watching: false,
};
const paper = { start_balance: "20000", equity: "20000", cash: "20000", realized: "0", unrealized: "0", open: [], closed: [], stats: { trades: 0, win_rate: null, expectancy_r: null } };

beforeEach(() => {
  vi.stubGlobal("fetch", stubFetch({ "/api/morning": morning, "/api/paper": paper, "/api/accounts": { month: "2026-11-01", accounts: [], calendar: [] }, "/api/markets": [{ symbol: "SPY", name: "S&P 500", price: "500", change_pct: "0.4" }], "/api/symbol/AAA": symbolView, "/api/settings": { signals: { risk_per_trade_pct: "0.5", paper_mode: true } } }).fn);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const top = () => screen.findByRole("list", { name: "Top contenders" });

describe("contenders", () => {
  test("the top five come first, the rest after", async () => {
    render(<Trade live={live()} />);
    const t = await top();
    expect(within(t).getAllByRole("button")).toHaveLength(5);
    expect(within(t).getByText("AAA")).toBeInTheDocument();
    const rest = screen.getByRole("list", { name: "Other ideas" });
    expect(within(rest).getByText("SHRT")).toBeInTheDocument();
  });

  test("pills show the arrow and type", async () => {
    render(<Trade live={live()} />);
    await top();
    const rest = screen.getByRole("list", { name: "Other ideas" });
    expect(within(rest).getByRole("button", { name: /SHRT short swing/ })).toBeInTheDocument();
  });

  test("filters narrow the list", async () => {
    render(<Trade live={live()} />);
    await top();
    fireEvent.click(screen.getByRole("button", { name: "Short" }));
    const t = screen.getByRole("list", { name: "Top contenders" });
    expect(within(t).getAllByRole("button")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Watchlist" }));
    expect(within(screen.getByRole("list", { name: "Top contenders" })).getByText("WATC")).toBeInTheDocument();
  });

  test("a live signal puts the Trade now tag on that idea", async () => {
    render(<Trade live={live({ signals: [signal()] })} />);
    const t = await top();
    expect(within(t).getByRole("button", { name: /CCC buy day, Trade now/ })).toBeInTheDocument();
    expect(within(t).getAllByText("Trade now")).toHaveLength(1);
  });

  test("an idea without the tag is still listed", async () => {
    render(<Trade live={live({ signals: [] })} />);
    const t = await top();
    expect(within(t).queryByText("Trade now")).toBeNull();
    expect(within(t).getByText("AAA")).toBeInTheDocument();
  });

  test("clicking a pill opens the details with levels and collapsed technicals", async () => {
    render(<Trade live={live()} />);
    const t = await top();
    fireEvent.click(within(t).getByRole("button", { name: /AAA buy day/ }));
    const modal = await screen.findByRole("dialog", { name: "AAA details" });
    expect(await within(modal).findByText("Technicals")).toBeInTheDocument();
    expect(within(modal).getByText("$97.00")).toBeInTheDocument();
    expect(within(modal).getByRole("button", { name: "Practice" })).toBeInTheDocument();
    const size = await within(modal).findByRole("group", { name: "Shares to trade" });
    expect(size).toHaveTextContent("Practice"); // 0.5% of $20,000 is $100 over a $3 stop: 33 shares
    expect(size).toHaveTextContent("Buy about 33 shares");
    expect(within(modal).getByRole("button", { name: "Run live check" })).toBeInTheDocument();
    expect(modal.querySelector("details")?.open).toBe(false);
  });
});

describe("page", () => {
  test("the page is Play Trade and has no Consider for trading heading", () => {
    render(<Trade live={live()} />);
    expect(screen.getByRole("heading", { name: "Play Trade" })).toBeInTheDocument();
    expect(screen.queryByText("Consider for trading")).toBeNull();
    expect(screen.queryByRole("region", { name: "Trades booked" })).toBeNull();
  });

  test("the live check button sits in the header and its analysis shows below", async () => {
    const calls = stubFetch({ "/api/morning": morning, "/api/paper": paper, "/api/symbol/AAA": symbolView, "/api/symbol/AAA/live": { state: "closed", message: "The market is closed." } });
    vi.stubGlobal("fetch", calls.fn);
    render(<Trade live={live()} />);
    const t = await top();
    fireEvent.click(within(t).getByRole("button", { name: /AAA buy day/ }));
    const modal = await screen.findByRole("dialog", { name: "AAA details" });
    fireEvent.click(await within(modal).findByRole("button", { name: "Run live check" }));
    expect(await within(modal).findByText("The market is closed.")).toBeInTheDocument();
  });

  test("Ask Sonnet is a chat icon that opens a popup", async () => {
    render(<Trade live={live()} />);
    const t = await top();
    fireEvent.click(within(t).getByRole("button", { name: /AAA buy day/ }));
    const modal = await screen.findByRole("dialog", { name: "AAA details" });
    expect(within(modal).queryByRole("log")).toBeNull();
    fireEvent.click(await within(modal).findByRole("button", { name: "Ask Sonnet about AAA" }));
    expect(within(modal).getByRole("region", { name: "Ask Sonnet about AAA" })).toBeInTheDocument();
  });
});
