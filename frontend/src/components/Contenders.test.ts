import { describe, expect, it } from "vitest";
import { buildIdeas } from "./Contenders";
import type { MorningEntry, MorningView } from "../api/types";

const e = (symbol: string, style: "day" | "swing", conviction: number, setup?: MorningEntry["setup"]) =>
  ({ symbol, side: "short", style, setup, conviction, change_pct: "1.0" }) as unknown as MorningEntry;

describe("buildIdeas", () => {
  it("keeps the server's order so swing, day and bounce ideas stay mixed", () => {
    const view = { picks: [e("A", "swing", 86), e("B", "day", 60), e("C", "swing", 70, "bounce_short")], watchlist: [] } as unknown as MorningView;
    const ideas = buildIdeas(view, null);
    expect(ideas.map((i) => i.symbol)).toEqual(["A", "B", "C"]);
    expect(ideas[2].bounce).toBe(true);
  });
});
