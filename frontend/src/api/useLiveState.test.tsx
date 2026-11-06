import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { useLiveState } from "./useLiveState";

class MockSocket {
  static instances: MockSocket[] = [];
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(public url: string) {
    MockSocket.instances.push(this);
  }
  open() {
    this.onopen?.();
  }
  message(obj: unknown) {
    this.onmessage?.({ data: JSON.stringify(obj) });
  }
  serverClose() {
    this.onclose?.();
  }
  close() {
    this.closed = true;
    this.onclose?.();
  }
}

const portfolio = { equity: "50650", is_stale: false, positions: [] };

beforeEach(() => {
  vi.useFakeTimers();
  MockSocket.instances = [];
  vi.stubGlobal("WebSocket", MockSocket);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("useLiveState", () => {
  test("connects to /ws on this host and fills state from messages", () => {
    const { result } = renderHook(() => useLiveState());
    expect(MockSocket.instances).toHaveLength(1);
    expect(MockSocket.instances[0].url).toBe(`ws://${window.location.host}/ws`);
    expect(result.current.connected).toBe(false);
    act(() => MockSocket.instances[0].open());
    expect(result.current.connected).toBe(false); // open alone proves nothing about the numbers
    act(() => MockSocket.instances[0].message({ type: "portfolio", data: portfolio }));
    expect(result.current.connected).toBe(true);
    expect(result.current.portfolio?.equity).toBe("50650");
  });

  test("a reconnected socket is not live until it delivers a message", async () => {
    const { result } = renderHook(() => useLiveState());
    act(() => MockSocket.instances[0].open());
    act(() => MockSocket.instances[0].message({ type: "portfolio", data: portfolio }));
    act(() => MockSocket.instances[0].serverClose());
    await act(async () => void (await vi.advanceTimersByTimeAsync(1000)));
    act(() => MockSocket.instances[1].open());
    expect(result.current.connected).toBe(false);
    act(() => MockSocket.instances[1].message({ type: "status", data: {} }));
    expect(result.current.connected).toBe(true);
  });

  test("ignores malformed and unknown messages", () => {
    const { result } = renderHook(() => useLiveState());
    act(() => MockSocket.instances[0].open());
    act(() => MockSocket.instances[0].onmessage?.({ data: "not json" }));
    act(() => MockSocket.instances[0].message({ type: "mystery", data: 1 }));
    expect(result.current.portfolio).toBeNull();
    expect(result.current.connected).toBe(false);
    act(() => MockSocket.instances[0].message({ type: "goals", data: {} }));
    expect(result.current.connected).toBe(true);
  });

  test("reconnects after the socket closes", async () => {
    renderHook(() => useLiveState());
    act(() => MockSocket.instances[0].open());
    act(() => MockSocket.instances[0].serverClose());
    expect(MockSocket.instances).toHaveLength(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(MockSocket.instances).toHaveLength(2);
  });

  test("backs off between failed attempts and resets after a good connection", async () => {
    renderHook(() => useLiveState());
    act(() => MockSocket.instances[0].serverClose()); // never opened
    await act(async () => void (await vi.advanceTimersByTimeAsync(1000)));
    expect(MockSocket.instances).toHaveLength(2);
    act(() => MockSocket.instances[1].serverClose());
    await act(async () => void (await vi.advanceTimersByTimeAsync(1000)));
    expect(MockSocket.instances).toHaveLength(2); // second wait is longer than one second
    await act(async () => void (await vi.advanceTimersByTimeAsync(1000)));
    expect(MockSocket.instances).toHaveLength(3);
    act(() => MockSocket.instances[2].open());
    act(() => MockSocket.instances[2].message({ type: "status", data: {} }));
    act(() => MockSocket.instances[2].serverClose());
    await act(async () => void (await vi.advanceTimersByTimeAsync(1000)));
    expect(MockSocket.instances).toHaveLength(4); // back to one second
  });

  test("shows disconnected rather than old numbers as live", () => {
    const { result } = renderHook(() => useLiveState());
    act(() => MockSocket.instances[0].open());
    act(() => MockSocket.instances[0].message({ type: "portfolio", data: portfolio }));
    act(() => MockSocket.instances[0].serverClose());
    expect(result.current.connected).toBe(false);
    // the last numbers are kept so the page can show them as stale, not blank
    expect(result.current.portfolio?.equity).toBe("50650");
  });

  test("stops and does not reconnect after unmount", async () => {
    const { unmount } = renderHook(() => useLiveState());
    const first = MockSocket.instances[0];
    unmount();
    expect(first.closed).toBe(true);
    await act(async () => void (await vi.advanceTimersByTimeAsync(60000)));
    expect(MockSocket.instances).toHaveLength(1);
  });
});
