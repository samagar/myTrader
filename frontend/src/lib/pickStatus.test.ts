import { expect, test } from "vitest";
import { pickStatus } from "./pickStatus";

const plan = { entry: "100", stop: "96", target: "108" };
test("a long pick is checked against its stop, target and distance from entry", () => {
  expect(pickStatus("buy", plan, "100.5")).toBe("fresh");
  expect(pickStatus("buy", plan, "102.5")).toBe("moved");
  expect(pickStatus("buy", plan, "95.9")).toBe("stopped");
  expect(pickStatus("buy", plan, "108")).toBe("target");
});
test("a short pick is mirrored", () => {
  const s = { entry: "100", stop: "104", target: "92" };
  expect(pickStatus("short", s, "99.5")).toBe("fresh");
  expect(pickStatus("short", s, "97.5")).toBe("moved");
  expect(pickStatus("short", s, "104.2")).toBe("stopped");
  expect(pickStatus("short", s, "91")).toBe("target");
});
test("no plan or no price means no verdict", () => {
  expect(pickStatus("buy", null, "100")).toBeNull();
  expect(pickStatus("buy", plan, null)).toBeNull();
});
