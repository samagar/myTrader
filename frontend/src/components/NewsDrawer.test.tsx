import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { NewsDrawer } from "./NewsDrawer";

afterEach(() => {
  vi.unstubAllGlobals();
});

const item = (id: string, category: string, title: string) => ({ id, category, title, source: "NPR", url: "https://example.com/" + id, ts: new Date().toISOString(), catalyst: null, lean: "neutral", symbols: [], summary: "" });

test("US and Financial are on by default; World and My stocks can be added", async () => {
  const f = stubFetch({ "/api/news": [item("1", "us", "Congress votes"), item("2", "financial", "Fed holds rates")] });
  vi.stubGlobal("fetch", f.fn);
  render(<NewsDrawer onClose={() => {}} />);
  expect(await screen.findByText("Congress votes")).toBeInTheDocument();
  expect(f.calls[0].url).toBe("/api/news?feeds=us,financial");
  expect(screen.getByRole("button", { name: "US" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "World" })).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(screen.getByRole("button", { name: "World" }));
  await waitFor(() => expect(f.calls.some((c) => c.url === "/api/news?feeds=us,financial,world")).toBe(true));
});

test("at least one feed stays selected", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/news": [] }).fn);
  render(<NewsDrawer onClose={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "US" }));
  fireEvent.click(screen.getByRole("button", { name: "Financial" }));
  expect(screen.getByRole("button", { name: "Financial" })).toHaveAttribute("aria-pressed", "true");
});

test("a story marked read goes away, and can be shown again", async () => {
  localStorage.clear();
  vi.stubGlobal("fetch", stubFetch({ "/api/news": [item("1", "us", "Congress votes"), item("2", "us", "Storm lands")] }).fn);
  render(<NewsDrawer onClose={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Mark read: Congress votes" }));
  expect(screen.queryByText("Congress votes")).toBeNull();
  expect(screen.getByText("Storm lands")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /1 read hidden/ }));
  expect(screen.getByText("Congress votes")).toBeInTheDocument();
});

test("Top 5 today asks for each tag's biggest stories and groups them under the tag", async () => {
  const f = stubFetch({
    "/api/news": [item("t1", "us", "Budget talks resume"), item("t2", "us", "Senate passes bill"), item("t3", "financial", "Bond yields climb")],
  });
  vi.stubGlobal("fetch", f.fn);
  render(<NewsDrawer onClose={() => {}} />);
  await screen.findByText("Budget talks resume");
  expect(screen.queryByText("US · top 5 today")).toBeNull(); // off by default
  fireEvent.click(screen.getByRole("button", { name: "Top 5 today" }));
  await waitFor(() => expect(f.calls.some((c) => c.url === "/api/news?feeds=us,financial&top=5")).toBe(true));
  expect(await screen.findByText("US · top 5 today")).toBeInTheDocument();
  expect(screen.getByText("Financial · top 5 today")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Top 5 today" })).toHaveAttribute("aria-pressed", "true");
});
