import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { PostMortemModal } from "./PostMortem";

afterEach(() => { vi.unstubAllGlobals(); });

const view = {
  summary: { n: 6, total: "-646.67" }, saved: false, day: "2026-11-16",
  advice: {
    went_wrong: ["INTC, MRVL and COIN longs lost $330."], why: ["Fake-out breaks against the bet."], learnings: ["Day shorts did best."],
    suggestions: [{ change: "Skip breaks against the bet.", goal: "losses", evidence: "3 trades, $330", confidence: "low" }],
  },
};

test("opens with the short review and saves it to Learnings on request", async () => {
  const { fn, calls } = stubFetch({ "/api/postmortem/run": view, "/api/postmortem/save": { saved: 2 } });
  vi.stubGlobal("fetch", fn);
  render(<PostMortemModal onClose={() => {}} />);
  expect(await screen.findByText("INTC, MRVL and COIN longs lost $330.")).toBeInTheDocument();
  expect(screen.getByText("Fake-out breaks against the bet.")).toBeInTheDocument();
  expect(screen.getByText("Day shorts did best.")).toBeInTheDocument();
  expect(screen.getByText("Skip breaks against the bet.")).toBeInTheDocument();
  expect(screen.queryByRole("table")).toBeNull(); // no trade-level rows
  fireEvent.click(screen.getByRole("button", { name: "Save to Learnings" }));
  expect(await screen.findByRole("button", { name: "Saved to Learnings" })).toBeDisabled();
  expect(calls.some((c) => String(c.url).includes("/api/postmortem/save"))).toBe(true);
});

test("explains why it cannot run while the market is open", async () => {
  const open = () => new Response(JSON.stringify({ detail: "The market is open. Run the post-mortem after 4:00 PM New York time." }), { status: 409, headers: { "content-type": "application/json" } });
  vi.stubGlobal("fetch", stubFetch({ "/api/postmortem/run": open }).fn);
  render(<PostMortemModal onClose={() => {}} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("The market is open");
});
