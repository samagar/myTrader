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
    await waitFor(() => expect(calls[0].url).toBe("/api/robinhood/reconnect"));
    expect(calls[0].init?.method).toBe("POST");
  });

  test("a failed reconnect says so", async () => {
    vi.stubGlobal("fetch", stubFetch({}).fn);
    render(<Portfolio live={live({ status: status("reauth") })} />);
    fireEvent.click(screen.getByRole("button", { name: "I've signed in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't/i);
  });
});
