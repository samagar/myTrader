import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { AccountsModal } from "./AccountsModal";

afterEach(() => { vi.unstubAllGlobals(); });

const accts = {
  month: "2026-11-01", all: {}, day: {}, regular: {}, calendar: [], month_gain: null, month_gain_pct: null,
  accounts: [
    { id: "••2861", kind: "day", name: "Joint", equity: "1932.60", day_change: "-12.40", day_pct: "-0.6", realized: null, unrealized: null },
    { id: "••7733", kind: "regular", name: "IRA", equity: "16687.80", day_change: "20.10", day_pct: "0.1", realized: null, unrealized: null },
  ],
};
const paper = { start_balance: "20000", equity: "20150.00", cash: "20000", realized: "0", unrealized: "150", open: [], closed: [], stats: { trades: 0, win_rate: null, expectancy_r: null } };
const autopilot = { enabled: true, unavailable: null, days: [], account: { ...paper, start_balance: "20000", equity: "19090.00" } };

test("one modal shows the real accounts to name and classify, and the practice accounts with their base value", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/accounts": accts, "/api/paper": paper, "/api/autopilot": autopilot, "/api/accounts/kind": accts }).fn);
  render(<AccountsModal onClose={() => {}} />);
  const dialog = screen.getByRole("dialog", { name: "Accounts" });
  const real = await within(dialog).findByRole("region", { name: "Real accounts" });
  expect(await within(real).findByLabelText("Name for account ••2861")).toHaveValue("Joint");
  expect(within(real).getByText("$1,932.60")).toBeInTheDocument();
  const practice = within(dialog).getByRole("region", { name: "Practice accounts" });
  expect(await within(practice).findByLabelText("Manual practice base value")).toHaveValue("20000");
  expect(within(practice).getByLabelText("Autopilot base value")).toHaveValue("20000");
  expect(within(practice).getByText("$20,150.00")).toBeInTheDocument();
});

test("a real account can be marked as a Day account, and a practice base value can be changed", async () => {
  const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
  const f = stubFetch({ "/api/accounts": accts, "/api/paper": paper, "/api/autopilot": autopilot, "/api/accounts/kind": accts, "/api/paper/base": () => json({ ...paper, start_balance: "30000" }) });
  vi.stubGlobal("fetch", f.fn);
  render(<AccountsModal onClose={() => {}} />);
  const kind = await screen.findByRole("group", { name: "Type of account ••7733" });
  fireEvent.click(within(kind).getByRole("button", { name: "Day trading" }));
  await waitFor(() => expect(JSON.parse(String(f.calls.find((c) => c.url === "/api/accounts/kind")?.init?.body))).toEqual({ id: "••7733", kind: "day" }));
  const input = await screen.findByLabelText("Manual practice base value");
  fireEvent.change(input, { target: { value: "30000" } });
  fireEvent.click(within(input.closest("li") as HTMLElement).getByRole("button", { name: "Set" }));
  await waitFor(() => expect(JSON.parse(String(f.calls.find((c) => c.url === "/api/paper/base")?.init?.body))).toEqual({ balance: "30000" }));
  expect(await screen.findByText(/Trades were left as they are/)).toBeInTheDocument();
});

test("while the accounts are still loading, shimmering placeholders stand in for them", async () => {
  let release: (v: Response) => void = () => {};
  const slow = () => new Promise<Response>((r) => { release = r; });
  vi.stubGlobal("fetch", stubFetch({ "/api/accounts": slow, "/api/paper": slow, "/api/autopilot": slow }).fn);
  render(<AccountsModal onClose={() => {}} />);
  expect(screen.getByRole("dialog", { name: "Accounts" })).toBeInTheDocument();
  expect(screen.getByRole("status", { name: "Loading your accounts" })).toBeInTheDocument();
  expect(screen.getByRole("status", { name: "Loading the practice accounts" })).toBeInTheDocument();
  release(new Response("{}"));
});
