import { render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { PostMortem } from "./PostMortem";

afterEach(() => { vi.unstubAllGlobals(); });

test("shows each closed trade with why it ended, and says when a rule has too little evidence", async () => {
  const view = {
    trades: [{ book: "autopilot", id: 6, symbol: "INTC", side: "long", style: "day", setup: "day", state: "stop", pnl: "-162.60", r: "-1.00", minutes: 53,
      best_r: "0.18", worst_r: "1.08", gap_pct: "-5.0", prior_day_pct: "-2.5", market_gap_pct: "-0.6", against_lean: true, tag: "wrong_way",
      label: "Wrong way, kept going against", why: "The long was wrong.", day: "2026-11-16" }],
    summary: { by_tag: [{ name: "Wrong way, kept going against", n: 1, pnl: "-162.60", wins: 0, avg_r: "-1.00" }],
      by_kind: [{ name: "Day long", n: 1, pnl: "-162.60", wins: 0, avg_r: "-1.00" }], by_setup: [], total: "-162.60", n: 1 },
    rules: [{ id: "against_lean", title: "Skip a day trade against Sonnet's lean", matched: 1, pnl: "-162.60", trusted: false, symbols: ["INTC"], verdict: "Only 1 trade matched. Too few to say." }],
    min_trusted: 20,
  };
  const { fn } = stubFetch({ "/api/postmortem": view });
  vi.stubGlobal("fetch", fn);
  render(<PostMortem />);
  expect(await screen.findByText("INTC")).toBeInTheDocument();
  expect(screen.getByText("The long was wrong.")).toBeInTheDocument();
  expect(screen.getByText(/1 matched, too few to trust/)).toBeInTheDocument();
  expect(screen.getByText("Skip a day trade against Sonnet's lean")).toBeInTheDocument();
});
