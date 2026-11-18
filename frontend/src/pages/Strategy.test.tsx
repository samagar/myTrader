import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { Strategy } from "./Strategy";

afterEach(() => { vi.unstubAllGlobals(); });

const account = { start_balance: "20000", equity: "20120.00", cash: "15000.00", realized: "-163.00", unrealized: "120.00", open: [], closed: [], stats: { trades: 8, win_rate: "0.375", expectancy_r: "-0.2" } };
const day = {
  day: "2026-11-12", status: "executed", summary: "Take the strongest idea.", note: "",
  plan: { trades: [{ symbol: "AAA", side: "long", style: "swing", stop: "48", target: "54", reason: "Trend with volume." }], closes: [] },
  results: [{ action: "open", symbol: "AAA", ok: true, trade_id: 7, qty: 100, entry: "50.00", note: "Trend with volume." }],
  created_at: "2026-11-12T14:16:00Z", executed_at: "2026-11-12T14:31:00Z",
};
const view = { enabled: true, unavailable: null, account, days: [day] };
const rules = { rules: [
  { key: "orb_direction", label: "Day trades enter only in Sonnet's direction", kind: "bool", value: "on", default: "on", changed: false },
  { key: "orb_minutes", label: "Minutes of opening range to wait", kind: "number", value: "10min", default: "10min", changed: false },
], log: [] };
const routes = { "/api/autopilot": view, "/api/autopilot/rules": rules, "/api/learn/notes": [] };

test("shows the active strategy with its real numbers, today's plan and the rules", async () => {
  vi.stubGlobal("fetch", stubFetch(routes).fn);
  render(<Strategy />);
  expect(await screen.findByText("Take the strongest idea.")).toBeInTheDocument();
  expect(screen.getByText("Opening range plus trend")).toBeInTheDocument();
  expect(screen.getByText("38%")).toBeInTheDocument();
  expect(screen.getByText(/100 shares at \$50.00/)).toBeInTheDocument();
  expect(await screen.findByLabelText("Minutes of opening range to wait")).toHaveValue(10);
  expect(screen.getByText(/Only 8 closed trades so far/)).toBeInTheDocument();
});

test("a missing key is explained, and there are no manual plan or order buttons", async () => {
  vi.stubGlobal("fetch", stubFetch({ ...routes, "/api/autopilot": { ...view, unavailable: "Add an Anthropic key (ANTHROPIC_API_KEY in .env) so Sonnet can make the calls." } }).fn);
  render(<Strategy />);
  expect(await screen.findByRole("alert")).toHaveTextContent("ANTHROPIC_API_KEY");
  for (const name of [/Plan now/, /Place orders now/, /Pause/]) expect(screen.queryByRole("button", { name })).toBeNull();
  expect(screen.getByRole("button", { name: "Post-mortem" })).toBeInTheDocument();
});

test("changing a rule sends it and shows the new value", async () => {
  const next = { change: {}, rules: [{ ...rules.rules[0] }, { ...rules.rules[1], value: "15min", changed: true }], log: [] };
  const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
  const f = stubFetch({ ...routes, "/api/autopilot/rules": (init?: RequestInit) => json(init?.method === "POST" ? next : rules) });
  vi.stubGlobal("fetch", f.fn);
  render(<Strategy />);
  const input = await screen.findByLabelText("Minutes of opening range to wait");
  fireEvent.change(input, { target: { value: "15" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(f.calls.some((c) => c.init?.method === "POST" && c.url === "/api/autopilot/rules")).toBe(true));
  await waitFor(() => expect(screen.getByLabelText("Minutes of opening range to wait")).toHaveValue(15));
});
