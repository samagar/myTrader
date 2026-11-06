import { describe, expect, test } from "vitest";
import { formatMoney, formatPct } from "./format";

describe("formatMoney", () => {
  test("signed money uses a true minus", () => {
    expect(formatMoney("-650", { signed: true })).toBe("−$650");
    expect(formatMoney("650", { signed: true })).toBe("+$650");
  });
  test("large values keep separators", () => expect(formatMoney("50650")).toBe("$50,650"));
  test("unknown is a dash, never $0", () => {
    expect(formatMoney(null)).toBe("—");
    expect(formatMoney(undefined)).toBe("—");
    expect(formatMoney("")).toBe("—");
    expect(formatMoney("abc")).toBe("—");
  });
  test("unsigned negatives still use the true minus", () => {
    expect(formatMoney("-1234.5")).toBe("−$1,235");
  });
  test("zero has no sign even when signed", () => {
    expect(formatMoney("0", { signed: true })).toBe("$0");
    expect(formatMoney("0.00", { signed: true })).toBe("$0");
    expect(formatMoney("-0.2", { signed: true })).toBe("$0");
  });
  test("cents", () => {
    expect(formatMoney("12.5", { cents: true })).toBe("$12.50");
    expect(formatMoney("-0.07", { cents: true, signed: true })).toBe("−$0.07");
    expect(formatMoney("1234.999", { cents: true })).toBe("$1,235.00");
    expect(formatMoney("0", { cents: true, signed: true })).toBe("$0.00");
  });
  test("rounds half away from zero from the decimal string", () => {
    expect(formatMoney("0.5")).toBe("$1");
    expect(formatMoney("-0.5")).toBe("−$1");
    expect(formatMoney("2.4999")).toBe("$2");
  });
  test("very large values lose no precision", () => {
    expect(formatMoney("123456789012345678901.99", { cents: true })).toBe(
      "$123,456,789,012,345,678,901.99",
    );
  });
});

describe("formatPct", () => {
  test("two decimals with a percent sign", () => expect(formatPct("1.256")).toBe("1.26%"));
  test("unknown is a dash", () => {
    expect(formatPct(null)).toBe("—");
    expect(formatPct(undefined)).toBe("—");
  });
  test("negative uses the true minus; signed adds plus", () => {
    expect(formatPct("-0.5")).toBe("−0.50%");
    expect(formatPct("2", { signed: true })).toBe("+2.00%");
    expect(formatPct("0", { signed: true })).toBe("0.00%");
    expect(formatPct("-0.001", { signed: true })).toBe("0.00%");
  });
});
