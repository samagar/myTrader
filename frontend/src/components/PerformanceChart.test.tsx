import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { MarketPulse } from "./MarketPulse";
import { PerformanceChart, normalize } from "./PerformanceChart";

afterEach(() => { vi.unstubAllGlobals(); });

test("values become percent change from the first point", () => {
  const out = normalize([{ t: "2026-11-01T15:00:00Z", v: "100" }, { t: "2026-11-02T15:00:00Z", v: 110 }, { t: "2026-11-03T15:00:00Z", v: "99" }]);
  expect(out.map((p) => Number(p.p.toFixed(2)))).toEqual([0, 10, -1]);
  expect(normalize([])).toEqual([]);
});

test("the chart draws the portfolio and the index and refetches when the range changes", async () => {
  const market = { symbol: "SPY", range: "1M", points: [{ t: "2026-10-14T15:00:00Z", v: 500 }, { t: "2026-11-13T15:00:00Z", v: 510 }] };
  const folio = { range: "1M", since: "2026-11-06T14:30:00Z", points: [{ t: "2026-11-06T14:30:00Z", v: "100000" }, { t: "2026-11-13T15:00:00Z", v: "101500" }] };
  const { fn, calls } = stubFetch({ "/api/history/market": market, "/api/history/portfolio": folio });
  vi.stubGlobal("fetch", fn);
  render(<PerformanceChart />);
  expect(await screen.findByText("+2.00%")).toBeInTheDocument(); // the index
  expect(screen.getByText("+1.50%")).toBeInTheDocument(); // the portfolio
  expect(screen.getByText(/history starts Nov 6, 2026/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "1Y" }));
  await screen.findByRole("img");
  expect(calls.some((c) => c.url.includes("range=1Y"))).toBe(true);
});

test("the market badge says up or down with the average move", async () => {
  const rows = [{ symbol: "SPY", name: "S&P", price: "500", change_pct: "-0.9" }, { symbol: "QQQ", name: "Nasdaq", price: "400", change_pct: "-1.2" }, { symbol: "DIA", name: "Dow", price: "300", change_pct: "-0.6" }];
  vi.stubGlobal("fetch", stubFetch({ "/api/markets": rows }).fn);
  render(<MarketPulse />);
  expect(await screen.findByText("Market down")).toBeInTheDocument();
  expect(screen.getByText("−0.90%")).toBeInTheDocument();
});
