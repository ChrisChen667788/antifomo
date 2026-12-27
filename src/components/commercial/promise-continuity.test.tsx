import { it, expect, afterEach } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { formatInstant, PromiseContinuity } from "./promise-continuity";
import type { Board } from "./r21-promises";
afterEach(cleanup);

function view(extra: Record<string, unknown>, en = false) {
  const b = {
    proposal: { author: "A" },
    state: "review",
    reviews: {},
    ...extra,
  } as Board;
  return render(
    <PromiseContinuity b={b} en={en} member={(id) => "User " + id} />,
  );
}
it("explains why a multi-role reviewer should preserve the scarce role", () => {
  view({
    review_plan: {
      counts: { manager: 1, legal: 2 },
      missing: 0,
      bottleneck: [],
      avoid: ["legal"],
      preserve: ["manager"],
    },
  });
  expect(screen.getByText(/优先保留经理签发/)).toBeTruthy();
  expect(screen.getByText(/经理签发 1 · 法务 2/)).toBeTruthy();
});
it("distinguishes a pool collision from a vacant role", () => {
  view(
    {
      review_plan: {
        counts: { finance: 1, legal: 1 },
        missing: 1,
        bottleneck: ["legal", "finance"],
        avoid: [],
        preserve: [],
      },
    },
    true,
  );
  expect(screen.getByText(/Legal, Finance need 1/)).toBeTruthy();
});
it("keeps the offering owner responsible until acceptance", () => {
  view({
    state: "issued",
    usable: true,
    handoff: { status: "offered", owner: "A" },
  });
  expect(screen.getByText(/仍由 User A 负责/)).toBeTruthy();
});
it("keeps current service ownership separate when evidence expires", () => {
  view({
    state: "stale",
    handoff: { status: "accepted", owner: "Delivery" },
    ticket: {
      owner_id: "Service",
      pending: "New",
      clocks: { due_at: "2027-04-01T17:30:00Z" },
    },
  });
  expect(screen.getByText(/承诺已失效/)).toBeTruthy();
  expect(screen.getByText(/User Service，User New 确认接班/)).toBeTruthy();
  expect(document.querySelector("time")?.dateTime).toBe("2027-04-01T17:30:00Z");
});
it("keeps instants unambiguous over clock changes and never guesses a missing offset", () => {
  expect(
    formatInstant("2026-11-01T05:30:00Z", true, "America/New_York"),
  ).toMatch(/01:30 GMT-04:00/);
  expect(
    formatInstant("2026-11-01T06:30:00Z", true, "America/New_York"),
  ).toMatch(/01:30 GMT-05:00/);
  expect(formatInstant("2026-11-01T06:30:00", false)).toMatch(/核对/);
  expect(formatInstant("bad", false)).toMatch(/核对/);
});
