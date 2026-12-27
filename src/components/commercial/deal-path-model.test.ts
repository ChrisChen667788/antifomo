import { expect, it } from "vitest";
import {
  buildCommittee,
  dependencies,
  scheduleBounds,
  type JointStep,
} from "./deal-path-model";
import type { Room } from "./r22-deals-data";

const entry = {
  owner: "Sales",
  at: "2029-07-21T07:00:00Z",
  note: "Check the brief",
  mine: true,
  valid: true,
  span_id: "proof",
};
const a: JointStep = {
  ...entry,
  id: "a",
  seat: "security",
  due: "2029-08-01T09:00:00Z",
  state: "done",
  moves: [],
  customer_task: "Approve",
  depends: null,
  can_move: false,
  receipt: { ...entry, action: "done" },
};
const b: JointStep = {
  ...a,
  id: "b",
  state: "open",
  receipt: undefined,
  seat: "economic",
  depends: "a",
  due: "2029-08-01T11:00:00+01:00",
};
const c: JointStep = {
  ...b,
  id: "c",
  depends: "b",
  due: "2029-08-01T14:00:00Z",
};
const fixture: Room = {
  revision: 1,
  opportunity_revision: 2,
  source_revision: "rev",
  source_version: 1,
  promise_revision: 1,
  expiry: null,
  roles: ["manager"],
  closed: false,
  stage: "lead",
  changed: false,
  blockers: [],
  categories: ["pipeline"],
  patterns: [],
  next_id: null,
  spans: [{ id: "proof", text: "Contact confirmed" }],
  paths: {
    sponsor: ["sponsor"],
    technical: ["sponsor", "technical"],
    security: ["sponsor", "technical", "security"],
    economic: ["economic"],
  },
  ledger: {
    seats: {
      sponsor: { ...entry, alias: "Operations", stance: "backing", via: null },
      technical: { ...entry, alias: "IT", stance: "backing", via: "sponsor" },
      security: {
        ...entry,
        alias: "Risk",
        stance: "backing",
        via: "technical",
      },
      economic: { ...entry, alias: "Funding", stance: "backing", via: null },
    },
    steps: [c, b, a],
  },
};

it("propagates receipt risk across introductions and dependent tasks in urgency order", () => {
  const check = buildCommittee(fixture);
  expect(check.receiptImpact("sponsor").map((s) => s.id)).toEqual([
    "c",
    "b",
    "a",
  ]);
  expect(check.receiptImpact("economic")).toEqual([]);
  expect(check.introducers("sponsor")).toEqual(["economic"]);
  expect(check.dependents("sponsor")).toEqual(["technical", "security"]);
  expect(dependencies([c, b, a], c)).toEqual({
    chain: [a, b],
    incomplete: false,
  });
});

it("never reconstructs a path from a stale prefix or from an obsolete source version", () => {
  expect(buildCommittee({ ...fixture, changed: true }).reachable).toEqual([]);
  for (const technical of [
    [],
    ["technical"],
    ["sponsor", "technical", "technical"],
    ["sponsor", "external", "technical"],
  ]) {
    const check = buildCommittee({
      ...fixture,
      paths: { ...fixture.paths, technical },
    });
    expect(check.paths.security).toEqual([]);
    expect(check.paused).toContain("technical");
    expect(check.reachable).toEqual(["sponsor", "economic"]);
  }
});
it("does not promote a declined or inconsistent introduction and flags missing citations", () => {
  const seats = fixture.ledger.seats!;
  for (const patch of [
    { stance: "veto" },
    { via: "economic" },
    { valid: false },
    { alias: " " },
  ]) {
    const check = buildCommittee({
      ...fixture,
      ledger: {
        seats: { ...seats, technical: { ...seats.technical, ...patch } },
      },
    });
    expect(check.paths.security).toEqual([]);
    expect(check.introducers("economic")).toEqual(["sponsor"]);
  }
  const check = buildCommittee({ ...fixture, spans: [] });
  expect(check.attention).toHaveLength(6);
  expect(check.source("sponsor")).toBeNull();
});
it("sorts dependent deadlines by instant and stops on missing or circular prerequisites", () => {
  const d = { ...c, depends: "a", due: "2029-08-01T10:30:00Z" };
  expect(scheduleBounds([d, b, a], a).firstChild).toBe(b);
  expect(dependencies([a, c], c)).toEqual({ chain: [], incomplete: true });
  expect(dependencies([{ ...b, depends: "c" }, c], c)).toEqual({
    chain: [],
    incomplete: true,
  });
});
