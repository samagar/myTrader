const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const clock = new Intl.DateTimeFormat("en-US", {
  hour: "numeric", minute: "2-digit", timeZone: "America/New_York",
});

const nyDate = new Intl.DateTimeFormat("en-CA", {
  year: "numeric", month: "2-digit", day: "2-digit", timeZone: "America/New_York",
});

/** Whether a YYYY-MM-DD date is the current date in New York. */
export function isNyToday(day: string, now: Date = new Date()): boolean {
  return day === nyDate.format(now);
}

/** "10:13 AM ET" from an ISO timestamp, "Nov 4, 10:13 AM ET" when that isn't today in New York,
 * or null when there is none. */
export function formatEt(iso: string | null | undefined, now: Date = new Date()): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const day = nyDate.format(d);
  return isNyToday(day, now) ? `${clock.format(d)} ET` : `${formatDay(day)}, ${clock.format(d)} ET`;
}

/** "Nov 4" from a YYYY-MM-DD date. No time zone is involved. */
export function formatDay(day: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  return m ? `${MONTHS[Number(m[2]) - 1]} ${Number(m[3])}` : day;
}
