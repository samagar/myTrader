import { useEffect, useRef, useState } from "react";
import { sendJson } from "../api/client";
import type { AccountRow } from "../api/types";

export const accountName = (a: { id: string; name?: string | null }) => a.name?.trim() || `Account ${a.id.slice(-4)}`;

/** Which real accounts the Trade tab shows: tick one or more, and mark each as Day or Regular. */
export function AccountPicker({ accounts, chosen, onToggle, onReset, onChanged }: {
  accounts: AccountRow[]; chosen: Set<string>; onToggle: (id: string) => void; onReset: () => void; onChanged: () => void;
}) {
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

  const names = accounts.filter((a) => chosen.has(a.id)).map(accountName);
  const summary = names.length === 0 ? "None" : names.length <= 2 ? names.join(", ") : `${names.length} accounts`;
  const setKind = async (a: AccountRow) => {
    await sendJson("POST", "/api/accounts/kind", { id: a.id, kind: a.kind === "day" ? "regular" : "day" });
    onChanged();
  };

  return (
    <div className="fpick dropdown acct-pick" ref={ref}>
      <span className="lbl">Accounts</span>
      <button type="button" className="drop-btn" aria-haspopup="true" aria-expanded={open} aria-label="Accounts" onClick={() => setOpen(!open)}>
        {summary}
        <svg className="chev" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M2.5 4.5l3.5 3.5 3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </button>
      {open && (
        <div className="drop-pop" role="group" aria-label="Accounts options">
          {accounts.map((a) => (
            <div key={a.id} className="opt acct-opt" data-on={chosen.has(a.id)}>
              <label><input type="checkbox" checked={chosen.has(a.id)} onChange={() => onToggle(a.id)} />{accountName(a)} <span className="lbl">{a.id}</span></label>
              <button type="button" className="chip-button" title="Day accounts are the ones you day trade" aria-label={`${accountName(a)} is a ${a.kind === "day" ? "Day" : "Regular"} account. Switch it.`} onClick={() => setKind(a)}>{a.kind === "day" ? "Day" : "Regular"}</button>
            </div>
          ))}
          <button type="button" className="btn btn-sm acct-reset" onClick={() => { onReset(); setOpen(false); }}>Back to my Day accounts</button>
        </div>
      )}
    </div>
  );
}
