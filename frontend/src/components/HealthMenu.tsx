import { useEffect, useRef, useState } from "react";
import { usePoll } from "../api/client";
import type { AiUsageView, SourceState, StatusView } from "../api/types";
import { formatMoney } from "../lib/format";
import { formatEt } from "../lib/time";

type Tone = "ok" | "warn" | "bad";
const NAME: Record<string, string> = { alpaca: "Alpaca prices", yahoo: "Yahoo history", robinhood: "Robinhood account" };
const STATE: Record<SourceState, string> = { live: "Live", down: "Down", reauth: "Needs reconnecting" };
const SOURCE_TONE: Record<SourceState, Tone> = { live: "ok", down: "warn", reauth: "bad" };
const AI_TONE: Record<AiUsageView["can_spend"], Tone> = { ok: "ok", warn: "warn", paused: "bad" };
const AI_TEXT: Record<AiUsageView["can_spend"], string> = { ok: "Within budget", warn: "Nearing the monthly budget", paused: "Budget used up, AI is paused" };
const WORST: Tone[] = ["ok", "warn", "bad"];

/** The overall health: the worst of the connection, every data source and the AI budget. */
export function overallHealth(connected: boolean, status: StatusView | null, usage: AiUsageView | null): { tone: Tone; text: string } {
  if (!connected) return { tone: "bad", text: "Offline" };
  if (!status) return { tone: "warn", text: "Waiting for data" };
  const tones: Tone[] = [...Object.values(status.sources).map((s) => SOURCE_TONE[s.state]), usage ? AI_TONE[usage.can_spend] : "ok"];
  if (Object.keys(status.sources).length === 0) tones.push("warn");
  const tone = tones.reduce<Tone>((w, t) => (WORST.indexOf(t) > WORST.indexOf(w) ? t : w), "ok");
  return { tone, text: tone === "ok" ? "All healthy" : tone === "warn" ? "Needs a look" : "Needs attention" };
}

/** A Health button with a status dot. Opening it lists each data source and the AI cost, each with its own dot. */
export function HealthMenu({ connected, status }: { connected: boolean; status: StatusView | null }) {
  const usage = usePoll<AiUsageView>("/api/ai/usage", 60_000);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const health = overallHealth(connected, status, usage);
  const sources = status ? Object.entries(status.sources) : [];
  const used = usage ? Math.min(100, Number(usage.budget_used_pct)) : 0;

  return (
    <div className="health" ref={ref}>
      <button type="button" className="pill health-btn" data-tone={health.tone} data-testid="source-pill" aria-haspopup="dialog" aria-expanded={open} title={health.text} onClick={() => setOpen(!open)}>
        <span className="hl-dot" data-tone={health.tone} aria-hidden="true" />
        Health
      </button>
      {open && (
        <div className="health-pop" role="dialog" aria-label="Health">
          <p className="health-head"><span className="hl-dot" data-tone={health.tone} aria-hidden="true" /> <b>{health.text}</b></p>
          {!connected && <p className="lbl">The app is not reachable. Showing the last numbers received.</p>}
          {sources.length === 0 && connected && <p className="lbl">No sources have reported yet.</p>}
          <ul className="plain health-list" aria-label="Data sources">
            {sources.map(([key, src]) => {
              const when = formatEt(src.last_ok);
              return (
                <li key={key} title={src.detail ?? undefined}>
                  <span className="hl-dot" data-tone={SOURCE_TONE[src.state]} aria-hidden="true" />
                  <span className="hl-name">{NAME[key] ?? key}</span>
                  <span className="lbl hl-state">{STATE[src.state]}{when ? ` · ${when}` : ""}</span>
                </li>
              );
            })}
            {status && (
              <li>
                <span className="hl-dot" data-tone={status.stream.state === "running" ? "ok" : status.stream.state === "failed" ? "bad" : "warn"} aria-hidden="true" />
                <span className="hl-name">Price stream</span>
                <span className="lbl hl-state">{status.stream.state === "running" ? "Running" : status.stream.state === "failed" ? "Failed" : "Stopped"} · market {status.market_open ? "open" : "closed"}</span>
              </li>
            )}
            <li aria-label="AI cost">
              <span className="hl-dot" data-tone={usage ? AI_TONE[usage.can_spend] : "warn"} aria-hidden="true" />
              <span className="hl-name">AI cost</span>
              <span className="lbl hl-state">{usage === null ? "Loading…" : `${formatMoney(usage.month, { cents: true })} of ${formatMoney(usage.budget_usd, { cents: false })} this month`}</span>
            </li>
          </ul>
          {usage && (
            <>
              <div className="health-bar" role="img" aria-label={`${Math.round(used)} percent of the monthly AI budget used`}><span data-tone={AI_TONE[usage.can_spend]} style={{ width: `${used}%` }} /></div>
              <p className="lbl health-foot">{AI_TEXT[usage.can_spend]} · today {formatMoney(usage.today, { cents: true })} · week {formatMoney(usage.week, { cents: true })}</p>
            </>
          )}
          <details className="health-safe">
            <summary>Safeguards</summary>
            <p className="lbl">The Robinhood token isn't read-only at the server. This app only reads, but a leaked token could place orders. Keep the Agentic account at $0, turn on trade approvals in Robinhood, and revoke access by disconnecting in the Robinhood app.</p>
          </details>
        </div>
      )}
    </div>
  );
}
