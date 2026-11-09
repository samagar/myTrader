import type { InputHTMLAttributes } from "react";

interface Props extends Omit<InputHTMLAttributes<HTMLInputElement>, "onChange" | "value"> {
  value: string;
  onValue: (value: string) => void;
  label: string;
}

/** The one text box for searching and filtering: a magnifier, rounded edges and a clear button.
 *  Use it everywhere instead of a bare input so every search looks and behaves the same. */
export function SearchField({ value, onValue, label, className = "", ...rest }: Props) {
  return (
    <div className={`field ${className}`.trim()}>
      <svg className="field-icon" viewBox="0 0 20 20" width="16" height="16" aria-hidden="true" focusable="false">
        <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
        <path d="M13 13l4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      </svg>
      <input {...rest} type="text" aria-label={label} value={value} onChange={(e) => onValue(e.target.value)} />
      {value && (
        <button type="button" className="field-clear" aria-label={`Clear ${label.toLowerCase()}`} onMouseDown={(e) => e.preventDefault()} onClick={() => onValue("")}>
          ✕
        </button>
      )}
    </div>
  );
}
