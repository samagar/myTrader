import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ChatDock } from "./ChatDock";

beforeEach(() => sessionStorage.clear());
afterEach(() => {
  vi.unstubAllGlobals();
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const note = { id: 5, created_at: "2026-11-10T15:00:00Z", text: "Wait for the first 15 minutes", symbol: null, source: "manual" };

test("the chat button is always there and opens the chat", () => {
  render(<ChatDock tab="trade" symbol={null} />);
  expect(screen.queryByRole("dialog", { name: "Ask Sonnet" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Ask Sonnet" }));
  expect(screen.getByRole("dialog", { name: "Ask Sonnet" })).toBeInTheDocument();
  expect(screen.getByText("Your trades, learnings, or anything")).toBeInTheDocument();
});

test("a question sends the conversation and the stock being looked at, and shows the answer", async () => {
  const f = vi.fn().mockResolvedValue(json({ reply: "Under $97.", saved: [] }));
  vi.stubGlobal("fetch", f);
  render(<ChatDock tab="trade" symbol="AAA" />);
  fireEvent.click(screen.getByRole("button", { name: "Ask Sonnet" }));
  expect(screen.getByText("Looking at AAA")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Your message"), { target: { value: "Where is the stop?" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("Under $97.")).toBeInTheDocument();
  const body = JSON.parse(f.mock.calls[0][1].body);
  expect(body.symbol).toBe("AAA");
  expect(body.messages).toEqual([{ role: "user", content: "Where is the stop?" }]);
});

test("a learning Sonnet saved shows a saved mark", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ reply: "Done, I saved it.", saved: [note] })));
  render(<ChatDock tab="learn" symbol={null} />);
  fireEvent.click(screen.getByRole("button", { name: "Ask Sonnet" }));
  fireEvent.change(screen.getByLabelText("Your message"), { target: { value: "Record a learning: wait for the first 15 minutes" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("✓ Saved to Learning")).toBeInTheDocument();
});

test("/learn saves a note directly, without asking Sonnet", async () => {
  const f = vi.fn().mockResolvedValue(json(note));
  vi.stubGlobal("fetch", f);
  render(<ChatDock tab="learn" symbol={null} />);
  fireEvent.click(screen.getByRole("button", { name: "Ask Sonnet" }));
  fireEvent.change(screen.getByLabelText("Your message"), { target: { value: "/learn Wait for the first 15 minutes" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("Saved to your learnings.")).toBeInTheDocument();
  expect(f.mock.calls[0][0]).toBe("/api/learn/notes");
  expect(JSON.parse(f.mock.calls[0][1].body).text).toBe("Wait for the first 15 minutes");
});

test("an answer can be edited and saved as a learning", async () => {
  const f = vi.fn()
    .mockResolvedValueOnce(json({ reply: "Chasing the first candle usually costs you.", saved: [] }))
    .mockResolvedValueOnce(json({ ...note, id: 6, text: "Do not chase the first candle" }));
  vi.stubGlobal("fetch", f);
  render(<ChatDock tab="trade" symbol={null} />);
  fireEvent.click(screen.getByRole("button", { name: "Ask Sonnet" }));
  fireEvent.change(screen.getByLabelText("Your message"), { target: { value: "Why do I lose?" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  fireEvent.click(await screen.findByRole("button", { name: /Save as learning/ }));
  fireEvent.change(screen.getByLabelText("Learning to save"), { target: { value: "Do not chase the first candle" } });
  fireEvent.click(screen.getByRole("button", { name: "Save learning" }));
  await waitFor(() => expect(screen.getByText("✓ Saved to Learning")).toBeInTheDocument());
  expect(JSON.parse(f.mock.calls[1][1].body).text).toBe("Do not chase the first candle");
});

test("a refusal from the server is shown", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail: "Add an Anthropic key in Settings to chat with Sonnet." }, 409)));
  render(<ChatDock tab="trade" symbol={null} />);
  fireEvent.click(screen.getByRole("button", { name: "Ask Sonnet" }));
  fireEvent.change(screen.getByLabelText("Your message"), { target: { value: "hi" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Anthropic key");
  expect(within(screen.getByRole("dialog", { name: "Ask Sonnet" })).getByText(/never dollar amounts/)).toBeInTheDocument();
});
