import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { CalendarDrawer, dayLabel, soonForMe } from "./CalendarDrawer";

afterEach(() => {
  vi.unstubAllGlobals();
});

const view = {
  as_of: "2026-11-17T15:00:00Z", days: 7,
  macro: [{ date: "2026-11-18", time: "8:30 AM", kind: "macro", title: "Retail Sales", detail: "forecast 0.1% · prior 0.8%" }],
  earnings: [{ date: "2026-11-17", time: "after the close", kind: "earnings", title: "NVIDIA Corporation", symbol: "NVDA", detail: "$3.8T company", mine: true }],
  ipos: [],
};

test("market-wide, earnings and IPOs are filters over one list, with your stocks marked", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/calendar": view }).fn);
  render(<CalendarDrawer onClose={() => {}} />);
  expect(await screen.findByText("Retail Sales")).toBeInTheDocument();
  expect(screen.getByText("NVDA")).toBeInTheDocument();
  expect(screen.getByText("yours")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /^Earnings/ }));
  expect(screen.queryByText("Retail Sales")).toBeNull();
  expect(screen.getByText("NVDA")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /^IPOs/ }));
  expect(screen.getByText("No IPOs expected in this window.")).toBeInTheDocument();
});

test("the 30-day button asks for a month", async () => {
  const f = stubFetch({ "/api/calendar": view });
  vi.stubGlobal("fetch", f.fn);
  render(<CalendarDrawer onClose={() => {}} />);
  await screen.findByText("Retail Sales");
  fireEvent.click(screen.getByRole("button", { name: "Next 30 days" }));
  await waitFor(() => expect(f.calls.some((c) => c.url === "/api/calendar?days=30")).toBe(true));
});

test("day labels and the heads-up for your own earnings", () => {
  const now = new Date(2026, 10, 17, 10);
  expect(dayLabel("2026-11-17", now)).toBe("Today");
  expect(dayLabel("2026-11-18", now)).toBe("Tomorrow");
  expect(dayLabel("2026-11-20", now)).toMatch(/Fri/);
  expect(soonForMe(view as never, now)).toBe(true);
  expect(soonForMe({ ...view, earnings: [{ ...view.earnings[0], mine: false }] } as never, now)).toBe(false);
  expect(soonForMe(null, now)).toBe(false);
});
