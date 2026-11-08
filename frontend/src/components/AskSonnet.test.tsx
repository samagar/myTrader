import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { AskSonnet } from "./AskSonnet";

afterEach(() => {
  vi.unstubAllGlobals();
});

test("a follow-up sends the whole conversation and shows the answer", async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ reply: "Wait for a close above $100." }), { status: 200, headers: { "content-type": "application/json" } }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ reply: "Under $97." }), { status: 200, headers: { "content-type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  render(<AskSonnet symbol="AAA" />);
  fireEvent.click(screen.getByRole("button", { name: "Is this worth taking?" }));
  expect(await screen.findByText("Wait for a close above $100.")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "Where is the stop?" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("Under $97.")).toBeInTheDocument();
  const body = JSON.parse(fetchMock.mock.calls[1][1].body);
  expect(body.symbol).toBe("AAA");
  expect(body.messages.map((m: { role: string }) => m.role)).toEqual(["user", "assistant", "user"]);
});

test("a refusal from the server is shown", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Add an Anthropic key in Settings to chat with Sonnet." }), { status: 409, headers: { "content-type": "application/json" } })));
  render(<AskSonnet symbol="AAA" />);
  fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "hi" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Anthropic key");
});
