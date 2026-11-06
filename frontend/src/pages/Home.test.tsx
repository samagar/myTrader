import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { goal, goals, live, portfolio, status, stubFetch } from "../test-fixtures";
import { Home } from "./Home";

const history = [
  { day: "2026-10-06", equity: "48000" },
  { day: "2026-10-20", equity: "49000" },
  { day: "2026-11-05", equity: "50000" },
];

beforeEach(() => {
  vi.stubGlobal("fetch", stubFetch({ "/api/equity-history": history }).fn);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Home goals", () => {
  test("goal card shows dollars and pace", () => {
    render(<Home live={live()} />);
    const card = screen.getByRole("group", { name: /today goal/i });
    expect(card).toHaveTextContent("$650 of $1,000");
    expect(card).toHaveTextContent("On pace");
  });

  test("goal hit shows lock-it-in message", () => {
    render(<Home live={live({ goals: goals({ goal_hit: true }) })} />);
    expect(screen.getByText("Goal hit, lock it in")).toBeInTheDocument();
  });

  test("callouts wait for alerts_allowed, so an estimate does not claim a hit", () => {
    const g = goals({ goal_hit: true, loss_limit_hit: true, alerts_allowed: false, loss_limit_used_usd: "520" });
    render(<Home live={live({ goals: g })} />);
    expect(screen.queryByText("Goal hit, lock it in")).toBeNull();
    expect(screen.queryByText(/loss limit reached/i)).toBeNull();
    expect(screen.getByText(/loss limit: \$520\.00 of \$500\.00 used/i)).toBeInTheDocument();
  });

  test("both callouts show together when allowed", () => {
    render(<Home live={live({ goals: goals({ goal_hit: true, loss_limit_hit: true }) })} />);
    expect(screen.getByText("Goal hit, lock it in")).toBeInTheDocument();
    expect(screen.getByText(/loss limit reached/i)).toBeInTheDocument();
  });

  test("loss limit reached is stated, with no push to trade", () => {
    render(<Home live={live({ goals: goals({ loss_limit_hit: true, loss_limit_used_usd: "520" }) })} />);
    expect(screen.getByText(/loss limit reached/i)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/to today's goal|trade more/i);
  });

  test("behind pace never tells the user to trade more", () => {
    render(<Home live={live({ goals: goals({ today: goal({ pace: "behind", progress: "0.1" }) }) })} />);
    expect(screen.getByText("Behind pace")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/trade more|catch up|make up/i);
  });

  test("missing days and estimates are labelled with a reason", () => {
    render(<Home live={live({ goals: goals({ week: goal({ name: "week", missing_days: 2, has_estimates: true }) }) })} />);
    const card = screen.getByRole("group", { name: /week goal/i });
    expect(card).toHaveTextContent("Estimate");
    expect(card).toHaveTextContent("Missing 2 days");
  });

  test("unknown today is a dash with a reason, not $0", () => {
    const today = goal({ actual_pct: null, actual_usd: null, progress: null, pace: null, missing_days: 1 });
    render(<Home live={live({ goals: goals({ today, today_known: false }) })} />);
    const card = screen.getByRole("group", { name: /today goal/i });
    expect(card).toHaveTextContent("—");
    expect(card).not.toHaveTextContent("$0");
    expect(card).toHaveTextContent(/not known yet/i);
  });
});

describe("Home equity", () => {
  test("small loss keeps its cents and sign", () => {
    render(<Home live={live({ portfolio: portfolio({ day_pnl: "-0.4", day_pnl_pct: "-0.001" }) })} />);
    expect(screen.getByTestId("day-pnl")).toHaveTextContent("−$0.40");
  });

  test("gain carries a plus", () => {
    render(<Home live={live()} />);
    expect(screen.getByTestId("day-pnl")).toHaveTextContent("+$650.00");
  });

  test("incomplete day P&L shows an Estimate label and why", () => {
    render(<Home live={live({ portfolio: portfolio({ day_pnl_complete: false, unpriced_symbols: ["ABC"] }) })} />);
    const pnl = screen.getByTestId("day-pnl-block");
    expect(pnl).toHaveTextContent("Estimate");
    expect(pnl).toHaveTextContent("1 symbol has no price");
  });

  test("approximate baseline warns it may cover more than one day", () => {
    render(<Home live={live({ portfolio: portfolio({ baseline_approximate: true }) })} />);
    expect(screen.getByText(/may cover more than one day/i)).toBeInTheDocument();
  });

  test("failed realized read is said plainly", () => {
    render(<Home live={live({ portfolio: portfolio({ realized_failed: true, realized_today: null }) })} />);
    expect(screen.getByText(/realized p&l couldn't be read/i)).toBeInTheDocument();
  });

  test("the split uses the same name for the figure as Portfolio", () => {
    render(<Home live={live()} />);
    const pnl = screen.getByTestId("day-pnl-block");
    expect(pnl).toHaveTextContent("+$238 closed trades, +$412 open");
    expect(pnl).not.toHaveTextContent(/realized/i);
  });

  test("unknown day P&L names a failed realized read as the cause", () => {
    render(<Home live={live({ portfolio: portfolio({ day_pnl: null, day_pnl_pct: null, realized_failed: true }) })} />);
    const pnl = screen.getByTestId("day-pnl-block");
    expect(pnl).toHaveTextContent(/realized p&l couldn't be read/i);
    expect(pnl).not.toHaveTextContent(/not enough data/i);
  });

  test("unknown day P&L otherwise says there is not enough data", () => {
    render(<Home live={live({ portfolio: portfolio({ day_pnl: null, day_pnl_pct: null }) })} />);
    const pnl = screen.getByTestId("day-pnl-block");
    expect(pnl).toHaveTextContent(/not enough data/i);
    expect(pnl).not.toHaveTextContent(/couldn't be read/i);
  });

  test("the day's label is today only on the New York date", () => {
    render(<Home live={live()} />);
    expect(screen.getByTestId("day-pnl-block")).toHaveTextContent(/\btoday\b/);
    expect(screen.getByTestId("day-pnl-block")).not.toHaveTextContent(/last session/i);
  });

  test("another day's P&L is labelled as the last session", () => {
    render(<Home live={live({ portfolio: portfolio({ trading_day: "2026-11-04" }) })} />);
    const pnl = screen.getByTestId("day-pnl-block");
    expect(pnl).toHaveTextContent("last session (Nov 4)");
    expect(pnl).not.toHaveTextContent(/\btoday\b/i);
  });

  test("unknown P&L on another day is labelled the same way", () => {
    render(<Home live={live({ portfolio: portfolio({ trading_day: "2026-11-04", day_pnl: null, day_pnl_pct: null }) })} />);
    const pnl = screen.getByTestId("day-pnl-block");
    expect(pnl).toHaveTextContent("Last session (Nov 4): —");
    expect(pnl).not.toHaveTextContent(/\btoday\b/i);
  });

  test("market closed note follows status.market_open", () => {
    const { unmount } = render(<Home live={live()} />);
    expect(screen.queryByText(/market closed/i)).toBeNull();
    unmount();
    render(<Home live={live({ status: { ...status(), market_open: false } })} />);
    expect(screen.getByText(/market closed/i)).toBeInTheDocument();
  });

  test("last synced shows under the headline with Robinhood live", () => {
    render(<Home live={live()} />);
    expect(screen.getByText("Last synced 10:13 AM ET.")).toBeInTheDocument();
  });

  test("last synced carries the date when it isn't today", () => {
    render(<Home live={live({ portfolio: portfolio({ synced_at: "2026-11-03T15:13:00Z" }) })} />);
    expect(screen.getByText("Last synced Nov 3, 10:13 AM ET.")).toBeInTheDocument();
  });

  test("last synced stays on reauth", () => {
    render(<Home live={live({ status: status("reauth") })} />);
    expect(screen.getByText("Last synced 10:13 AM ET.")).toBeInTheDocument();
  });

  test("unknown equity is a dash with a reason", () => {
    render(<Home live={live({ portfolio: portfolio({ equity: null, day_pnl: null, day_pnl_pct: null }) })} />);
    expect(screen.getByTestId("equity")).toHaveTextContent("—");
    expect(screen.getByText(/waiting for the first sync/i)).toBeInTheDocument();
  });

  test("last-synced time shows when Robinhood is down", () => {
    render(<Home live={live({ status: { ...live().status!, sources: { robinhood: { state: "down", last_ok: "2026-11-05T15:13:00Z", detail: null } } } })} />);
    expect(screen.getByText(/last synced 10:13 AM ET/i)).toBeInTheDocument();
  });

  test("chart is titled Account value and loads the chosen range", async () => {
    const { fn, calls } = stubFetch({ "/api/equity-history": history });
    vi.stubGlobal("fetch", fn);
    render(<Home live={live()} />);
    expect(await screen.findByRole("img", { name: /account value/i })).toBeInTheDocument();
    expect(calls[0].url).toBe("/api/equity-history?range=1m");
    expect(screen.queryByRole("button", { name: "1D" })).toBeNull();
  });
});

describe("Home chart live point", () => {
  test("known equity ends the chart at live equity labelled now", async () => {
    render(<Home live={live()} />);
    const img = await screen.findByRole("img", { name: /account value/i });
    expect(img.getAttribute("aria-label")).toContain("$50,650");
    const fig = img.closest("figure")!;
    expect(fig).toHaveTextContent("now");
    expect(fig).toHaveTextContent("$50,650");
    expect(fig).not.toHaveTextContent("$50,000"); // start-of-day row for today is replaced
  });

  test("unknown equity leaves the stored points alone, with no now label", async () => {
    render(<Home live={live({ portfolio: portfolio({ equity: null }) })} />);
    const img = await screen.findByRole("img", { name: /account value/i });
    const fig = img.closest("figure")!;
    expect(fig).not.toHaveTextContent("now");
    expect(fig).toHaveTextContent("$50,000");
  });
});

describe("Home heatmap", () => {
  test("unknown session is a distinct dash cell, never 0", () => {
    render(<Home live={live()} />);
    const cell = screen.getByLabelText(/nov 4.*unknown/i);
    expect(cell).toHaveTextContent("—");
    expect(cell).not.toHaveTextContent("0");
    expect(cell).toHaveAttribute("data-kind", "unknown");
  });

  test("estimated day is marked in text, not colour alone", () => {
    const calendar = [{ day: "2026-11-02", pnl: "400", pct: "0.8", complete: false }];
    render(<Home live={live({ goals: goals({ calendar }) })} />);
    const cell = screen.getByLabelText(/nov 2.*estimate/i);
    expect(cell).toHaveAttribute("data-kind", "estimate");
    expect(cell).toHaveTextContent("~");
  });

  test("known days carry their sign", () => {
    render(<Home live={live()} />);
    expect(screen.getByLabelText(/nov 2/i)).toHaveTextContent("+0.80%");
    expect(screen.getByLabelText(/nov 3/i)).toHaveTextContent("−0.30%");
  });
});

describe("Home regime", () => {
  test("banner shows label and reasons", () => {
    const regime = { label: "Trend up" as const, reasons: ["SPY above VWAP"], vix: "14.2", vix_change: "-0.5", sectors_up: 8, leaders: ["XLK"], laggards: [], partial: false };
    render(<Home live={live({ regime })} />);
    const banner = screen.getByRole("region", { name: /market read/i });
    expect(within(banner).getByText(/Trend up/)).toBeInTheDocument();
    expect(banner).toHaveTextContent("SPY above VWAP");
    expect(banner).toHaveTextContent("VIX 14.2 (−0.5 pts)");
    expect(banner).not.toHaveTextContent("%");
  });

  test("no regime yet says so", () => {
    render(<Home live={live()} />);
    expect(screen.getByRole("region", { name: /market read/i })).toHaveTextContent(/not ready/i);
  });
});
