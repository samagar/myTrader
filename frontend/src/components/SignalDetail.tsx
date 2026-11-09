import { useState } from "react";
import { ApiError, sendJson } from "../api/client";
import type { Signal } from "../api/types";
import { formatMoney } from "../lib/format";
import { PriceChart } from "./PriceChart";
import { AskSonnet } from "./AskSonnet";
import { PracticeButton } from "./PracticeButton";
import { Technicals } from "./Technicals";
import { useLoad } from "../api/client";
import type { TechnicalsView } from "../api/types";
import { setupName, sideWord, styleWord } from "./SignalList";

const ENDED: Record<Exclude<Signal["state"], "open">, string> = {
  expired: "Expired: the entry window passed.",
  target: "Reached its target.",
  stop: "Hit its stop.",
  timeout: "Timed out.",
};
const VERDICTS = { agree: "Sonnet agrees", caution: "Sonnet urges caution", disagree: "Sonnet disagrees" };

const money = (v: string) => formatMoney(v, { cents: true });

function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" });
}

function pctFrom(signal: Signal, price: string): string {
  const worst = Number(signal.side === "long" ? signal.entry_high : signal.entry_low);
  const pct = ((Number(price) - worst) / worst) * 100;
  return `${pct >= 0 ? "+" : "−"}${Math.abs(pct).toFixed(1)}%`;
}

export function SignalDetail({ signal }: { signal: Signal }) {
  const [error, setError] = useState<string | null>(null);
  const [asked, setAsked] = useState<{ verdict: Signal["opinion_verdict"]; reasoning: string } | "none" | null>(null);
  const [action, setAction] = useState(signal.action);
  const [tech] = useLoad<TechnicalsView>(`/api/technicals/${signal.symbol}`);
  const open = signal.state === "open";
  const verdict = signal.opinion_verdict ?? (asked && asked !== "none" ? asked.verdict : null);
  const reasoning = signal.opinion_text ?? (asked && asked !== "none" ? asked.reasoning : null);

  const act = async (next: "taken" | "skipped") => {
    setError(null);
    try {
      await sendJson("POST", `/api/signals/${signal.id}/action`, { action: next });
      setAction(next);
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't save that. Try again.");
    }
  };

  const ask = async () => {
    setError(null);
    try {
      const reply = await sendJson<{ opinion: { verdict: Signal["opinion_verdict"]; reasoning: string } | null }>(
        "POST", `/api/signals/${signal.id}/opinion`,
      );
      setAsked(reply.opinion ?? "none");
    } catch {
      setAsked("none");
    }
  };

  return (
    <section className="card signal-detail" aria-label="Signal detail">
      <div className="row top">
        <div>
          <h2 className="signal-title">{signal.symbol}</h2>
          <span className={signal.side === "long" ? "up" : "down"}><b>{sideWord(signal)}</b></span>
          <span className="lbl"> {setupName(signal.setup)} · {styleWord(signal)}</span>
        </div>
        <div className="signal-meta">
          {signal.paper && <span className="tag">Practice</span>}
          {open && <span className="lbl">Enter by {clock(signal.valid_until)} ET</span>}
          <span className="tag score">Score {signal.score}</span>
        </div>
      </div>
      <PriceChart signal={signal} />
      <div className="plan" role="group" aria-label="Risk plan">
        <div className="tile"><span className="lbl">Entry zone</span><b>{money(signal.entry_low)}–{money(signal.entry_high)}</b></div>
        <div className="tile"><span className="lbl">Stop</span><b className="down">{money(signal.stop)}</b><span className="lbl">{pctFrom(signal, signal.stop)}</span></div>
        <div className="tile"><span className="lbl">Target</span><b className="up">{money(signal.target)}</b><span className="lbl">{pctFrom(signal, signal.target)}</span></div>
        <div className="tile"><span className="lbl">Reward to risk</span><b>{Number(signal.reward_risk).toFixed(1)} : 1</b><span className="lbl">from worst entry</span></div>
        <div className="tile"><span className="lbl">Size</span><b>{signal.shares.toLocaleString("en-US")} shares</b><span className="lbl">Risk {formatMoney(signal.risk_usd)}</span></div>
      </div>
      <ul className="checks plain" aria-label="Why this signal">
        {signal.checklist.map((c) => (
          <li key={c.text} className="chip" data-ok={c.ok}>{c.ok ? "✓" : "!"} {c.text}</li>
        ))}
      </ul>
      {signal.warnings.map((w) => <p key={w} className="note warn">{w}</p>)}
      {tech.state === "ready" && (
        <div><h3 className="h">Technical analysis (daily chart)</h3><Technicals readings={tech.data.readings} /></div>
      )}
      <p className="note lbl">This live signal does not use news. Check the news drawer before acting.</p>
      {verdict && <div className="opinion"><b>{VERDICTS[verdict]}</b><p>{reasoning}</p></div>}
      {asked === "none" && !verdict && <p className="note lbl">No second opinion available. Check the Anthropic key and AI budget in Settings.</p>}
      {open ? (
        <div className="actions">
          {action ? <span className="lbl">{action === "taken" ? "Marked as taken" : "Skipped"}</span> : (
            <>
              <button type="button" className="primary" onClick={() => act("taken")}>I took it</button>
              <button type="button" onClick={() => act("skipped")}>Skip</button>
            </>
          )}
          {!verdict && <button type="button" onClick={ask}>Quick verdict</button>}
        </div>
      ) : (
        <p className="note">{ENDED[signal.state as keyof typeof ENDED]}{signal.r_multiple !== null ? ` Result ${Number(signal.r_multiple) >= 0 ? "+" : "−"}${Math.abs(Number(signal.r_multiple)).toFixed(2)}R.` : ""}</p>
      )}
      {error && <p className="note down" role="alert">{error}</p>}
      {open && (
        <PracticeButton symbol={signal.symbol} side={signal.side} style={signal.style === "swing" ? "swing" : "day"} stop={signal.stop} target={signal.target} source="trade_now" setup={signal.setup} />
      )}
      <AskSonnet symbol={signal.symbol} signalId={signal.id} />
    </section>
  );
}
