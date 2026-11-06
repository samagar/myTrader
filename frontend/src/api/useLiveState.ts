import { useEffect, useState } from "react";
import type { LiveMessage, LiveState } from "./types";

const FIRST_DELAY_MS = 1000;
const MAX_DELAY_MS = 30000;
const TYPES = ["portfolio", "goals", "regime", "status", "signals", "guard", "in_play"];

const EMPTY: LiveState = {
  portfolio: null, goals: null, regime: null, status: null, signals: null, guard: null, in_play: null,
  connected: false,
};

function socketUrl(): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}/ws`;
}

function parse(raw: unknown): LiveMessage | null {
  try {
    const m = JSON.parse(String(raw));
    return m && TYPES.includes(m.type) ? (m as LiveMessage) : null;
  } catch {
    return null;
  }
}

/**
 * The full state arrives on connect, then updates as they happen. When the socket drops the
 * last data stays, but `connected` goes false at once, and stays false after a reconnect until the first valid
 * message arrives, so the page never passes old numbers off as live.
 * Reconnects wait 1s, then double up to 30s; a socket that delivered a message resets the wait.
 */
export function useLiveState(): LiveState {
  const [state, setState] = useState<LiveState>(EMPTY);

  useEffect(() => {
    let stopped = false;
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let delay = FIRST_DELAY_MS;

    const connect = () => {
      const ws = new WebSocket(socketUrl());
      socket = ws;
      // An open socket has not yet sent anything, so the numbers held from before are still old.
      // The page counts as live from the first valid message, which is when they are replaced.
      ws.onmessage = (e) => {
        if (socket !== ws) return;
        const m = parse(e.data);
        if (!m) return;
        delay = FIRST_DELAY_MS;
        setState((s) => ({ ...s, [m.type]: m.data, connected: true }));
      };
      ws.onclose = () => {
        if (socket !== ws || stopped) return;
        socket = null;
        setState((s) => ({ ...s, connected: false }));
        timer = setTimeout(connect, delay);
        delay = Math.min(delay * 2, MAX_DELAY_MS);
      };
      ws.onerror = () => ws.close();
    };

    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      const ws = socket;
      socket = null;
      ws?.close();
    };
  }, []);

  return state;
}
