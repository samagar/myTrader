import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import { live, portfolio, position, goals, status, stubFetch } from "../test-fixtures";
import { Portfolio } from "./Portfolio";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Portfolio stats", () => {
  test("distance above $25k uses equity minus 25000", () => {
    render(<Portfolio live={live()} />);
    expect(screen.getByTestId("stat-pdt")).toHaveTextContent("$25,650");
  });

  test("below the line keeps its minus sign", () => {
    render(<Portfolio live={live({ portfolio: portfolio({ equity: "24000" }) })} />);
    expect(screen.getByTestId("stat-pdt")).toHaveTextContent("−$1,000");
  });

  test("pdt warning shows when flagged", () => {
    render(<Portfolio live={live({ goals: goals({ pdt_warning: true }) })} />);
    expect(screen.getByText(/pattern day trader warning/i)).toBeInTheDocument();
  });

  test("unknown equity: dash for the distance too", () => {
    render(<Portfolio live={live({ portfolio: portfolio({ equity: null }) })} />);
    expect(screen.getByTestId("stat-pdt")).toHaveTextContent("—");
  });

  test("realized failure is explained and shown as a dash", () => {
    render(<Portfolio live={live({ portfolio: portfolio({ realized_failed: true, realized_today: null }) })} />);
    expect(screen.getByTestId("stat-realized")).toHaveTextContent("—");
    expect(screen.getByText(/realized p&l couldn't be read/i)).toBeInTheDocument();
  });

  test("last synced shows when Robinhood is live and on reauth", () => {
    const { unmount } = render(<Portfolio live={live()} />);
    expect(screen.getByText("Last synced 10:13 AM ET.")).toBeInTheDocument();
    unmount();
    const stale = portfolio({ synced_at: "2026-11-03T15:13:00Z" });
    render(<Portfolio live={live({ portfolio: stale, status: status("reauth") })} />);
    expect(screen.getByText("Last synced Nov 3, 10:13 AM ET.")).toBeInTheDocument();
  });

  test("no sync yet shows no last-synced line", () => {
    render(<Portfolio live={live({ portfolio: null, status: { ...status(), sources: {} } })} />);
    expect(screen.queryByText(/last synced/i)).toBeNull();
  });

  test("the day stat says Today only on the New York date", () => {
    render(<Portfolio live={live()} />);
    expect(screen.getByTestId("stat-today")).toHaveTextContent("Today");
    expect(screen.getByTestId("stat-realized")).toHaveTextContent("Closed trades today");
  });

  test("another day's stats are labelled as the last session", () => {
    render(<Portfolio live={live({ portfolio: portfolio({ trading_day: "2026-11-04" }) })} />);
    expect(screen.getByTestId("stat-today")).toHaveTextContent("Last session (Nov 4)");
    expect(screen.getByTestId("stat-today")).not.toHaveTextContent("Today");
    expect(screen.getByTestId("stat-realized")).toHaveTextContent("Closed trades last session (Nov 4)");
  });

  test("market closed note follows status.market_open", () => {
    const { unmount } = render(<Portfolio live={live()} />);
    expect(screen.queryByText(/market closed/i)).toBeNull();
    unmount();
    render(<Portfolio live={live({ status: { ...status(), market_open: false } })} />);
    expect(screen.getByText(/market closed/i)).toBeInTheDocument();
  });

  test("closed trades says it is not Robinhood's realized figure", () => {
    render(<Portfolio live={live()} />);
    const stat = screen.getByTestId("stat-realized");
    expect(stat).not.toHaveTextContent(/realized today/i);
    expect(stat).toHaveTextContent(/not Robinhood's realized figure/);
  });

  test("last-synced time shows when Robinhood is down", () => {
    render(<Portfolio live={live({ status: status("down") })} />);
    expect(screen.getByText(/robinhood is down/i)).toHaveTextContent(/last synced 10:13 AM ET/i);
  });
});

describe("Holdings", () => {
  const rows = (name = /holdings/i) => within(screen.getByRole("table", { name })).getAllByRole("row").slice(1);

  test("short rows show the Short label", () => {
    const positions = [position({ symbol: "TSLA", qty: "-5", market_value: "-1000" })];
    render(<Portfolio live={live({ portfolio: portfolio({ positions }) })} />);
    expect(rows()[0]).toHaveTextContent("Short");
  });

  test("position with no price shows a dash, not $0", () => {
    const positions = [position({ symbol: "ZZZ", price: null, market_value: null, price_source: "none" })];
    render(<Portfolio live={live({ portfolio: portfolio({ positions }) })} />);
    const cells = within(rows()[0]).getAllByRole("cell");
    expect(cells[2]).toHaveTextContent("—"); // price
    expect(cells[3]).toHaveTextContent("—"); // value
    expect(rows()[0]).not.toHaveTextContent("$0");
  });

  test("a price_source of none hides the value even if one is sent", () => {
    const positions = [position({ price: "5", market_value: "50", price_source: "none" })];
    render(<Portfolio live={live({ portfolio: portfolio({ positions }) })} />);
    expect(rows()[0]).not.toHaveTextContent("$50");
  });

  test("sorted by absolute market value, unpriced last", () => {
    const positions = [
      position({ symbol: "SMALL", market_value: "100" }),
      position({ symbol: "NONE", market_value: null, price: null, price_source: "none" }),
      position({ symbol: "SHORT", qty: "-3", market_value: "-5000" }),
      position({ symbol: "BIG", market_value: "3000" }),
    ];
    render(<Portfolio live={live({ portfolio: portfolio({ positions }) })} />);
    expect(rows().map((r) => within(r).getAllByRole("cell")[0].textContent?.slice(0, 4))).toEqual(["SHOR", "BIG", "SMAL", "NONE"]);
  });

  test("has no stop column and shows accounts as given", () => {
    render(<Portfolio live={live()} />);
    const heads = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads.join(" ")).not.toMatch(/stop/i);
    expect(screen.getByRole("table", { name: /holdings/i })).toHaveTextContent("••4821");
  });

  test("table sits in its own scroll region", () => {
    render(<Portfolio live={live()} />);
    const region = screen.getByRole("region", { name: /holdings table/i });
    expect(region).toHaveAttribute("tabindex", "0");
    expect(within(region).getByRole("table")).toBeInTheDocument();
  });

  test("gains and losses carry signs", () => {
    const positions = [position({ day_pnl: "-12.5", total_pnl: "40" })];
    render(<Portfolio live={live({ portfolio: portfolio({ positions }) })} />);
    expect(rows()[0]).toHaveTextContent("−$12.50");
    expect(rows()[0]).toHaveTextContent("+$40.00");
  });
});

describe("Portfolio connection", () => {
  test("empty portfolio shows an invitation to connect with the command", () => {
    render(<Portfolio live={live({ portfolio: portfolio({ positions: [], equity: null }) })} />);
    expect(screen.getByRole("heading", { name: /connect robinhood/i })).toBeInTheDocument();
    expect(screen.getByText("python -m mytrader.robinhood_login")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/sorry|apolog/i);
  });

  test("the command comes from the status, with no fallback of its own", () => {
    const sent = { ...status(), reconnect_command: "cd /app/backend && /app/.venv/bin/python -m mytrader.robinhood_login" };
    const empty = portfolio({ positions: [], equity: null });
    const { unmount } = render(<Portfolio live={live({ portfolio: empty, status: sent })} />);
    expect(screen.getByText(sent.reconnect_command)).toBeInTheDocument();
    unmount();
    render(<Portfolio live={live({ portfolio: empty, status: null })} />);
    expect(document.body.textContent).not.toMatch(/mytrader\.robinhood_login/);
  });

  test("Robinhood reauth shows a Reconnect panel whose button posts", async () => {
    const { fn, calls } = stubFetch({ "/api/robinhood/reconnect": { command: "x" } });
    vi.stubGlobal("fetch", fn);
    render(<Portfolio live={live({ status: status("reauth") })} />);
    expect(screen.getByText(/run this in your terminal, then press I've signed in/i)).toBeInTheDocument();
    expect(screen.getByText("python -m mytrader.robinhood_login")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "I've signed in" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/robinhood/reconnect" && c.init?.method === "POST")).toBe(true));
  });

  test("a failed reconnect says so", async () => {
    vi.stubGlobal("fetch", stubFetch({}).fn);
    render(<Portfolio live={live({ status: status("reauth") })} />);
    fireEvent.click(screen.getByRole("button", { name: "I've signed in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't/i);
  });
});

const ACCOUNTS = {
  month: "2026-11-01",
  accounts: [
    { id: "••••1111", kind: "regular", equity: "30000", day_change: "300", day_pct: "1.00", realized: "100", unrealized: "200" },
    { id: "••••2222", kind: "day", equity: "10000", day_change: "-50", day_pct: "-0.50", realized: "-80", unrealized: "30" },
  ],
  all: { count: 2, equity: "40000", day_change: "250", day_pct: "0.63", realized: "20", unrealized: "230" },
  day: { count: 1, equity: "10000", day_change: "-50", day_pct: "-0.50", realized: "-80", unrealized: "30" },
  regular: { count: 1, equity: "30000", day_change: "300", day_pct: "1.00", realized: "100", unrealized: "200" },
  calendar: [{ day: "2026-11-04", pnl: "-80", pct: "-0.80" }],
  month_gain: "-80",
  month_gain_pct: "-0.80",
};

describe("Portfolio accounts", () => {
  const setup = () => {
    vi.stubGlobal("fetch", stubFetch({ "/api/accounts": ACCOUNTS }).fn);
    render(
      <Portfolio live={live({ portfolio: portfolio({ positions: [
        position({ symbol: "AAA", accounts: ["••••1111"] }),
        position({ symbol: "BBB", accounts: ["••••2222"] }),
      ] }) })} />,
    );
  };

  test("shows all-accounts and day-trading equity with today's change", async () => {
    setup();
    const all = await screen.findByTestId("grp-all");
    await waitFor(() => expect(all).toHaveTextContent("$40,000"));
    expect(all).toHaveTextContent("Realized");
    expect(screen.getByTestId("grp-day")).toHaveTextContent("$10,000");
  });

  test("the calendar shows the month's realized gain", async () => {
    setup();
    await waitFor(() => expect(screen.getByTestId("month-gain")).toHaveTextContent("−$80.00"));
  });

  test("account pills filter holdings and the text box narrows by symbol", async () => {
    setup();
    await waitFor(() => expect(screen.getByTestId("grp-day")).toHaveTextContent("$10,000"));
    expect(screen.getByText("AAA")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Day trading" }));
    expect(screen.queryByText("AAA")).toBeNull();
    expect(screen.getByText("BBB")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    fireEvent.change(screen.getByLabelText("Filter holdings"), { target: { value: "aa" } });
    expect(screen.queryByText("BBB")).toBeNull();
    expect(screen.getByText("AAA")).toBeInTheDocument();
  });

  test("the holdings section collapses", () => {
    setup();
    fireEvent.click(screen.getByRole("button", { name: /all holdings now/i }));
    expect(screen.queryByText("AAA")).toBeNull();
  });
});

describe("Tax-loss harvest", () => {
  test("opens a panel with the candidates and the wash-sale caveat", async () => {
    vi.stubGlobal("fetch", stubFetch({
      "/api/accounts": ACCOUNTS,
      "/api/harvest": {
        candidates: [{ symbol: "AAA", account: "••••1111", kind: "regular", qty: "100", avg_cost: "50", price: "40", loss: "1000", loss_pct: "20", sector: "Technology", replacements: ["XLK"], notes: ["Do not rebuy."] }],
        total_loss: "1000", skipped_shorts: 0, caveats: ["Purchase dates are not available."], as_of: "2026-11-16T22:00:00Z", cached: true,
      },
    }).fn);
    render(<Portfolio live={live()} />);
    fireEvent.click(screen.getByRole("button", { name: "Tax-loss harvest" }));
    expect(await screen.findByText("XLK")).toBeInTheDocument();
    expect(screen.getByText(/Purchase dates are not available/)).toBeInTheDocument();
  });

  test("shows when it was worked out, refreshes on request, and opens a ticker on top without closing the list", async () => {
    const view = {
      candidates: [{ symbol: "AAA", account: "••••1111", kind: "regular", qty: "100", avg_cost: "50", price: "40", loss: "1000", loss_pct: "20", sector: "Technology", replacements: ["XLK"], notes: [] }],
      total_loss: "1000", skipped_shorts: 0, caveats: [], as_of: "2026-11-16T22:00:00Z", cached: true,
    };
    const { fn, calls } = stubFetch({ "/api/accounts": ACCOUNTS, "/api/harvest": view });
    vi.stubGlobal("fetch", fn);
    render(<Portfolio live={live()} />);
    fireEvent.click(screen.getByRole("button", { name: "Tax-loss harvest" }));
    expect(await screen.findByText(/Updated/)).toBeInTheDocument();
    expect(calls.filter((c) => c.url.includes("/api/harvest")).map((c) => c.url)).toEqual(["/api/harvest"]);
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await screen.findByRole("button", { name: "Refresh" });
    expect(calls.some((c) => c.url === "/api/harvest?refresh=true")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "XLK" }));
    expect(screen.getByRole("dialog", { name: "Tax-loss harvesting" })).toBeInTheDocument(); // still open underneath
    expect(screen.getAllByRole("dialog").length).toBe(2);
  });
});
