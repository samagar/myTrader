import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { usePoll } from "./client";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
});

function Probe() {
  const v = usePoll<{ n: number }>("/api/x", 60_000);
  return <p>{v ? `got ${v.n}` : "waiting"}</p>;
}

test("a hidden tab does not poll, and catches up as soon as it is shown again", async () => {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
  const { fn, calls } = stubFetch({ "/api/x": { n: 7 } });
  vi.stubGlobal("fetch", fn);
  render(<Probe />);
  expect(calls.length).toBe(0);
  expect(screen.getByText("waiting")).toBeInTheDocument();
  Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
  act(() => { document.dispatchEvent(new Event("visibilitychange")); });
  await waitFor(() => expect(screen.getByText("got 7")).toBeInTheDocument());
  expect(calls.length).toBe(1);
});
