import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { PostMortemDrawer } from "./PostMortem";

afterEach(() => { vi.unstubAllGlobals(); });

const view = {
  summary: { n: 6, total: "-646.67" }, saved: false, day: "2026-11-16",
  advice: {
    went_wrong: ["INTC, MRVL and COIN longs lost $330."], why: ["Fake-out breaks against the bet."], learnings: ["Day shorts did best."],
    suggestions: [{ change: "Skip breaks against the bet.", goal: "losses", evidence: "3 trades, $330", confidence: "low" }],
  },
};

test("shows what went wrong, why, what to learn and the suggestions; nothing is saved and no rule changes", async () => {
  const onClose = vi.fn();
  const { fn, calls } = stubFetch({ "/api/postmortem/run": view });
  vi.stubGlobal("fetch", fn);
  render(<PostMortemDrawer onClose={onClose} />);
  expect(await screen.findByText("INTC, MRVL and COIN longs lost $330.")).toBeInTheDocument();
  expect(screen.getByRole("dialog", { name: "Post-mortem" })).toBeInTheDocument();
  expect(screen.getByText("What did not go well")).toBeInTheDocument();
  expect(screen.getByText("Fake-out breaks against the bet.")).toBeInTheDocument();
  expect(screen.getByText("What to learn")).toBeInTheDocument();
  expect(screen.getByText("Day shorts did best.")).toBeInTheDocument();
  expect(screen.getByText("Skip breaks against the bet.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Save/ })).toBeNull();
  expect(screen.queryByRole("button", { name: /Apply/ })).toBeNull();
  expect(calls.some((c) => c.url.includes("/save"))).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(onClose).toHaveBeenCalled();
});

test("explains why it cannot run while the market is open", async () => {
  const open = () => new Response(JSON.stringify({ detail: "The market is open. Run the post-mortem after 4:00 PM New York time." }), { status: 409, headers: { "content-type": "application/json" } });
  vi.stubGlobal("fetch", stubFetch({ "/api/postmortem/run": open }).fn);
  render(<PostMortemDrawer onClose={() => {}} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("The market is open");
});

test("opens the kept review without asking again, and Run again asks for a fresh one", async () => {
  const kept = { ...view, ran_at: "2026-11-17T22:00:00Z", cached: true };
  const f = stubFetch({ "/api/postmortem/latest": kept, "/api/postmortem/run": { ...view, cached: false } });
  vi.stubGlobal("fetch", f.fn);
  render(<PostMortemDrawer onClose={() => {}} />);
  expect(await screen.findByText("INTC, MRVL and COIN longs lost $330.")).toBeInTheDocument();
  expect(screen.getByText(/kept, not asked again/)).toBeInTheDocument();
  expect(f.calls.some((c) => c.url.includes("/postmortem/run"))).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Run again" }));
  await vi.waitFor(() => expect(f.calls.some((c) => c.url === "/api/postmortem/run?force=true")).toBe(true));
});
