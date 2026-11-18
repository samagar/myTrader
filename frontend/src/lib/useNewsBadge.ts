import { usePoll } from "../api/client";
import type { CalendarView, NewsItem } from "../api/types";
import { soonForMe } from "../components/CalendarDrawer";

const READ_KEY = "mytrader.newsRead";

function readIds(): Set<string> {
  try {
    const v = JSON.parse(localStorage.getItem(READ_KEY) ?? "[]");
    return new Set(Array.isArray(v) ? v.filter((x) => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

/** A count for the News tab: unread headlines from your stocks and the biggest stories, plus a mark when
 *  one of your own stocks reports today or tomorrow. */
export function useNewsBadge(): { count: number; mine: boolean } {
  const items = usePoll<NewsItem[]>("/api/news?feeds=mine,financial&top=5", 5 * 60_000);
  const cal = usePoll<CalendarView>("/api/calendar?days=7", 60 * 60_000);
  const read = readIds();
  const count = (items ?? []).filter((n) => !read.has(n.id ?? n.url)).length;
  return { count, mine: soonForMe(cal) };
}
