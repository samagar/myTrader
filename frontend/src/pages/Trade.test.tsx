import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import type { MorningEntry, Signal } from "../api/types";
import { live, stubFetch } from "../test-fixtures";
import { Trade, groupClosed } from "./Trade";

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

const hoursAgo = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();
const row = (id: number, symbol: string, over: Record<string, unknown> = {}) => ({
  id, symbol, side: "long", style: "day", source: "morning", setup: "trend", qty: 10, entry: "50.00", stop: "48.00", target: "54.00", risk_usd: "20.00",
  opened_at: hoursAgo(30), state: "open", exit_price: null, closed_at: null, pnl: "12.00", r_multiple: null, price: "51.20", ...over,
});
const account = {
  start_balance: "20000", equity: "19500.00", cash: "15000.00", realized: "-163.00", unrealized: "12.00",
  open: [row(1, "OPEN1")],
  closed: [row(2, "LOSS1", { side: "short", state: "stop", pnl: "-163.00", r_multiple: "-1.00", exit_price: "50.70", opened_at: hoursAgo(5), closed_at: hoursAgo(4) })],
  stats: { trades: 8, win_rate: "0.375", expectancy_r: "-0.20" },
};
const autopilot = {
  enabled: true, unavailable: null, account,
  days: [{ day: "2026-11-16", status: "executed", summary: "s", note: "", plan: { trades: [], closes: [] },
    results: [{ action: "open", symbol: "LOSS1", ok: true, trade_id: 2, qty: 10, entry: "50.00", note: "Broke the range the wrong way after a gap down." }], created_at: "", executed_at: null }],
};

beforeEach(() => {
  vi.stubGlobal("fetch", stubFetch({
    "/api/morning": morning, "/api/paper": paper, "/api/autopilot": autopilot, "/api/longterm": { as_of: "x", stocks: [], etfs: [], screened: 0, note: "" },
    "/api/markets": [{ symbol: "SPY", name: "S&P 500", price: "500", change_pct: "0.4" }], "/api/symbol/AAA": symbolView,
    "/api/symbol/OPEN1": { ...symbolView, info: { ...symbolView.info, symbol: "OPEN1" }, analysis: null },
    "/api/symbol/LOSS1": { ...symbolView, info: { ...symbolView.info, symbol: "LOSS1" }, analysis: null },
    "/api/settings": { signals: { risk_per_trade_pct: "0.5", paper_mode: true } },
  }).fn);
});
afterEach(() => {
  vi.unstubAllGlobals();
});


describe("Auto practice", () => {
  test("shows Autopilot's numbers, the open trade, and closed trades grouped by day with how they ended", async () => {
    render(<Trade live={live()} />);
    expect(await screen.findByText("$19,500.00")).toBeInTheDocument();
    expect(screen.getByText("38%")).toBeInTheDocument();
    const list = screen.getByRole("region", { name: "Trades" });
    expect(within(list).getByText("Open now")).toBeInTheDocument();
    expect(within(list).getByText("OPEN1")).toBeInTheDocument();
    expect(within(list).getByText(/Stopped out/)).toBeInTheDocument();
  });

  test("picking a closed trade shows its facts and Sonnet's reason beside the chart", async () => {
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: /LOSS1/ }));
    const facts = await screen.findByRole("region", { name: "Facts" });
    expect(facts).toHaveTextContent("Broke the range the wrong way after a gap down.");
    expect(facts).toHaveTextContent("$50.70");
    expect(await screen.findByLabelText("LOSS1 details")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull(); // the details sit in the page, not a pop-up
  });

  test("the Side and Type filters narrow the trades", async () => {
    render(<Trade live={live()} />);
    await screen.findByText("OPEN1");
    fireEvent.click(screen.getByRole("button", { name: "Side" }));
    fireEvent.click(screen.getByRole("option", { name: "Short" }).querySelector("button")!);
    const list = screen.getByRole("region", { name: "Trades" });
    expect(within(list).queryByText("OPEN1")).toBeNull();
    expect(within(list).getByText("LOSS1")).toBeInTheDocument();
  });
});

describe("Selling and resetting the practice account", () => {
  const routes = () => {
    const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
    return stubFetch({
      "/api/morning": morning, "/api/paper": paper, "/api/autopilot": autopilot, "/api/longterm": { as_of: "x", stocks: [], etfs: [], screened: 0, note: "" },
      "/api/markets": [], "/api/watchlist": [], "/api/paper/1/close": () => json({ ...paper, open: [] }), "/api/paper/reset": () => json({ ...paper, open: [] }),
      "/api/symbol/OPEN1": symbolView, "/api/chart/OPEN1": { symbol: "OPEN1", span: "1D", candles: [] },
    });
  };

  test("Manual practice has a Sell button on every open trade, which asks first and is marked as your override", async () => {
    const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
    const f = stubFetch({
      "/api/morning": morning, "/api/paper": { ...paper, open: [row(1, "OPEN1"), row(3, "OPEN2")] }, "/api/autopilot": autopilot, "/api/longterm": { as_of: "x", stocks: [], etfs: [], screened: 0, note: "" },
      "/api/markets": [], "/api/watchlist": [], "/api/paper/1/close": () => json(paper),
      "/api/symbol/OPEN1": symbolView, "/api/chart/OPEN1": { symbol: "OPEN1", span: "1D", candles: [] }, "/api/symbol/OPEN2": symbolView, "/api/chart/OPEN2": { symbol: "OPEN2", span: "1D", candles: [] },
    });
    vi.stubGlobal("fetch", f.fn);
    const ask = vi.spyOn(window, "confirm");
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Manual practice" }));
    expect(await screen.findAllByRole("button", { name: /^Sell / })).toHaveLength(2);
    ask.mockReturnValueOnce(false);
    fireEvent.click(screen.getByRole("button", { name: "Sell OPEN1" }));
    expect(f.calls.some((c) => c.url === "/api/paper/1/close")).toBe(false); // it asked, and you said no
    expect(ask.mock.calls[0][0]).toMatch(/override/);
    ask.mockReturnValueOnce(true);
    fireEvent.click(screen.getByRole("button", { name: "Sell OPEN1" }));
    await vi.waitFor(() => expect(f.calls.some((c) => c.url === "/api/paper/1/close" && c.init?.method === "POST")).toBe(true));
    expect(await screen.findByText(/Sold OPEN1. It is marked as your override/)).toBeInTheDocument();
    ask.mockRestore();
  });

  test("Reset account sells everything and resets, after asking, and says it is your override", async () => {
    const f = routes();
    vi.stubGlobal("fetch", f.fn);
    const ask = vi.spyOn(window, "confirm");
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Manual practice" }));
    ask.mockReturnValueOnce(false);
    fireEvent.click(screen.getByRole("button", { name: "Reset account" }));
    expect(f.calls.some((c) => c.url === "/api/paper/reset")).toBe(false); // cancelled
    expect(ask.mock.calls[0][0]).toMatch(/Sell every open practice trade.*override/);
    ask.mockReturnValueOnce(true);
    fireEvent.click(screen.getByRole("button", { name: "Reset account" }));
    await vi.waitFor(() => expect(f.calls.some((c) => c.url === "/api/paper/reset" && c.init?.method === "POST")).toBe(true));
    expect(await screen.findByText(/back to \$20,000/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reset account" })).not.toBeNull();
    ask.mockRestore();
  });

  test("Auto practice has no Reset or Sell: Autopilot manages its own account", async () => {
    vi.stubGlobal("fetch", routes().fn);
    render(<Trade live={live()} />);
    await screen.findByText("OPEN1");
    expect(screen.queryByRole("button", { name: "Reset account" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Sell / })).toBeNull();
  });
});

describe("Manual practice and suggestions", () => {
  test("Suggestions lists the top five ideas, and Buy and Sell narrow them", async () => {
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Manual practice" }));
    fireEvent.click(screen.getByRole("button", { name: "Suggestions" }));
    const list = await screen.findByRole("region", { name: "Suggestions" });
    await within(list).findByText("AAA");
    expect(within(list).getByText("EEE")).toBeInTheDocument();
    expect(within(list).queryByText("FFF")).toBeNull(); // only the top five
    fireEvent.click(within(list).getByRole("button", { name: "Sell" }));
    expect(within(list).getByText("SHRT")).toBeInTheDocument();
    expect(within(list).queryByText("AAA")).toBeNull();
  });

  test("picking an idea opens the details in the page with levels and the live check", async () => {
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Manual practice" }));
    fireEvent.click(screen.getByRole("button", { name: "Suggestions" }));
    fireEvent.click(await screen.findByRole("button", { name: /AAA/ }));
    const pane = await screen.findByLabelText("AAA details");
    expect(await within(pane).findByText("Technicals")).toBeInTheDocument();
    expect(within(pane).getByRole("button", { name: "Place practice order" })).toBeInTheDocument();
    expect(within(pane).getByRole("button", { name: "Run live check" })).toBeInTheDocument();
    expect(within(pane).queryByRole("button", { name: "Close" })).toBeNull();
  });

  test("the practice order asks for your share count, suggests one, and sends what you typed", async () => {
    const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
    const f = stubFetch({
      "/api/morning": morning, "/api/paper": paper, "/api/autopilot": autopilot, "/api/longterm": { as_of: "x", stocks: [], etfs: [], screened: 0, note: "" },
      "/api/markets": [], "/api/symbol/AAA": symbolView, "/api/watchlist": [], "/api/chart/AAA": { symbol: "AAA", span: "1D", candles: [] },
      "/api/settings": { signals: { risk_per_trade_pct: "0.5", paper_mode: true } },
      "/api/paper/trade": (init?: RequestInit) => json({ ...paper, open: [row(9, "AAA", { qty: JSON.parse(String(init?.body)).qty })] }),
    });
    vi.stubGlobal("fetch", f.fn);
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Manual practice" }));
    fireEvent.click(screen.getByRole("button", { name: "Suggestions" }));
    fireEvent.click(await screen.findByRole("button", { name: /AAA/ }));
    const input = await screen.findByLabelText("Shares");
    await screen.findByText(/Suggested 33/); // 0.5% of $20,000 over a $3 stop
    expect(input).toHaveValue(33);
    fireEvent.change(input, { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Place practice order" }));
    await screen.findByText(/Filled 12 shares/);
    const post = f.calls.find((c) => c.url === "/api/paper/trade");
    expect(JSON.parse(String(post?.init?.body)).qty).toBe(12);
  });

  test("a share count that is not a whole number cannot be sent", async () => {
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Manual practice" }));
    fireEvent.click(screen.getByRole("button", { name: "Suggestions" }));
    fireEvent.click(await screen.findByRole("button", { name: /AAA/ }));
    const input = await screen.findByLabelText("Shares");
    fireEvent.change(input, { target: { value: "2.5" } });
    expect(screen.getByRole("button", { name: "Place practice order" })).toBeDisabled();
  });

  test("a live signal tags the idea as passing the Trade now rules", async () => {
    render(<Trade live={live({ signals: [signal()] })} />);
    fireEvent.click(await screen.findByRole("button", { name: "Manual practice" }));
    fireEvent.click(screen.getByRole("button", { name: "Suggestions" }));
    expect(await screen.findByText(/Passed Trade now rules/)).toBeInTheDocument();
  });
});

const group = (equity: string, count: number) => ({ count, equity, day_change: "10", day_pct: "0.1", realized: "0", unrealized: "10" });
const acctView = {
  month: "2026-11-01",
  accounts: [
    { id: "••4821", kind: "regular", name: "IRA", equity: "50000", day_change: "10", day_pct: "0.1", realized: "0", unrealized: "10" },
    { id: "••9999", kind: "day", name: "Joint", equity: "20000", day_change: "5", day_pct: "0.1", realized: "20", unrealized: "5" },
  ],
  all: group("70000", 2), day: group("20000", 1), regular: group("50000", 1), calendar: [], month_gain: null, month_gain_pct: null,
};
const realView = {
  available: true, error: null,
  trades: [{ id: "t1", account: "••9999", symbol: "CLSD", side: "long", qty: "10", entry: "10.00", exit: "12.00", pnl: "20.00", pnl_pct: "20.00", closed_at: new Date().toISOString() }],
};

describe("Real accounts panes", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.stubGlobal("fetch", stubFetch({
      "/api/morning": morning, "/api/paper": paper, "/api/autopilot": autopilot, "/api/longterm": { as_of: "x", stocks: [], etfs: [], screened: 0, note: "" },
      "/api/markets": [], "/api/watchlist": [], "/api/accounts": acctView, "/api/real/trades": realView, "/api/symbol/NVDA": symbolView, "/api/chart/NVDA": { symbol: "NVDA", span: "1D", candles: [] },
      "/api/symbol/CLSD": symbolView, "/api/chart/CLSD": { symbol: "CLSD", span: "1D", candles: [] },
    }).fn);
  });

  test("Trades and Holdings sit beside Performance, Calendar and Tax-loss; the tiles come from the accounts shown", async () => {
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Real accounts" }));
    const panes = screen.getByRole("group", { name: "List" });
    expect(within(panes).getAllByRole("button").map((b) => b.textContent)).toEqual(["Trades", "Holdings", "Performance", "Calendar", "Tax-loss"]);
    expect(await screen.findByText("1 account")).toBeInTheDocument(); // your Day account only, by default
  });

  test("closed real trades show with a Closed status, and the Status filter hides them", async () => {
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Real accounts" }));
    const list = await screen.findByRole("region", { name: "Trades" });
    expect(await within(list).findByText("CLSD")).toBeInTheDocument();
    expect(within(list).getByText("Closed")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Status" }));
    fireEvent.click(screen.getByRole("option", { name: "Open" }).querySelector("button")!);
    expect(within(screen.getByRole("region", { name: "Trades" })).queryByText("CLSD")).not.toBeInTheDocument();
  });

  test("the accounts shown default to your Day accounts, and the picker adds others and remembers the choice", async () => {
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Real accounts" }));
    fireEvent.click(screen.getByRole("button", { name: "Holdings" }));
    const list = await screen.findByRole("region", { name: "Holdings" });
    expect(await within(list).findByText("No holdings in these accounts.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Accounts" }));
    fireEvent.click(screen.getByRole("checkbox", { name: /IRA/ }));
    expect(await within(screen.getByRole("region", { name: "Holdings" })).findByText("NVDA")).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem("mytrader.realAccounts") ?? "[]").sort()).toEqual(["••4821", "••9999"]);
  });

  test("a holding's facts include the account it sits in", async () => {
    localStorage.setItem("mytrader.realAccounts", JSON.stringify(["••4821"]));
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Real accounts" }));
    const facts = await screen.findByRole("region", { name: "Facts" });
    expect(facts).toHaveTextContent("IRA");
    expect(screen.getByRole("region", { name: "Your position" })).toHaveTextContent("IRA"); // the holding shows compactly at the top
  });
});

describe("Real accounts", () => {
  test("shows your holdings read only, with a note that nothing places a real order", async () => {
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Real accounts" }));
    expect(screen.getAllByText(/read only. Nothing here places a real order/i).length).toBeGreaterThan(0);
    const list = await screen.findByRole("region", { name: "Trades" });
    expect(await within(list).findByText("NVDA")).toBeInTheDocument();
  });
});

test("closed trades are grouped by New York day, newest first, and cut off by the timeline", () => {
  const now = new Date("2026-11-17T18:00:00Z");
  const r = (id: number, closed: string) => ({ ...row(id, `S${id}`), closed_at: closed }) as never;
  const rows = [r(1, "2026-11-17T15:00:00Z"), r(2, "2026-11-16T15:00:00Z"), r(3, "2026-11-01T15:00:00Z")];
  expect(groupClosed(rows, "5 days", now).map(([d]) => d)).toEqual(["2026-11-17", "2026-11-16"]);
  expect(groupClosed(rows, "Today", now).map(([d]) => d)).toEqual(["2026-11-17"]);
  expect(groupClosed(rows, "30 days", now)).toHaveLength(3);
});

test("the first trade is opened for you, so the details are never empty", async () => {
  render(<Trade live={live()} />);
  expect(await screen.findByRole("region", { name: "Facts" })).toBeInTheDocument();
  expect(await screen.findByLabelText("OPEN1 details")).toBeInTheDocument();
});

describe("Watchlist and long-term", () => {
  test("Watchlist is a button beside the search; it lists your watched stocks and opens one in the details", async () => {
    vi.stubGlobal("fetch", stubFetch({
      "/api/morning": morning, "/api/paper": paper, "/api/autopilot": autopilot, "/api/longterm": { as_of: "x", stocks: [], etfs: [], screened: 0, note: "" },
      "/api/markets": [], "/api/watchlist": ["WATC", "ZZZ"], "/api/symbol/WATC": symbolView, "/api/chart/WATC": { symbol: "WATC", span: "1D", candles: [] },
    }).fn);
    render(<Trade live={live()} />);
    await screen.findByText("OPEN1");
    expect(screen.queryByRole("button", { name: "Watchlist" })).toBeNull(); // not a list tab any more
    fireEvent.click(await screen.findByRole("button", { name: /Watchlist/ }));
    const list = await screen.findByRole("listbox", { name: "Watchlist" });
    expect(within(list).getByText("ZZZ")).toBeInTheDocument();
    fireEvent.click(within(list).getByText("WATC"));
    expect(screen.queryByRole("listbox", { name: "Watchlist" })).toBeNull(); // closes on choosing
    expect(await screen.findByLabelText("WATC details")).toBeInTheDocument();
  });

  test("Long-term is a button in Suggestions that jumps to that section", async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    const plan = { status: "buy_zone", status_text: "x", entry_low: "100", entry_high: "105", target: "130", target_note: "", upside_pct: "20", review_below: "90", downside_pct: "10", time: { analyst_months: 12, pace_months: null, pace_label: "", pace_pct: null } };
    vi.stubGlobal("fetch", stubFetch({
      "/api/morning": morning, "/api/paper": paper, "/api/autopilot": autopilot, "/api/markets": [],
      "/api/longterm": { as_of: "x", stocks: [{ symbol: "LTCO", name: "Long Co", sector: "Tech", price: "100", score: 90, facts: ["Strong margins"], flags: [], plan }], etfs: [], screened: 1, note: "" },
    }).fn);
    render(<Trade live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Manual practice" }));
    fireEvent.click(screen.getByRole("button", { name: "Suggestions" }));
    expect(await screen.findByText("Long-term to buy and hold")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Long-term/ }));
    expect(scroll).toHaveBeenCalled();
  });
});
