import { expect, test } from "vitest";
import type { PaperRow } from "../api/types";
import { closedIn, dailySummary } from "./dailySummary";

const row = (over: Partial<PaperRow>): PaperRow => ({ id: 1, symbol: "A", side: "long", style: "swing", source: "strategy", setup: null, qty: 1, entry: "10", stop: "9", target: "12", risk_usd: "1", opened_at: "2026-11-20T15:00:00Z", state: "open", exit_price: null, closed_at: null, pnl: null, r_multiple: null, price: "10", ...over } as PaperRow);

test("a day counts what was placed, what closed and what is still open", () => {
  const out = dailySummary(
    [row({ id: 1, pnl: "3.50" })],
    [row({ id: 2, state: "target", closed_at: "2026-11-20T18:00:00Z", pnl: "12" }), row({ id: 3, state: "target", opened_at: "2026-11-19T15:00:00Z", closed_at: "2026-11-20T19:00:00Z", pnl: "-5" })],
  );
  const d20 = out.find((d) => d.day === "2026-11-20")!;
  expect(d20).toMatchObject({ placed: 2, profit: 12, loss: -5, realized: 7, open: 1, unrealized: 3.5 });
  expect(out.find((d) => d.day === "2026-11-19")).toMatchObject({ placed: 1, realized: 0 });
  expect(out[0].day).toBe("2026-11-20");
});

test("closedIn keeps trades that closed inside the span", () => {
  const now = new Date("2026-11-20T20:00:00Z");
  const rows = [row({ id: 1, closed_at: "2026-11-20T18:00:00Z" }), row({ id: 2, closed_at: "2026-11-15T18:00:00Z" }), row({ id: 3, closed_at: "2026-10-01T18:00:00Z" })];
  expect(closedIn(rows, "today", now).map((r) => r.id)).toEqual([1]);
  expect(closedIn(rows, "week", now).map((r) => r.id)).toEqual([1, 2]);
  expect(closedIn(rows, "month", now).map((r) => r.id)).toEqual([1, 2]);
  expect(closedIn(rows, "all", now)).toHaveLength(3);
});
