import { useState } from "react";
import { ApiError, sendJson } from "../api/client";
import type { StrategiesView, StrategyReview } from "../api/types";
import { Select } from "./Select";

const RISKS = [["1", "Usual risk"], ["0.75", "75% of usual"], ["0.5", "Half the usual"], ["0.25", "A quarter of the usual"]] as const;
const VERDICT = { ok: "Looks workable", adjust: "Workable with changes", unclear: "Too unclear to use" } as const;

interface Draft { name: string; description: string; day: boolean; swing: boolean; risk: string; trades: string; position: string }
const EMPTY: Draft = { name: "", description: "", day: true, swing: true, risk: "1", trades: "", position: "" };

const body = (d: Draft) => ({
  name: d.name, description: d.description, styles: [d.day && "day", d.swing && "swing"].filter(Boolean),
  risk_factor: d.risk, max_new_trades: d.trades === "" ? null : Number(d.trades), max_position_pct: d.position === "" ? null : Number(d.position),
});

/** Write a strategy, have Sonnet review it, and keep it as a custom strategy. It can only hold Autopilot back. */
export function StrategyForm({ onSaved }: { onSaved: (id: string, view: StrategiesView) => void }) {
  const [d, setD] = useState<Draft>(EMPTY);
  const [review, setReview] = useState<StrategyReview | null>(null);
  const [busy, setBusy] = useState<"review" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const change = (patch: Partial<Draft>) => { setD({ ...d, ...patch }); setReview(null); }; // an edited draft needs a fresh review

  const ask = async () => {
    setBusy("review"); setError(null);
    try { setReview(await sendJson<StrategyReview>("POST", "/api/autopilot/strategies/review", body(d))); }
    catch (e) { setError(e instanceof ApiError ? e.messages.join(" ") : "The review did not run. Try again."); }
    finally { setBusy(null); }
  };
  const save = async () => {
    if (!review) return;
    setBusy("save"); setError(null);
    try {
      const out = await sendJson<StrategiesView & { id: string }>("POST", "/api/autopilot/strategies", { ...body(d), review: review.text });
      onSaved(out.id, out);
    } catch (e) { setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't save it. Try again."); }
    finally { setBusy(null); }
  };

  return (
    <article className="stack learn-article" aria-label="New strategy">
      <h2 className="hero-title">Add a strategy</h2>
      <p className="lead">Describe how you want Autopilot to trade. Sonnet reviews it first, then you can keep it as a custom strategy. A strategy can only hold Autopilot back: fewer kinds of trade, less risk, fewer trades, smaller positions. It never loosens the rule book.</p>
      <div className="st-form">
        <label className="st-field"><span className="lbl tr-cap">Name</span>
          <input aria-label="Strategy name" maxLength={40} value={d.name} onChange={(e) => change({ name: e.target.value })} placeholder="e.g. Quiet swings" />
        </label>
        <label className="st-field"><span className="lbl tr-cap">How should it trade?</span>
          <textarea aria-label="How it should trade" rows={4} maxLength={600} value={d.description} onChange={(e) => change({ description: e.target.value })}
            placeholder="e.g. Only swing trades in strong sectors, small size, never more than three a day." />
        </label>
        <div className="st-field"><span className="lbl tr-cap">Kinds of trade</span>
          <div className="tr-chips" role="group" aria-label="Kinds of trade">
            <button type="button" className="chip-button" aria-pressed={d.day} onClick={() => change({ day: !d.day })}>Day trades</button>
            <button type="button" className="chip-button" aria-pressed={d.swing} onClick={() => change({ swing: !d.swing })}>Swing trades</button>
          </div>
        </div>
        <div className="st-form-row">
          <div className="st-field"><Select label="Risk" options={RISKS.map(([, l]) => l)} value={RISKS.find(([v]) => v === d.risk)?.[1] ?? RISKS[0][1]} onPick={(l) => change({ risk: RISKS.find(([, x]) => x === l)?.[0] ?? "1" })} /></div>
          <label className="st-field"><span className="lbl tr-cap">Most new trades a day</span>
            <input type="number" min={1} max={8} aria-label="Most new trades a day" value={d.trades} onChange={(e) => change({ trades: e.target.value })} placeholder="No extra limit" />
          </label>
          <label className="st-field"><span className="lbl tr-cap">Largest position, % of account</span>
            <input type="number" min={5} max={35} aria-label="Largest position" value={d.position} onChange={(e) => change({ position: e.target.value })} placeholder="No extra limit" />
          </label>
        </div>
      </div>
      {error && <p className="note down" role="alert">{error}</p>}
      <div className="row-gap">
        <button type="button" className="btn btn-primary" disabled={busy !== null} onClick={ask}>{busy === "review" ? "Sonnet is reading it…" : review ? "Review again" : "Review with Sonnet"}</button>
        <button type="button" className="btn" disabled={!review || busy !== null} onClick={save}>{busy === "save" ? "Saving…" : "Save as custom strategy"}</button>
      </div>
      {!review && <p className="lbl">Saving opens after Sonnet has reviewed this version.</p>}
      {review && (
        <section className="card st-review" aria-label="Sonnet's review">
          <span className={`st-verdict ${review.verdict}`}>{VERDICT[review.verdict]}</span>
          <p>{review.summary}</p>
          {review.concerns.length > 0 && <><h3 className="tr-day">Concerns</h3><ul>{review.concerns.map((c) => <li key={c}>{c}</li>)}</ul></>}
          {review.suggestions.length > 0 && <><h3 className="tr-day">Suggestions</h3><ul>{review.suggestions.map((c) => <li key={c}>{c}</li>)}</ul></>}
        </section>
      )}
    </article>
  );
}
