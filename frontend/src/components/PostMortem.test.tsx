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
const rules = { rules: [{ key: "orb_minutes", label: "Minutes of opening range", kind: "number", value: "15min", default: "10min", changed: true }], log: [] };

test("shows the four parts, the rules in force, and saves to Learnings only when asked", async () => {
  const { fn, calls } = stubFetch({ "/api/postmortem/run": view, "/api/postmortem/save": { saved: 4 }, "/api/autopilot/rules": rules });
  vi.stubGlobal("fetch", fn);
  render(<PostMortemModal onClose={() => {}} />);
  expect(await screen.findByText("INTC, MRVL and COIN longs lost $330.")).toBeInTheDocument();
  expect(screen.getByText("What did not go well")).toBeInTheDocument();
  expect(screen.getByText("Fake-out breaks against the bet.")).toBeInTheDocument();
  expect(screen.getByText("Day shorts did best.")).toBeInTheDocument();
  expect(screen.getByText("Skip breaks against the bet.")).toBeInTheDocument();
  expect(await screen.findByText("15min")).toBeInTheDocument(); // rules in force, open
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.queryByRole("button", { name: /Apply/ })).toBeNull(); // nothing here changes a rule
  expect(calls.some((c) => c.url.includes("/save"))).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Save to Learnings" }));
  expect(await screen.findByRole("button", { name: "Saved to Learnings" })).toBeDisabled();
});

test("Don't save closes the window without saving", async () => {
  const onClose = vi.fn();
  const { fn, calls } = stubFetch({ "/api/postmortem/run": view, "/api/autopilot/rules": rules });
  vi.stubGlobal("fetch", fn);
  render(<PostMortemModal onClose={onClose} />);
  fireEvent.click(await screen.findByRole("button", { name: "Don't save" }));
  expect(onClose).toHaveBeenCalled();
  expect(calls.some((c) => c.url.includes("/save"))).toBe(false);
});

test("explains why it cannot run while the market is open", async () => {
  const open = () => new Response(JSON.stringify({ detail: "The market is open. Run the post-mortem after 4:00 PM New York time." }), { status: 409, headers: { "content-type": "application/json" } });
  vi.stubGlobal("fetch", stubFetch({ "/api/postmortem/run": open }).fn);
  render(<PostMortemModal onClose={() => {}} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("The market is open");
});
