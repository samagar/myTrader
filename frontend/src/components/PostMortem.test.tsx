import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { PostMortemModal } from "./PostMortem";

afterEach(() => { vi.unstubAllGlobals(); });

const view = {
  summary: { n: 6, total: "-646.67" }, saved: false, day: "2026-11-16",
  advice: {
    went_wrong: ["INTC, MRVL and COIN longs lost $330."], why: ["Fake-out breaks against the bet."], learnings: ["Day shorts did best."],
    suggestions: [
      { change: "Skip breaks against the bet.", goal: "losses", evidence: "3 trades, $330", confidence: "low", rule: { key: "orb_direction", label: "Direction rule", value: "true", from: "off", to: "on" } },
      { change: "Avoid the first minute.", goal: "losses", evidence: "x", confidence: "low", rule: null },
    ],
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

test("each suggestion can be applied or skipped on its own, and the chat can propose a change", async () => {
  const rules = { rules: [], log: [], change: { key: "orb_direction" } };
  const { fn, calls } = stubFetch({
    "/api/postmortem/run": view,
    "/api/autopilot/rules": rules,
    "/api/postmortem/chat": { reply: "A narrower cap would have skipped INTC.", proposals: [{ key: "orb_max_width_pct", label: "Widest range", value: "2", from: "4%", to: "2%", reason: "Wide ranges failed." }] },
  });
  vi.stubGlobal("fetch", fn);
  render(<PostMortemModal onClose={() => {}} />);
  expect(await screen.findByText("Skip breaks against the bet.")).toBeInTheDocument();
  expect(screen.getByText(/Not a setting yet/)).toBeInTheDocument(); // the second one has no rule behind it
  fireEvent.click(screen.getByRole("button", { name: /Apply: Direction rule off → on/ }));
  expect(await screen.findByText("Applied: on")).toBeInTheDocument();
  const post = calls.find((c) => c.url.includes("/api/autopilot/rules") && c.init?.method === "POST");
  expect(JSON.parse(String(post?.init?.body))).toMatchObject({ key: "orb_direction", value: "true" });

  fireEvent.change(screen.getByLabelText("Ask about this review"), { target: { value: "Should we cap the range?" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("A narrower cap would have skipped INTC.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Skip" }));
  expect(screen.getByText("Skipped")).toBeInTheDocument();
  expect(calls.filter((c) => c.url.includes("/api/autopilot/rules") && c.init?.method === "POST").length).toBe(1); // skipping changes nothing
});
