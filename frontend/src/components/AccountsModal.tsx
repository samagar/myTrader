import { useEffect, useState } from "react";
import { ApiError, getJson, sendJson, useLoad } from "../api/client";
import type { AccountsView, AutopilotView, PaperView } from "../api/types";
import { formatMoney, formatPct } from "../lib/format";

/** Grey bars that shimmer, shown only if loading takes more than a moment. */
function Shimmer({ rows, label }: { rows: number; label: string }) {
  return (
    <div className="shimmer-list" role="status" aria-label={label}>
      {Array.from({ length: rows }, (_, i) => <div key={i} className="shimmer-row"><span className="shimmer" style={{ width: "34%" }} /><span className="shimmer" style={{ width: "18%" }} /><span className="shimmer" style={{ width: "22%" }} /></div>)}
    </div>
  );
}

function Change({ v }: { v: string | null }) {
  if (v === null) return <span className="lbl">—</span>;
  return <b className={`num ${Number(v) < 0 ? "down" : Number(v) > 0 ? "up" : ""}`}>{formatMoney(v, { signed: true, cents: true })}</b>;
}

function PracticeRow({ name, note, equity, base, path, onSaved }: { name: string; note: string; equity: string; base: string; path: string; onSaved: () => void }) {
  const [draft, setDraft] = useState(Number(base).toFixed(0));
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const ret = Number(base) ? ((Number(equity) - Number(base)) / Number(base)) * 100 : 0;
  const save = async () => {
    setError(null); setSaved(false);
    try {
      await sendJson("POST", path, { balance: draft.trim() });
      setSaved(true);
      onSaved();
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't change it. Try again.");
    }
  };
  return (
    <li className="acd-row">
      <span className="acd-name"><b>{name}</b><span className="lbl">{note}</span></span>
      <span className="acd-val"><b className="num">{formatMoney(equity, { cents: true })}</b><span className="lbl">{formatPct(ret.toFixed(2), { signed: true })} since base</span></span>
      <label className="acd-base"><span className="lbl tr-cap">Base value ($)</span>
        <span className="acd-base-in">
          <input aria-label={`${name} base value`} inputMode="decimal" value={draft} onChange={(e) => { setDraft(e.target.value); setSaved(false); }} />
          <button type="button" className="btn btn-sm" disabled={draft.trim() === "" || Number(draft) === Number(base)} onClick={save}>Set</button>
        </span>
      </label>
      {saved && <span className="lbl acd-note" role="status">Base value changed. Trades were left as they are.</span>}
      {error && <span className="problem acd-note" role="alert">{error}</span>}
    </li>
  );
}

/** Every account in one modal: name your real accounts and say which are Day accounts, and see the practice
 *  accounts with the base value you can change. */
export function AccountsModal({ onClose }: { onClose: () => void }) {
  const [accounts, setAccounts] = useLoad<AccountsView>("/api/accounts");
  const [paper, setPaper] = useState<PaperView | null>(null);
  const [auto, setAuto] = useState<AutopilotView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = () => {
    getJson<PaperView>("/api/paper").then(setPaper, () => {});
    getJson<AutopilotView>("/api/autopilot").then(setAuto, () => {});
  };
  useEffect(refresh, []); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (path: string, body: unknown, fail: string) => {
    setError(null);
    try {
      setAccounts(await sendJson<AccountsView>("POST", path, body));
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : fail);
    }
  };
  const rows = accounts.state === "ready" ? accounts.data.accounts : [];
  return (
    <div className="modal-back" role="presentation" onClick={onClose}>
      <section className="modal acd-modal" role="dialog" aria-modal="true" aria-label="Accounts" onClick={(e) => e.stopPropagation()}>
        <div className="row top">
          <h2 className="signal-title">Accounts</h2>
          <button type="button" className="icon-btn" onClick={onClose}>Close</button>
        </div>
      <div className="acd">
        <section aria-label="Real accounts">
          <h3 className="tr-day">Real accounts <span className="lbl">· read only</span></h3>
          {accounts.state === "loading" && <Shimmer rows={4} label="Loading your accounts" />}
          {accounts.state === "error" && <p className="note down" role="alert">Couldn't load your accounts.</p>}
          {accounts.state === "ready" && rows.length === 0 && <p className="lbl">Accounts appear after the first sync. A new Robinhood account shows up here marked New until you pick its type.</p>}
          <ul className="plain acd-list">
            {rows.map((a) => (
              <li key={a.id} className="acd-row">
                <span className="acd-name">
                  <input className="acct-name" aria-label={`Name for account ${a.id}`} placeholder="Give it a name" defaultValue={a.name ?? ""} maxLength={30}
                    onBlur={(e) => { if (e.target.value.trim() !== (a.name ?? "")) void run("/api/accounts/name", { id: a.id, name: e.target.value }, "Couldn't save that name. Try again."); }}
                    onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
                  <span className="lbl">{a.id}{a.is_new ? " · New, choose a type" : ""}</span>
                </span>
                <span className="acd-val"><b className="num">{formatMoney(a.equity, { cents: true })}</b><span className="lbl">Today <Change v={a.day_change} /></span></span>
                <div className="pills" role="group" aria-label={`Type of account ${a.id}`}>
                  <button type="button" className="pill-btn" aria-pressed={a.kind === "regular"} onClick={() => run("/api/accounts/kind", { id: a.id, kind: "regular" }, "Couldn't save that. Try again.")}>Regular</button>
                  <button type="button" className="pill-btn" aria-pressed={a.kind === "day"} onClick={() => run("/api/accounts/kind", { id: a.id, kind: "day" }, "Couldn't save that. Try again.")}>Day trading</button>
                </div>
              </li>
            ))}
          </ul>
          {error && <p className="note down" role="alert">{error}</p>}
        </section>
        <section aria-label="Practice accounts">
          <h3 className="tr-day">Practice accounts <span className="lbl">· pretend money</span></h3>
          <ul className="plain acd-list">
            {(!paper || !auto) && <li className="acd-skel"><Shimmer rows={2} label="Loading the practice accounts" /></li>}
            {paper && <PracticeRow name="Manual practice" note="Trades you place by hand, and Run now" equity={paper.equity} base={paper.start_balance} path="/api/paper/base" onSaved={refresh} />}
            {auto?.account && <PracticeRow name="Autopilot" note="Sonnet's own account" equity={auto.account.equity} base={auto.account.start_balance} path="/api/autopilot/base" onSaved={refresh} />}
          </ul>
          <p className="lbl">Changing a base value moves the account's cash and value by the difference. Its trades stay as they are.</p>
        </section>
      </div>
      </section>
    </div>
  );
}
