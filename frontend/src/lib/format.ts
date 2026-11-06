// Money and percents arrive as decimal strings and are formatted from the string, never through
// a float. Unknown (null, undefined, empty, unparseable) is a dash: it is never shown as $0.
export const DASH = "—";
const MINUS = "−";

type Parsed = { negative: boolean; int: string; frac: string };

function parse(v: string | null | undefined): Parsed | null {
  if (v == null) return null;
  const m = /^([+-]?)(\d*)(?:\.(\d*))?$/.exec(v.trim());
  if (!m || (m[2] === "" && !m[3])) return null;
  return { negative: m[1] === "-", int: m[2] || "0", frac: m[3] ?? "" };
}

/** Round the magnitude half away from zero to `places` decimals. Returns digit strings. */
function round({ int, frac }: Parsed, places: number): { int: string; frac: string; zero: boolean } {
  const padded = (frac + "0".repeat(places + 1)).slice(0, places + 1);
  const all = BigInt(int + padded);
  let q = all / 10n;
  if (all % 10n >= 5n) q += 1n;
  const scale = 10n ** BigInt(places);
  const fracPart = places > 0 ? (q % scale).toString().padStart(places, "0") : "";
  return { int: (q / scale).toString(), frac: fracPart, zero: q === 0n };
}

function group(int: string): string {
  return int.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

export function formatMoney(
  v: string | null | undefined,
  opts: { signed?: boolean; cents?: boolean } = {},
): string {
  const p = parse(v);
  if (!p) return DASH;
  const r = round(p, opts.cents ? 2 : 0);
  const body = `$${group(r.int)}${opts.cents ? `.${r.frac}` : ""}`;
  if (r.zero) return body;
  if (p.negative) return MINUS + body;
  return opts.signed ? `+${body}` : body;
}

/** `v` is already a percent, so "1.25" is 1.25%. */
export function formatPct(v: string | null | undefined, opts: { signed?: boolean } = {}): string {
  const p = parse(v);
  if (!p) return DASH;
  const r = round(p, 2);
  const body = `${group(r.int)}.${r.frac}%`;
  if (r.zero) return body;
  if (p.negative) return MINUS + body;
  return opts.signed ? `+${body}` : body;
}

/** Sign of a decimal string for colouring: -1, 0, 1, or null when unknown. */
export function signOf(v: string | null | undefined): -1 | 0 | 1 | null {
  const p = parse(v);
  if (!p) return null;
  const r = round(p, 2);
  return r.zero ? 0 : p.negative ? -1 : 1;
}

/** a - b for a decimal string and a whole number, kept exact. Null when `a` is unknown. */
export function minusWhole(a: string | null | undefined, b: number): string | null {
  const p = parse(a);
  if (!p) return null;
  const scale = 10n ** BigInt(p.frac.length);
  const value = BigInt(p.int + p.frac) * (p.negative ? -1n : 1n) - BigInt(b) * scale;
  const digits = (value < 0n ? -value : value).toString().padStart(p.frac.length + 1, "0");
  const cut = digits.length - p.frac.length;
  return `${value < 0n ? "-" : ""}${digits.slice(0, cut)}${p.frac ? "." + digits.slice(cut) : ""}`;
}

/** A share count: grouped, with trailing zeros dropped. The sign is kept. */
export function formatQty(v: string | null | undefined): string {
  const p = parse(v);
  if (!p) return DASH;
  const frac = p.frac.replace(/0+$/, "");
  return `${p.negative ? MINUS : ""}${group(p.int)}${frac ? "." + frac : ""}`;
}

/** True when the decimal string is below zero. Unknown is false. */
export function isNegative(v: string | null | undefined): boolean {
  const p = parse(v);
  return !!p && p.negative && /[1-9]/.test(p.int + p.frac);
}

/** Absolute value as a number, for sorting only. Never for display. */
export function magnitude(v: string | null | undefined): number | null {
  const p = parse(v);
  return p ? Number(`${p.int}.${p.frac || "0"}`) : null;
}

/** A signed change in index points, like "−0.5" or "+1.25". Unknown is a dash. */
export function formatPoints(v: string | null | undefined): string {
  const out = formatMoney(v, { signed: true, cents: true });
  return out === DASH ? out : out.replace("$", "").replace(/(\.\d)0$/, "$1");
}
