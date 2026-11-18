const ET = "America/New_York";

/** YYYY-MM-DD of an instant in New York. */
export function etDay(iso: string): string {
  return new Date(iso).toLocaleDateString("en-CA", { timeZone: ET });
}

export function etTime(iso: string | null): string {
  return iso ? new Date(iso).toLocaleTimeString("en-US", { timeZone: ET, hour: "numeric", minute: "2-digit" }) : "";
}

/** "Today", "Yesterday", or "Mon, Nov 16" for a YYYY-MM-DD day. */
export function dayHeading(day: string, now = new Date()): string {
  const today = now.toLocaleDateString("en-CA", { timeZone: ET });
  const yest = new Date(now.getTime() - 86_400_000).toLocaleDateString("en-CA", { timeZone: ET });
  const nice = new Date(`${day}T12:00:00`).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  return day === today ? `Today · ${nice}` : day === yest ? `Yesterday · ${nice}` : nice;
}

/** How many calendar days ago a YYYY-MM-DD day was, in New York. */
export function daysAgo(day: string, now = new Date()): number {
  const today = now.toLocaleDateString("en-CA", { timeZone: ET });
  return Math.round((new Date(`${today}T12:00:00`).getTime() - new Date(`${day}T12:00:00`).getTime()) / 86_400_000);
}
