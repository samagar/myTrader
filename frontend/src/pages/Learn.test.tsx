import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { Learn } from "./Learn";

afterEach(() => {
  vi.unstubAllGlobals();
});

test("shows today's lesson and the topic filter narrows the list", () => {
  vi.stubGlobal("fetch", stubFetch({}).fn);
  render(<Learn />);
  expect(screen.getByRole("region", { name: "Today's lesson" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Tax" }));
  const list = screen.getByRole("list", { name: "All lessons" });
  expect(list).toHaveTextContent("wash-sale");
  expect(list).not.toHaveTextContent("RSI");
  fireEvent.click(screen.getByRole("button", { name: /tax-loss harvesting/i }));
  expect(screen.getAllByText(/30 days before or after/i).length).toBeGreaterThan(0);
});
