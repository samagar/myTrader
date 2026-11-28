import { render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { goal, goals, live } from "../test-fixtures";
import { Goals } from "../components/Goals";


describe("Goals", () => {
  test("goal card shows dollars and pace", () => {
    render(<Goals live={live()} />);
    const card = screen.getByRole("group", { name: /today goal/i });
    expect(card).toHaveTextContent("$650 of $1,000");
    expect(card).toHaveTextContent("On pace");
  });

  test("goal hit shows lock-it-in message", () => {
    render(<Goals live={live({ goals: goals({ goal_hit: true }) })} />);
    expect(screen.getByText("Goal hit, lock it in")).toBeInTheDocument();
  });

  test("callouts wait for alerts_allowed, so an estimate does not claim a hit", () => {
    const g = goals({ goal_hit: true, loss_limit_hit: true, alerts_allowed: false, loss_limit_used_usd: "520" });
    render(<Goals live={live({ goals: g })} />);
    expect(screen.queryByText("Goal hit, lock it in")).toBeNull();
    expect(screen.queryByText(/loss limit reached/i)).toBeNull();
    expect(screen.getByText(/loss limit: \$520\.00 of \$500\.00 used/i)).toBeInTheDocument();
  });

  test("both callouts show together when allowed", () => {
    render(<Goals live={live({ goals: goals({ goal_hit: true, loss_limit_hit: true }) })} />);
    expect(screen.getByText("Goal hit, lock it in")).toBeInTheDocument();
    expect(screen.getByText(/loss limit reached/i)).toBeInTheDocument();
  });

  test("loss limit reached is stated, with no push to trade", () => {
    render(<Goals live={live({ goals: goals({ loss_limit_hit: true, loss_limit_used_usd: "520" }) })} />);
    expect(screen.getByText(/loss limit reached/i)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/to today's goal|trade more/i);
  });

  test("behind pace never tells the user to trade more", () => {
    render(<Goals live={live({ goals: goals({ today: goal({ pace: "behind", progress: "0.1" }) }) })} />);
    expect(screen.getByText("Behind pace")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/trade more|catch up|make up/i);
  });

  test("missing days and estimates are labelled with a reason", () => {
    render(<Goals live={live({ goals: goals({ week: goal({ name: "week", missing_days: 2, has_estimates: true }) }) })} />);
    const card = screen.getByRole("group", { name: /week goal/i });
    expect(card).toHaveTextContent("Estimate");
    expect(card).toHaveTextContent("Missing 2 days");
  });

  test("unknown today is a dash with a reason, not $0", () => {
    const today = goal({ actual_pct: null, actual_usd: null, progress: null, pace: null, missing_days: 1 });
    render(<Goals live={live({ goals: goals({ today, today_known: false }) })} />);
    const card = screen.getByRole("group", { name: /today goal/i });
    expect(card).toHaveTextContent("—");
    expect(card).not.toHaveTextContent("$0");
    expect(card).toHaveTextContent(/not known yet/i);
  });
});

