import { useEffect, useState } from "react";

/** A failed request. `messages` is the server's own error text when it sent any. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public messages: string[],
  ) {
    super(messages[0] ?? `Request failed (${status})`);
  }
}

function describe(detail: unknown): string[] {
  if (typeof detail === "string") return [detail];
  if (!Array.isArray(detail)) return [];
  return detail.flatMap((d) => {
    if (typeof d === "string") return [d];
    if (d && typeof d.msg === "string") {
      const where = Array.isArray(d.loc) ? d.loc.join(".") : "";
      return [where ? `${where}: ${d.msg}` : d.msg];
    }
    return [];
  });
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let messages: string[] = [];
    try {
      messages = describe((await res.json()).detail);
    } catch {
      /* no readable body */
    }
    throw new ApiError(res.status, messages);
  }
  return (await res.json()) as T;
}

export const getJson = <T>(path: string) => request<T>(path);

export const sendJson = <T>(method: "PATCH" | "POST" | "DELETE", path: string, body?: unknown) =>
  request<T>(path, {
    method,
    headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

export type Loaded<T> = { state: "loading" } | { state: "error" } | { state: "ready"; data: T };

/** Fetch once per `path`. A failure is its own state, so callers can say "unknown", not "zero". */
export function useLoad<T>(path: string): [Loaded<T>, (data: T) => void] {
  const [result, setResult] = useState<Loaded<T>>({ state: "loading" });
  useEffect(() => {
    let current = true;
    setResult({ state: "loading" });
    getJson<T>(path).then(
      (data) => current && setResult({ state: "ready", data }),
      () => current && setResult({ state: "error" }),
    );
    return () => {
      current = false;
    };
  }, [path]);
  return [result, (data) => setResult({ state: "ready", data })];
}

/** Fetch now and again every `ms`; keeps the last good answer when a refresh fails. */
export function usePoll<T>(path: string | null, ms: number): T | null {
  const [data, setData] = useState<T | null>(null);
  useEffect(() => {
    let current = true;
    // a hidden tab does not poll; it catches up as soon as it is shown again
    const load = () => (document.hidden || path === null ? Promise.resolve() : getJson<T>(path).then((d) => current && setData(d), () => {}));
    load();
    const timer = setInterval(load, ms);
    document.addEventListener("visibilitychange", load);
    return () => {
      current = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", load);
    };
  }, [path, ms]);
  return data;
}
