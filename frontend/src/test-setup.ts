import "@testing-library/jest-dom/vitest";
import { vi } from "vitest";

// The fixtures are dated Thursday Nov 5, 2026. Only Date is faked, so timers still run.
vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-11-05T16:00:00Z") });
