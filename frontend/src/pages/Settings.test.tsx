import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import { live, status, stubFetch } from "../test-fixtures";
import { Settings } from "./Settings";

const settings = {
  goals: { daily_pct: "2", weekly_pct: "10", monthly_pct: "40" },
  risk: { daily_loss_limit_pct: "1", pdt_warn_equity: "27500" },
  alerts: { max_per_hour: 6, cooldown_minutes: 30, quiet_start: null, quiet_end: null },
  signals: { paper_mode: true },
  ai: { monthly_budget_usd: "20", warn_pct: 80, pause_pct: 100, prices: {} },
};
const usage = (over = {}) => ({
  today: "0", week: "0", month: "0", by_feature: {}, by_model: {}, budget_usd: "20",
  budget_used_pct: "0", can_spend: "ok", ...over,
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function setup(routes: Record<string, unknown> = {}, liveOver = {}) {
  const stub = stubFetch({ "/api/settings": settings, "/api/ai/usage": usage(), ...routes });
  vi.stubGlobal("fetch", stub.fn);
  render(<Settings live={live(liveOver)} />);
  return stub;
}

const field = async (name: RegExp) => (await screen.findByLabelText(name)) as HTMLInputElement;

describe("goals and risk form", () => {
  test("loads the current values into labelled fields", async () => {
    setup();
    expect((await field(/daily goal/i)).value).toBe("2");
    expect((await field(/daily loss limit/i)).value).toBe("1");
  });

  test("rejects a non-positive goal before sending", async () => {
    const { calls } = setup();
    fireEvent.change(await field(/daily goal/i), { target: { value: "-1" } });
    fireEvent.click(screen.getByRole("button", { name: /save goals and risk/i }));
    expect(await screen.findByText(/daily goal must be a number above 0/i)).toBeInTheDocument();
    expect(calls.some((c) => c.init?.method === "PATCH")).toBe(false);
  });

  test("saves with PATCH and confirms", async () => {
    const { calls } = setup({ "/api/settings": (init?: RequestInit) =>
      new Response(JSON.stringify(settings), { status: init?.method === "PATCH" ? 200 : 200 }) });
    fireEvent.change(await field(/daily goal/i), { target: { value: "1.5" } });
    fireEvent.click(screen.getByRole("button", { name: /save goals and risk/i }));
    await waitFor(() => expect(calls.some((c) => c.init?.method === "PATCH")).toBe(true));
    const patch = calls.find((c) => c.init?.method === "PATCH")!;
    expect(JSON.parse(String(patch.init!.body)).goals.daily_pct).toBe("1.5");
    expect(await screen.findByText(/goals and risk saved/i)).toBeInTheDocument();
  });

  test("shows the server's error text on 422", async () => {
    setup({ "/api/settings": (init?: RequestInit) =>
      init?.method === "PATCH"
        ? new Response(JSON.stringify({ detail: [{ loc: ["goals", "daily_pct"], msg: "Input should be greater than 0" }] }), { status: 422 })
        : new Response(JSON.stringify(settings)) });
    fireEvent.click(await screen.findByRole("button", { name: /save goals and risk/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Input should be greater than 0");
  });
});

describe("alerts form", () => {
  test("quiet hours need both or neither", async () => {
    const { calls } = setup();
    fireEvent.change(await field(/quiet hours start/i), { target: { value: "22:00" } });
    fireEvent.click(screen.getByRole("button", { name: /save alerts/i }));
    expect(await screen.findByText(/set both quiet hours times, or leave both empty/i)).toBeInTheDocument();
    expect(calls.some((c) => c.init?.method === "PATCH")).toBe(false);
  });

  test("both quiet times are sent together", async () => {
    const { calls } = setup();
    fireEvent.change(await field(/quiet hours start/i), { target: { value: "22:00" } });
    fireEvent.change(await field(/quiet hours end/i), { target: { value: "07:00" } });
    fireEvent.click(screen.getByRole("button", { name: /save alerts/i }));
    await waitFor(() => expect(calls.some((c) => c.init?.method === "PATCH")).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.init?.method === "PATCH")!.init!.body));
    expect(body.alerts).toMatchObject({ quiet_start: "22:00", quiet_end: "07:00", max_per_hour: 6 });
  });

  test("rejects a fractional alert limit", async () => {
    setup();
    fireEvent.change(await field(/alerts per hour/i), { target: { value: "2.5" } });
    fireEvent.click(screen.getByRole("button", { name: /save alerts/i }));
    expect(await screen.findByText(/alerts per hour must be a whole number/i)).toBeInTheDocument();
  });
});

describe("AI usage", () => {
  test("empty state when nothing has been spent", async () => {
    setup();
    expect(await screen.findByText(/no ai calls yet/i)).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: /ai budget/i })).toHaveAttribute("aria-valuenow", "0");
  });

  test("warn state says so in words", async () => {
    setup({ "/api/ai/usage": usage({ month: "17", budget_used_pct: "85", can_spend: "warn", by_feature: { brief: "17" } }) });
    expect(await screen.findByText(/nearing the monthly budget/i)).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: /ai budget/i })).toHaveAttribute("aria-valuenow", "85");
  });

  test("paused state says AI calls are paused", async () => {
    setup({ "/api/ai/usage": usage({ month: "20", budget_used_pct: "100", can_spend: "paused", by_feature: { brief: "20" } }) });
    expect(await screen.findByText(/ai calls are paused/i)).toBeInTheDocument();
  });

  test("a failed read shows a dash, not $0", async () => {
    setup({ "/api/ai/usage": undefined });
    expect(await screen.findByText(/couldn't read ai usage/i)).toBeInTheDocument();
  });
});

describe("data sources and safeguards", () => {
  test("lists each source with its state in words", async () => {
    setup({}, { status: status("down") });
    const list = await screen.findByRole("list", { name: /data sources/i });
    expect(within(list).getByText(/robinhood/i, { selector: "strong" })).toBeInTheDocument();
    expect(list).toHaveTextContent(/down/i);
  });

  test("last-synced time shows when Robinhood is down", async () => {
    setup({}, { status: status("down") });
    expect(await screen.findByText(/last synced 10:13 AM ET/i)).toBeInTheDocument();
  });

  test("Robinhood reauth shows the command and the I've signed in button", async () => {
    setup({}, { status: status("reauth") });
    expect(await screen.findByRole("button", { name: "I've signed in" })).toBeInTheDocument();
    expect(screen.getByText("python -m mytrader.robinhood_login")).toBeInTheDocument();
  });

  test("safeguards note covers token, $0 account, approvals and revoking", async () => {
    setup();
    const note = await screen.findByRole("region", { name: /safeguards/i });
    expect(note).toHaveTextContent(/isn't read-only/i);
    expect(note).toHaveTextContent(/\$0/);
    expect(note).toHaveTextContent(/trade approvals/i);
    expect(note).toHaveTextContent(/disconnect in the Robinhood app/i);
  });
});


describe("paper mode", () => {
  const settings = {
    goals: { daily_pct: "2", weekly_pct: "10", monthly_pct: "40" },
    risk: { daily_loss_limit_pct: "1", pdt_warn_equity: "27500" },
    alerts: { max_per_hour: 6, cooldown_minutes: 30, quiet_start: null, quiet_end: null },
    signals: { paper_mode: true },
    ai: { monthly_budget_usd: "20", warn_pct: 80, pause_pct: 100 },
  };

  test("leaving paper mode needs a confirmation", async () => {
    const stub = stubFetch({ "/api/settings": settings });
    vi.stubGlobal("fetch", stub.fn);
    vi.stubGlobal("confirm", () => false);
    render(<Settings live={live()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Switch to real signals" }));
    expect(stub.calls.some((c) => c.init?.method === "PATCH")).toBe(false);
    vi.unstubAllGlobals();
  });
});
