import { describe, expect, test } from "vitest";
import { formatEt, isNyToday } from "./time";

const now = new Date("2026-11-05T16:00:00Z");

describe("formatEt", () => {
  test("today is the time alone", () => {
    expect(formatEt("2026-11-05T15:13:00Z", now)).toBe("10:13 AM ET");
  });

  test("another day carries its date", () => {
    expect(formatEt("2026-11-04T15:13:00Z", now)).toBe("Nov 4, 10:13 AM ET");
  });

  test("the day is the New York day, not the UTC one", () => {
    expect(formatEt("2026-11-06T01:00:00Z", new Date("2026-11-06T02:00:00Z"))).toBe("8:00 PM ET");
    expect(formatEt("2026-11-06T01:00:00Z", new Date("2026-11-06T12:00:00Z"))).toBe("Nov 5, 8:00 PM ET");
  });

  test("nothing to format is null", () => {
    expect(formatEt(null, now)).toBeNull();
    expect(formatEt("not a time", now)).toBeNull();
  });
});

describe("isNyToday", () => {
  test("compares with the New York date", () => {
    expect(isNyToday("2026-11-05", new Date("2026-11-06T02:00:00Z"))).toBe(true);
    expect(isNyToday("2026-11-06", new Date("2026-11-06T02:00:00Z"))).toBe(false);
  });
});
