import { useState } from "react";
import { sendJson } from "../api/client";
import type { PortfolioView, StatusView } from "../api/types";
import { formatDay, formatEt, isNyToday } from "../lib/time";

/** A visible label, so an estimate is never told apart by colour alone. */
export function EstimateTag({ reasons }: { reasons: string[] }) {
  return (
    <span className="estimate">
      <span className="tag tag-warn">Estimate</span>
      {reasons.length > 0 && <span className="muted"> {reasons.join(". ")}</span>}
    </span>
  );
}

export function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** Why today's P&L is only an estimate. Empty when it is complete. */
export function pnlEstimateReasons(p: PortfolioView): string[] {
  const reasons: string[] = [];
  if (p.unpriced_symbols.length > 0) {
    reasons.push(`${plural(p.unpriced_symbols.length, "symbol has", "symbols have")} no price`);
  }
  if (p.realized_failed) reasons.push("Realized P&L is missing");
  if (!p.day_pnl_complete && reasons.length === 0) reasons.push("Some inputs are missing");
  return reasons;
}

export function CopyCommand({ command }: { command: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false); // the text stays selectable
    }
  };
  return (
    <div className="copy-row">
      <code className="command">{command}</code>
      <button type="button" className="btn" onClick={copy}>
        Copy command
      </button>
      <span className="muted" role="status">
        {copied ? "Copied" : ""}
      </span>
    </div>
  );
}

/** The command to sign in again, and the button that tells the app it is done. */
export function ReconnectSteps({ command }: { command: string }) {
  const [phase, setPhase] = useState<"idle" | "sending" | "sent" | "failed">("idle");
  const press = async () => {
    setPhase("sending");
    try {
      await sendJson("POST", "/api/robinhood/reconnect");
      setPhase("sent");
    } catch {
      setPhase("failed");
    }
  };
  return (
    <div className="reconnect">
      <p>Run this in your terminal, then press I&apos;ve signed in.</p>
      <CopyCommand command={command} />
      <button type="button" className="btn btn-primary" onClick={press} disabled={phase === "sending"}>
        {"I've signed in"}
      </button>
      {phase === "sent" && (
        <p className="muted" role="status">
          Checking Robinhood. This page updates when the connection is back.
        </p>
      )}
      {phase === "failed" && (
        <p className="problem" role="alert">
          {"Couldn't reach the app to check. Try again in a moment."}
        </p>
      )}
    </div>
  );
}

export function robinhoodIssue(status: StatusView | null): "reauth" | "down" | null {
  if (!status) return null;
  const rh = status.sources.robinhood;
  if (status.robinhood_paused || rh?.state === "reauth") return "reauth";
  return rh?.state === "down" ? "down" : null;
}

/** When the numbers on screen were last read, and whether Robinhood is down. */
export function SyncNote({ status, syncedAt }: { status: StatusView | null; syncedAt: string | null }) {
  const when = formatEt(syncedAt ?? status?.sources.robinhood?.last_ok);
  if (robinhoodIssue(status) === "down") {
    return (
      <p className="note" role="status">
        {when ? `Robinhood is down. Last synced ${when}.` : "Robinhood is down. It has not synced yet."}
      </p>
    );
  }
  return when ? <p className="lbl sync-note">{`Last synced ${when}.`}</p> : null;
}

export function MarketNote({ status }: { status: StatusView | null }) {
  return status && !status.market_open ? <p className="lbl sync-note">Market closed.</p> : null;
}

/** "today", or the session the numbers belong to when that isn't today in New York. */
export function dayWords(tradingDay: string | undefined): string {
  return !tradingDay || isNyToday(tradingDay) ? "today" : `last session (${formatDay(tradingDay)})`;
}

export function sentence(words: string): string {
  return words.charAt(0).toUpperCase() + words.slice(1);
}
