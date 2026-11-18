import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, test } from "vitest";
import type { LiveState, StatusView } from "../api/types";
import { portfolio } from "../test-fixtures";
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

describe("AppShell", () => {
  test("nav has Trade, Strategy, Learn and News, and More holds the rest", () => {
    render(<AppShell live={live()} />);
    const nav = screen.getByRole("navigation", { name: /main/i });
    const names = Array.from(nav.querySelectorAll("button")).map((b) => b.textContent);
    expect(names).toEqual(["Trade", "Strategy", "Learn", "News"]);
    fireEvent.click(screen.getByRole("button", { name: /More/ }));
    expect(screen.getAllByRole("menuitem").map((m) => m.textContent)).toEqual(["Booked trades", "Portfolio", "Settings"]);
  });

  test("tabs switch the page and mark the current one", () => {
    render(<AppShell live={live()} />);
    expect(screen.getByRole("button", { name: "Trade" })).toHaveAttribute("aria-current", "page");
    fireEvent.click(screen.getByRole("button", { name: "Strategy" }));
    expect(screen.getByRole("button", { name: "Strategy" })).toHaveAttribute("aria-current", "page");
    expect(window.location.hash).toBe("#strategy");
    fireEvent.click(screen.getByRole("button", { name: /More/ }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Settings" }));
    expect(screen.getByRole("heading", { name: "Settings" })).toBeInTheDocument();
    expect(window.location.hash).toBe("#settings");
  });

  test("starts on the tab named in the hash", () => {
    window.location.hash = "#portfolio";
    render(<AppShell live={live()} />);
    expect(screen.getByRole("heading", { name: "Portfolio" })).toBeInTheDocument();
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

  test("booked trades opens from the More menu", () => {
    render(<AppShell live={live()} />);
    fireEvent.click(screen.getByRole("button", { name: /More/ }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Booked trades" }));
    expect(screen.getByRole("heading", { name: "Booked trades" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Trades booked" })).toBeInTheDocument();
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

  test("stale banner when disconnected, and the pill says offline", () => {
    render(<AppShell live={live({ connected: false })} />);
    expect(screen.getByText(/connection lost/i)).toBeInTheDocument();
    expect(screen.getByText(/offline/i)).toBeInTheDocument();
  });

  test("reconnect banner with the command when robinhood needs reauth", () => {
    render(<AppShell live={live({ status: status("reauth") })} />);
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(/reconnect robinhood/i);
    expect(alert).toHaveTextContent("python -m mytrader.robinhood_login");
  });

  test("pill summarises the sources", () => {
    const { rerender } = render(<AppShell live={live()} />);
    expect(screen.getByTestId("source-pill")).toHaveTextContent(/all sources live/i);
    rerender(<AppShell live={live({ status: status("down") })} />);
    expect(screen.getByTestId("source-pill")).toHaveTextContent(/1 source down/i);
  });
});
