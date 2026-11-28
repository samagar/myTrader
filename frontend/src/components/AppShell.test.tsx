import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import type { LiveState, StatusView } from "../api/types";
import { portfolio, stubFetch } from "../test-fixtures";
import { AppShell } from "./AppShell";

const status = (robinhood: "live" | "down" | "reauth" = "live"): StatusView => ({
  sources: {
    alpaca: { state: "live", last_ok: null, detail: null },
    robinhood: { state: robinhood, last_ok: null, detail: null },
  },
  jobs: {},
  stream: { state: "running", detail: null },
  market_open: true,
  robinhood_paused: robinhood === "reauth",
  reconnect_command: "python -m mytrader.robinhood_login",
  demo: false,
});

const live = (over: Partial<LiveState> = {}): LiveState => ({
  portfolio: portfolio(),
  goals: null,
  regime: null,
  status: status(),
  signals: null,
  guard: null,
  in_play: null,
  connected: true,
  ...over,
});

beforeEach(() => {
  window.location.hash = "";
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AppShell", () => {
  test("nav has Trade, Strategy, Learn and News, and there is no Settings page any more", () => {
    render(<AppShell live={live()} />);
    const nav = screen.getByRole("navigation", { name: /main/i });
    const names = Array.from(nav.querySelectorAll("button")).map((b) => b.textContent);
    expect(names).toEqual(["Trade", "Strategy", "Learn", "News"]);
    expect(screen.queryByRole("button", { name: "Settings" })).toBeNull();
    expect(screen.queryByRole("button", { name: /More/ })).toBeNull();
  });

  test("tabs switch the page and mark the current one", () => {
    render(<AppShell live={live()} />);
    expect(screen.getByRole("button", { name: "Trade" })).toHaveAttribute("aria-current", "page");
    fireEvent.click(screen.getByRole("button", { name: "Strategy" }));
    expect(screen.getByRole("button", { name: "Strategy" })).toHaveAttribute("aria-current", "page");
    expect(window.location.hash).toBe("#strategy");
    expect(window.location.hash).toBe("#strategy");
  });

  test("starts on the tab named in the hash, and an old Settings or Portfolio link lands on Trade", () => {
    window.location.hash = "#strategy";
    const first = render(<AppShell live={live()} />);
    expect(screen.getByRole("button", { name: "Strategy" })).toHaveAttribute("aria-current", "page");
    first.unmount();
    for (const old of ["#settings", "#portfolio"]) {
      window.location.hash = old;
      const r = render(<AppShell live={live()} />);
      expect(screen.getByRole("button", { name: "Trade" })).toHaveAttribute("aria-current", "page");
      r.unmount();
    }
  });


  test("Accounts is a button in the header that opens a modal", async () => {
    vi.stubGlobal("fetch", stubFetch({ "/api/accounts": { accounts: [], month: "2026-11-01", all: {}, day: {}, regular: {}, calendar: [], month_gain: null, month_gain_pct: null } }).fn);
    render(<AppShell live={live()} />);
    expect(screen.queryByRole("dialog", { name: "Accounts" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Accounts" }));
    expect(await screen.findByRole("dialog", { name: "Accounts" })).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("dialog", { name: "Accounts" })).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog", { name: "Accounts" })).toBeNull();
  });

  test("movers is a drawer that opens and collapses", () => {
    render(<AppShell live={live({ in_play: [{ symbol: "SMCI", change_pct: "5.2", rvol: "4.2" }] })} />);
    expect(screen.queryByRole("complementary", { name: "Top movements" })).toBeNull(); // closed until you ask
    fireEvent.click(screen.getByRole("button", { name: "Movers" }));
    const movers = screen.getByRole("complementary", { name: "Top movements" });
    expect(movers).toHaveTextContent("SMCI");
    expect(movers).toHaveTextContent(/4.2× volume/);
    fireEvent.click(screen.getByRole("button", { name: "Collapse top movements" }));
    expect(screen.queryByRole("complementary", { name: "Top movements" })).toBeNull();
  });

  test("the guard status sits on the tab line", () => {
    render(<AppShell live={live({ guard: { state: "open", reasons: [], trades_today: 2, max_trades: 5, loss_used_usd: "0", loss_limit_usd: "500", streak_losses: 0, time_warning: null } })} />);
    expect(screen.getByText("Open for signals")).toBeInTheDocument();
    expect(screen.getByText("2 of 5")).toBeInTheDocument();
  });

  test("no banner when connected and fresh", () => {
    render(<AppShell live={live()} />);
    expect(screen.queryByRole("status", { name: /out of date/i })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  test("stale banner when the portfolio is stale", () => {
    render(<AppShell live={live({ portfolio: portfolio({ is_stale: true }) })} />);
    expect(screen.getByText(/out of date/i)).toBeInTheDocument();
  });

  test("stale banner when disconnected, and the Health button turns red and says offline", () => {
    render(<AppShell live={live({ connected: false })} />);
    expect(screen.getByText(/connection lost/i)).toBeInTheDocument();
    const pill = screen.getByTestId("source-pill");
    expect(pill).toHaveTextContent("Health");
    expect(pill).toHaveAttribute("data-tone", "bad");
    expect(pill).toHaveAttribute("title", "Offline");
  });

  test("reconnect banner with the command when robinhood needs reauth", () => {
    render(<AppShell live={live({ status: status("reauth") })} />);
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(/reconnect robinhood/i);
    expect(alert).toHaveTextContent("python -m mytrader.robinhood_login");
  });

  test("Health has a dot for the worst thing, and opens to each source and the AI cost with their own dots", async () => {
    const usage = { today: "0.40", week: "2.10", month: "6.50", by_feature: {}, by_model: {}, budget_usd: "25", budget_used_pct: "26", can_spend: "ok" };
    vi.stubGlobal("fetch", stubFetch({ "/api/ai/usage": usage }).fn);
    const { rerender } = render(<AppShell live={live()} />);
    expect(screen.getByTestId("source-pill")).toHaveAttribute("data-tone", "ok");
    fireEvent.click(screen.getByTestId("source-pill"));
    const box = await screen.findByRole("dialog", { name: "Health" });
    expect(within(box).getByRole("list", { name: "Data sources" })).toHaveTextContent("Robinhood account");
    expect(await within(box).findByLabelText("AI cost")).toHaveTextContent("$6.50");
    expect(within(box).getByLabelText("AI cost")).toHaveTextContent("of $25 this month");
    rerender(<AppShell live={live({ status: status("down") })} />);
    expect(screen.getByTestId("source-pill")).toHaveAttribute("data-tone", "warn");
    rerender(<AppShell live={live({ status: status("reauth") })} />);
    expect(screen.getByTestId("source-pill")).toHaveAttribute("data-tone", "bad");
  });

});
