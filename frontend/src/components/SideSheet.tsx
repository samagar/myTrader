import { useEffect, useRef, type ReactNode } from "react";

/** A panel that slides in from the right over the page. Escape, the backdrop or Close dismisses it. */
export function SideSheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    close.current?.focus();
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  return (
    <div className="sheet-back" role="presentation" onClick={onClose}>
      <aside className="sheet" role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head">
          <h2 className="signal-title">{title}</h2>
          <button type="button" className="icon-btn" ref={close} onClick={onClose}>Close</button>
        </div>
        <div className="sheet-body">{children}</div>
      </aside>
    </div>
  );
}
