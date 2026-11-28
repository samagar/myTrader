import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { Learn } from "./Learn";

afterEach(() => {
  vi.unstubAllGlobals();
});

const closed = { id: 7, symbol: "TSLA", side: "long", style: "day", source: "morning", setup: null, qty: 40, entry: "190.00", stop: "188.00", target: "194.00", risk_usd: "80.00", opened_at: "2026-11-09T15:00:00Z", state: "stop", exit_price: "188.00", closed_at: "2026-11-09T16:00:00Z", pnl: "-80.00", r_multiple: "-1.00", price: null };
const paper = { start_balance: "20000", equity: "19920", cash: "19920", realized: "-80", unrealized: "0", open: [], closed: [closed], stats: { trades: 1, win_rate: null, expectancy_r: null } };

test("the library lists every entry on the left with topic tags and shows details on the right", () => {
  vi.stubGlobal("fetch", stubFetch({}).fn);
  render(<Learn />);
  const tags = within(screen.getByRole("group", { name: "Topic" }));
  for (const t of ["All", "Indicators", "Setups", "Risk", "Shorting", "Tax"]) {
    expect(tags.getByRole("button", { name: new RegExp(`^${t}`) })).toBeInTheDocument();
  }
  const list = screen.getByRole("list", { name: "All entries" });
  expect(list).toHaveTextContent("RSI");
  fireEvent.click(within(list).getByRole("button", { name: /RSI: momentum and stretch/ }));
  const article = screen.getByRole("article", { name: "RSI: momentum and stretch" });
  expect(within(article).getByRole("region", { name: "The concept" })).toBeInTheDocument();
  expect(within(article).getByRole("img", { name: /RSI line/ })).toBeInTheDocument();
  expect(within(article).getByText(/Common mistake/)).toBeInTheDocument();
});

test("a tag narrows the list and search filters it", () => {
  vi.stubGlobal("fetch", stubFetch({}).fn);
  render(<Learn />);
  const tags = within(screen.getByRole("group", { name: "Topic" }));
  fireEvent.click(tags.getByRole("button", { name: /^Tax/ }));
  const list = screen.getByRole("list", { name: "All entries" });
  expect(list).toHaveTextContent("wash-sale");
  expect(list).not.toHaveTextContent("RSI");
  fireEvent.click(tags.getByRole("button", { name: /^All/ }));
  fireEvent.change(screen.getByLabelText("Search learning"), { target: { value: "squeeze" } });
  expect(screen.getByRole("list", { name: "All entries" })).toHaveTextContent("short squeeze");
  expect(screen.getByRole("list", { name: "All entries" })).not.toHaveTextContent("wash-sale");
});

test("Learn is lessons only: no trade reviews, daily log or learning notes", async () => {
  const notes = [{ id: 1, created_at: "2026-11-10T15:00:00Z", text: "Never chase the first candle", symbol: "AAPL", source: "chat" }];
  vi.stubGlobal("fetch", stubFetch({ "/api/learn/notes": notes, "/api/paper": paper }).fn);
  render(<Learn />);
  expect(within(screen.getByRole("group", { name: "Topic" })).queryByRole("button", { name: /^Learning/ })).toBeNull();
  const list = screen.getByRole("list", { name: "All entries" });
  for (const gone of [/Practice scorecard/, /Track record/, /Daily log/, /TSLA/, /My learning notes/]) expect(within(list).queryByRole("button", { name: gone })).toBeNull();
});
