import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
  for (const t of ["All", "Indicators", "Setups", "Risk", "Shorting", "Tax", "Learning"]) {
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

test("Learning lists what closed practice trades teach", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/paper": paper }).fn);
  render(<Learn />);
  fireEvent.click(within(screen.getByRole("group", { name: "Topic" })).getByRole("button", { name: /^Learning/ }));
  const row = await screen.findByRole("button", { name: /TSLA · Day long · −1.00R/ });
  fireEvent.click(row);
  const article = screen.getByRole("article", { name: "TSLA trade review" });
  expect(within(article).getByText("The stop was hit.", { exact: false })).toBeInTheDocument();
  expect(within(article).getByText("What it teaches")).toBeInTheDocument();
});

test("Learning holds notes you record, and you can add one", async () => {
  const notes = [{ id: 1, created_at: "2026-11-10T15:00:00Z", text: "Never chase the first candle", symbol: "AAPL", source: "chat" }];
  const f = stubFetch({ "/api/learn/notes": notes });
  vi.stubGlobal("fetch", f.fn);
  render(<Learn />);
  fireEvent.click(within(screen.getByRole("group", { name: "Topic" })).getByRole("button", { name: /^Learning/ }));
  fireEvent.click(await screen.findByRole("button", { name: /My learning notes/ }));
  const article = screen.getByRole("article", { name: "My learning notes" });
  expect(await within(article).findByText("Never chase the first candle")).toBeInTheDocument();
  expect(within(article).getByText(/AAPL · from chat/)).toBeInTheDocument();
  fireEvent.change(within(article).getByLabelText("New learning"), { target: { value: "Size by the stop" } });
  fireEvent.click(within(article).getByRole("button", { name: "Add" }));
  await waitFor(() => expect(f.calls.some((c) => c.init?.method === "POST" && c.url === "/api/learn/notes")).toBe(true));
});
