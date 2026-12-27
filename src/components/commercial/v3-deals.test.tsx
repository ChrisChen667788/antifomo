import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { commercialRequest } from "@/lib/api/commercial";
import type { TeamPanelProps } from "./r21-shared";
import { DealsPanel } from "./r22-deals";
import { localTimeChoices, preview, type DecisionView } from "./v3-deals-data";

vi.mock("@/lib/api/commercial", async (real) => ({
  ...(await real<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const request = vi.mocked(commercialRequest);
afterEach(() => {
  cleanup();
  request.mockReset();
});
const props = {
  token: "test",
  lang: "en",
  userId: "sales",
  space: { space_id: "space" },
  opportunity: { id: "deal" },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as TeamPanelProps;
const view: DecisionView = {
  people: [
    {
      id: "p",
      seats: ["technical"],
      active: true,
      alias: "Alex",
      org: "HQ",
      direct: true,
    },
  ],
  matters: [
    {
      id: "a",
      org: "HQ",
      lot: "01",
      topic: "Budget",
      active: true,
      present: [],
      missing: [],
      yes: [],
      veto: false,
      deciders: [],
    },
  ],
  users: [],
  links: [],
  routes: {},
  limited: false,
  grants: [],
  opinions: [],
  tasks: [
    {
      id: "task",
      person: "p",
      state: "open",
      matter: "a",
      depends: [],
      gate: "all",
      customer_task: "Test pilot",
      can_edit: true,
      supported: true,
      due: "2030-05-01T01:00:00Z",
    },
  ],
  receipts: [],
  trials: [],
  priorities: [],
  changes: [],
  blockers: [],
  handoffs: [],
  fingerprint: "v1",
};
const room = {
  revision: 4,
  roles: ["sales"],
  stage: "lead",
  opportunity_revision: 3,
  promise_revision: 2,
  source_revision: "sig",
  source_version: 1,
  spans: [{ id: "quote", text: "Pilot approved. Budget pending." }],
  paths: {},
  blockers: ["sponsor", "decision"],
  categories: ["pipeline"],
  next_id: null,
  patterns: [],
  ledger: {},
  decision: view,
};
const click = async (name: string) =>
  fireEvent.click(await screen.findByRole("button", { name }));
const change = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
const save = () => click("Save decision record");
const payload = () => JSON.parse(String(request.mock.calls[1][2]?.body));
it("adds a second reviewer with two seats, tied to source and expected revisions", async () => {
  request
    .mockResolvedValueOnce(room)
    .mockResolvedValueOnce({ ...room, revision: 5 });
  render(<DealsPanel {...props} />);
  await click("Add participant");
  change("Project alias", "Alex");
  change("Organisation", "HQ");
  change("Rationale", "One participant, two seats");
  await save();
  expect(screen.getByRole("alert")).toHaveTextContent("Select the required");
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("checkbox", { name: "Technical lead" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Legal" }));
  await save();
  expect(payload()).toMatchObject({
    action: "decision",
    expected_revision: 4,
    source_revision: "sig",
    opportunity_revision: 3,
    span_id: "quote",
    change: {
      kind: "person",
      alias: "Alex",
      org: "HQ",
      seats: ["technical", "legal"],
    },
  });
});
it("simulates without posting or fabricating another path", async () => {
  request.mockResolvedValue(room);
  render(<DealsPanel {...props} />);
  fireEvent.change(
    await screen.findByRole("combobox", { name: /Simulate removal/ }),
    { target: { value: "p" } },
  );
  await waitFor(() =>
    expect(request.mock.calls[1][0]).toContain("/dealroom?excluded=p"),
  );
  expect(request.mock.calls[1][2]).toBeUndefined();
});
it("rejects invented meeting excerpts and binds the corrected line to one task", async () => {
  request
    .mockResolvedValueOnce(room)
    .mockResolvedValueOnce({ ...room, revision: 5 });
  render(<DealsPanel {...props} />);
  await click("Actions");
  await click("Capture minutes");
  fireEvent.click(screen.getByRole("checkbox", { name: /Test pilot/ }));
  change("Receipt excerpt", "Made up");
  change("Decision", "yes");
  change("Rationale", "Review completed");
  await save();
  expect(screen.getByRole("alert")).toHaveTextContent("Quote the source");
  change("Receipt excerpt", "Pilot approved");
  await save();
  expect(payload().change).toEqual({
    kind: "minutes",
    items: [
      {
        quote: "Pilot approved",
        person: "p",
        matter: "a",
        item: "task",
        opinion: "yes",
      },
    ],
  });
});
it("highlights impacted descendants while keeping independent work unchanged", () => {
  const item = view.tasks[0];
  const info = preview(
    [
      item,
      { ...item, id: "next", depends: ["task"], due: "2030-05-02T11:00:00Z" },
      { ...item, id: "independent" },
    ],
    { task: "2030-05-03T11:00:00Z" },
  );
  expect(info.get("task")?.conflict).toBe(true);
  expect(info.get("next")?.affected).toBe(true);
  expect(info.get("independent")?.affected).toBe(false);
});

const oldGrant = {
  id: "expired",
  matter: "a",
  right: "decide",
  person: "p",
  starts: "2030-01-01T00:00:00Z",
  until: "2030-04-01T00:00:00Z",
  active: false,
  transferable: false,
};
const freshGrant = {
  ...oldGrant,
  id: "renew",
  active: true,
  until: "2030-06-01T00:00:00Z",
};
const reconnectView: DecisionView = {
  ...view,
  tasks: [
    {
      ...view.tasks[0],
      authority: "expired",
      state: "waiting",
      supported: false,
      can_reconnect: true,
      assignee: "u",
      role: "sales",
    },
  ],
  users: [
    { id: "u", roles: ["sales", "sa"], name: "Sales rep", self: true },
    { id: "another", roles: ["sa"], name: "Someone else", self: false },
  ],
  grants: [
    oldGrant,
    { ...freshGrant, id: "wrong-right", right: "recommend" },
    { ...freshGrant, id: "wrong-lot", matter: "b" },
    { ...freshGrant, id: "too-short", until: view.tasks[0].due },
    freshGrant,
  ],
  receipts: [
    {
      id: "old",
      historical: true,
      item: "task",
      opinion: "yes",
      quote: "Pilot approved",
      withdrawn: false,
      mine: true,
      person: "p",
    },
  ],
};

it("offers only an equivalent in-scope mandate and keeps the owner's role unless a manager reassigns", async () => {
  request
    .mockResolvedValueOnce({ ...room, decision: reconnectView })
    .mockResolvedValueOnce({ ...room, revision: 5 });
  render(<DealsPanel {...props} />);
  await click("Actions");
  expect(screen.getByText(/Historical receipt/)).toBeVisible();
  expect(
    screen.queryByRole("button", { name: "Withdraw interpretation" }),
  ).toBeNull();
  await click("Renew task authority");
  expect(
    Array.from(
      (screen.getByLabelText("Replacement authority") as HTMLSelectElement)
        .options,
    ).map((o) => o.value),
  ).toEqual(["", "renew"]);
  expect(
    Array.from(
      (screen.getByLabelText("Internal owner") as HTMLSelectElement).options,
    ).map((o) => o.value),
  ).toEqual(["", "u/sales"]);
  change("Replacement authority", "renew");
  change("Rationale", "Renew authority for this task");
  await save();
  expect(payload().change).toEqual({
    kind: "reconnect",
    item: "task",
    authority: "renew",
    assignee: "u",
    role: "sales",
  });
});

it("does not allow submission without a matching renewal or with no assignment", async () => {
  request.mockResolvedValueOnce({
    ...room,
    decision: { ...reconnectView, grants: [oldGrant] },
  });
  render(<DealsPanel {...props} />);
  await click("Actions");
  await click("Renew task authority");
  expect(screen.getByText(/No matching authority/)).toBeVisible();
  expect(
    screen.getByRole("button", { name: "Save decision record" }),
  ).toBeDisabled();
  expect(request).toHaveBeenCalledTimes(1);
});

it("resolves ordinary and ambiguous local deadlines without shifting daylight gaps", () => {
  expect(localTimeChoices("2026-03-08T02:30", "America/New_York")).toEqual([]);
  expect(localTimeChoices("2026-11-01T01:30", "America/New_York")).toEqual([
    "2026-11-01T05:30:00.000Z",
    "2026-11-01T06:30:00.000Z",
  ]);
  expect(localTimeChoices("2026-04-05T01:45", "Australia/Lord_Howe")).toEqual([
    "2026-04-04T14:45:00.000Z",
    "2026-04-04T15:15:00.000Z",
  ]);
  expect(localTimeChoices("2026-04-05T01:45", "Asia/Shanghai")).toEqual([
    "2026-04-04T17:45:00.000Z",
  ]);
  expect(localTimeChoices("2026-02-30T00:00", "Asia/Shanghai")).toEqual([]);
});

it("asks for the exact Unicode position when minutes repeat the same phrase", async () => {
  request
    .mockResolvedValueOnce({
      ...room,
      spans: [{ id: "quote", text: "📑技术同意，费用同意。" }],
    })
    .mockResolvedValueOnce({ ...room, revision: 5 });
  render(<DealsPanel {...props} />);
  await click("Actions");
  await click("Capture minutes");
  fireEvent.click(screen.getByRole("checkbox", { name: /Test pilot/ }));
  change("Decision", "yes");
  change("Rationale", "Review both occurrences");
  change("Receipt excerpt", "同意");
  expect(
    Array.from(
      (screen.getByLabelText("Which occurrence?") as HTMLSelectElement).options,
    ).map((o) => o.value),
  ).toEqual(["", "3", "8"]);
  change("Which occurrence?", "8");
  await save();
  expect(payload().change.items[0]).toMatchObject({ quote: "同意", offset: 8 });
});

it("submits unambiguous dates as the selected instant without changing independent work", async () => {
  request
    .mockResolvedValueOnce(room)
    .mockResolvedValueOnce({ ...room, revision: 5 });
  render(<DealsPanel {...props} />);
  await click("Actions");
  await click("Reschedule tasks");
  fireEvent.click(screen.getByRole("checkbox", { name: /Test pilot/ }));
  change("New date", "2030-06-02T09:00");
  change("Rationale", "Reschedule pilot");
  await save();
  expect(payload().change.items).toEqual([
    { item: "task", due: new Date("2030-06-02T09:00").toISOString() },
  ]);
});

it("jumps to the actual task and keeps checks beyond the first three accessible", async () => {
  const action = { reason: "action", item: "task" };
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      priorities: [action],
      blockers: [action, { reason: "quorum", item: "a" }],
    },
  });
  render(<DealsPanel {...props} />);
  await click("Check actions Test pilot");
  expect(document.activeElement?.getAttribute("data-review-item")).toBe("task");
  fireEvent.click(screen.getByText(/More checks/));
  await click("Verify panel & quorum HQ / 01 / Budget");
  expect(document.activeElement?.getAttribute("data-review-item")).toBe("a");
  expect(request).toHaveBeenCalledTimes(1);
});
it("compares loss of independent routes while excluding the removed participant", async () => {
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      people: [...view.people, { ...view.people[0], id: "q", alias: "Sam" }],
      routes: { q: { independent: 2, paths: [], shared: [] } },
      simulation: {
        excluded: "p",
        routes: { q: { independent: 1, paths: [["q"]], shared: [] } },
        limited: false,
      },
    },
  });
  render(<DealsPanel {...props} />);
  expect(
    await screen.findByText(/Other participants losing independent routes · 1/),
  ).toBeVisible();
  expect(screen.getByText(/Sam .* 2 → 1/)).toBeVisible();
  expect(
    screen.getByText("Direct route"),
  ).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
});

it("keeps contact paths visible, with expired relationship evidence in one expandable register", async () => {
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      links: [
        {
          id: "r",
          origin: "HQ",
          target: "Branch",
          active: false,
          relation: "parent",
        },
      ],
      routes: { p: { independent: 1, paths: [["p"]], shared: [] } },
    },
  });
  render(<DealsPanel {...props} />);
  const summary = await screen.findByText(/Relationship details/);
  expect(summary).toHaveTextContent("Inactive 1");
  expect(summary.closest("details")).not.toHaveAttribute("open");
  expect(
    screen.getByText("Direct route"),
  ).toBeVisible();
  fireEvent.click(summary);
  expect(screen.getByText(/HQ has subsidiary Branch/)).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
});

it("follows an introduction by participant ID and restores focus without writing, even for two identical aliases", async () => {
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      people: [
        ...view.people,
        { ...view.people[0], id: "q", direct: false, org: "South" },
      ],
      routes: {
        p: { independent: 1, paths: [["p"]], shared: [] },
        q: { independent: 1, paths: [["p", "q"]], shared: ["p"] },
      },
    },
  });
  render(<DealsPanel {...props} />);
  const go = await screen.findByRole("button", {
    name: /Locate introducer.*Alex.*#1/,
  });
  fireEvent.click(go);
  expect(document.querySelector('[data-review-item="p"]')).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "Back to introduction" }));
  expect(go).toHaveFocus();
  fireEvent.change(screen.getByLabelText("Filter by organisation"), {
    target: { value: "South" },
  });
  expect(
    screen.queryByRole("button", { name: /Locate introducer/ }),
  ).toBeNull();
  expect(
    screen.getByRole("list", { name: "Introduction sequence" }),
  ).toHaveTextContent("Alex");
  expect(request).toHaveBeenCalledTimes(1);
});

it("uses authorised independent paths, scopes the coverage counts and restores the exact summary button", async () => {
  const alex = view.people[0];
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      people: [
        alex,
        {
          ...alex,
          id: "q",
          alias: "Sam",
          direct: false,
          org: "South",
          span_id: "quote",
          valid: true,
        },
        { ...alex, id: "r", alias: "Jo", direct: false, org: "South" },
        { ...alex, id: "s", alias: "Max", direct: false, org: "South" },
      ],
      routes: {
        p: { independent: 1, paths: [["p"]], shared: [] },
        q: {
          independent: 1,
          paths: [
            ["p", "q"],
            ["p", "s", "q"],
          ],
          shared: ["p"],
        },
        s: {
          independent: 2,
          paths: [
            ["p", "s"],
            ["q", "s"],
          ],
          shared: [],
        },
      },
    },
  });
  render(<DealsPanel {...props} />);
  const entry = await screen.findByRole("button", {
    name: /Dependent · 1 person/,
  });
  expect(
    screen.getByRole("button", { name: /Direct or multiple · 2/ }),
  ).toBeVisible();
  expect(
    screen.getByRole("button", { name: /Review · 1 person/ }),
  ).toBeVisible();
  fireEvent.click(entry);
  const row = document.querySelector('[data-review-item="q"]')!;
  expect(row).toHaveFocus();
  expect(row.querySelector("details")).not.toHaveAttribute("open");
  fireEvent.click(row.querySelector("summary")!);
  expect(row.querySelector("blockquote")).toHaveTextContent("Pilot approved.");
  expect(row.querySelector("blockquote")).toBeVisible();
  expect(row).toHaveTextContent("Shared introducer · Alex");
  await click("Back to coverage");
  expect(entry).toHaveFocus();
  change("Filter by organisation", "South");
  expect(
    screen.getByRole("button", { name: /Direct or multiple · 1/ }),
  ).toBeVisible();
  expect(row.querySelector("details")).not.toHaveAttribute("open");
  expect(request).toHaveBeenCalledTimes(1);
});

it("never presents tentative routes as direct or independent when a traversal was truncated", async () => {
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      limited: true,
      people: [...view.people, { ...view.people[0], id: "q", direct: false }],
      routes: {
        p: { independent: 1, paths: [["p"]], shared: [] },
        q: { independent: 1, paths: [["p", "q"]], shared: ["p"] },
      },
    },
  });
  render(<DealsPanel {...props} />);
  expect(await screen.findByText("Path limit reached")).toBeVisible();
  expect(screen.queryByRole("group", { name: "Contact coverage" })).toBeNull();
  expect(
    screen.queryByRole("button", { name: /Locate introducer/ }),
  ).toBeNull();
  expect(
    screen.queryByText(/Direct route/),
  ).toBeNull();
  expect(screen.queryByText(/Not reachable/)).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});
it("separates a preview exclusion from an expired seat and a lost route", async () => {
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      people: [
        ...view.people,
        { ...view.people[0], id: "q", alias: "Sam", active: false },
        { ...view.people[0], id: "r", alias: "Chris", direct: false },
      ],
      simulation: { excluded: "p", limited: false, routes: {} },
    },
  });
  render(<DealsPanel {...props} />);
  expect(await screen.findByText("Excluded in preview")).toBeVisible();
  expect(screen.getByText("Verify seat")).toBeVisible();
  expect(screen.getByText("Not reachable")).toBeVisible();
  expect(
    screen.getByRole("button", { name: /Review · 2 people/ }),
  ).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
});

it("maps common dependencies across all routes, never counting duplicate examples, and returns focus", async () => {
  const person = view.people[0];
  const direct = (id: string) => ({
    independent: 1,
    paths: [[id]],
    shared: [],
  });
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      people: [
        person,
        { ...person, id: "q", org: "South", alias: "Lin", direct: false },
        { ...person, id: "r", org: "South", alias: "Wu", direct: false },
        { ...person, id: "s", org: "South", alias: "Li", direct: false },
        { ...person, id: "t", alias: "Ty", active: false },
        { ...person, id: "u", alias: "Pat" },
      ],
      routes: {
        p: direct("p"),
        q: { independent: 1, paths: [["p", "q"]], shared: ["p"] },
        r: {
          independent: 1,
          paths: [["p", "q", "r"]],
          shared: ["q", "p", "p"],
        },
        // The two displayed paths share p, but the full traversal does not.
        s: {
          independent: 1,
          paths: [
            ["p", "s"],
            ["p", "q", "s"],
          ],
          shared: [],
        },
        t: { independent: 1, paths: [["p", "t"]], shared: ["p"] },
        u: direct("u"),
      },
    },
  });
  render(<DealsPanel {...props} />);
  const toggle = await screen.findByRole("button", { name: "Referral map" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(toggle);
  const choose = screen.getByRole("combobox", { name: "Key introducer" });
  expect(choose).toHaveValue("p");
  expect(choose).toHaveTextContent("Alex · #1 · 2 dependents");
  const nodes = () =>
    Array.from(document.querySelectorAll("[data-dependency-target]"));
  expect(nodes()).toHaveLength(2);
  expect(nodes()[0]).toHaveTextContent("Lin");
  expect(nodes()[1]).toHaveTextContent("Wu");
  fireEvent.change(choose, { target: { value: "q" } });
  expect(nodes()).toHaveLength(1);
  const target = nodes()[0];
  fireEvent.click(target);
  expect(document.querySelector('[data-review-item="r"]')).toHaveFocus();
  await click("Back to coverage");
  expect(target).toHaveFocus();
  expect(choose).toHaveValue("q");
  change("Filter by organisation", "South");
  expect(nodes()).toHaveLength(0);
  await click("Referral map");
  expect(nodes()).toHaveLength(2);
  expect(screen.getByText(/Alex · #1 · Other organisation/)).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
});

it("drops dependency claims when the read-only preview has incomplete or excluded sources", async () => {
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      people: [
        ...view.people,
        { ...view.people[0], id: "r" },
        { ...view.people[0], id: "s" },
      ],
      simulation: {
        excluded: "p",
        limited: false,
        routes: {
          r: { independent: 1, paths: [["p", "r"]], shared: ["p"] },
          s: { independent: 1, paths: [["s"]], shared: [] },
        },
      },
    },
  });
  render(<DealsPanel {...props} />);
  await screen.findByRole("group", { name: "Contact coverage" });
  expect(screen.queryByRole("button", { name: "Referral map" })).toBeNull();
});

it("joins a single hop to its introducer without losing the ordered multi-hop trail", async () => {
  const p = { ...view.people[0], org: undefined };
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      matters: [],
      people: [
        p,
        { ...p, id: "q", alias: "Jo", direct: false },
        { ...p, id: "r", alias: "Sam", direct: false },
      ],
      routes: {
        p: { independent: 1, paths: [["p"]], shared: [] },
        q: { independent: 1, paths: [["p", "q"]], shared: ["p"] },
        r: { independent: 1, paths: [["p", "q", "r"]], shared: ["q", "p"] },
      },
    },
  });
  render(<DealsPanel {...props} />);
  await screen.findByRole("group", { name: "Contact coverage" });
  expect(screen.queryByLabelText("Filter by organisation")).toBeNull();
  expect(screen.getByLabelText(/Simulate removal/)).toBeEnabled();
  const people = screen.getByRole("navigation", { name: "Decision sections" });
  expect(within(people).getByRole("button", { name: "People" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  const single = document.querySelector('[data-review-item="q"]')!;
  expect(single).toHaveAttribute("data-via", "true");
  const route = single.querySelector("ol button")!;
  expect(route).toHaveTextContent("Needs introduction");
  expect(route).toHaveTextContent("Alex · #1");
  expect(single.querySelector("summary")).not.toHaveTextContent(
    "Needs introduction",
  );
  const two = document.querySelector('[data-review-item="r"]')!;
  expect(two).not.toHaveAttribute("data-via");
  expect(two.querySelector("summary")).toHaveTextContent("Needs introduction");
  expect(two.querySelector("ol")).toHaveTextContent(/Alex · #1.*Jo · #2/);
  const hops = within(two.querySelector("ol")!).getAllByRole("button");
  expect(hops).toHaveLength(2);
  expect(hops[0]).toHaveAccessibleName("Locate introducer · Alex · #1");
  expect(hops[1]).toHaveAccessibleName("Locate introducer · Jo · #2");
  fireEvent.click(hops[1]);
  expect(single).toHaveFocus();
  await click("Back to introduction");
  expect(hops[1]).toHaveFocus();
  fireEvent.click(route);
  expect(document.querySelector('[data-review-item="p"]')).toHaveFocus();
  await click("Back to introduction");
  expect(route).toHaveFocus();
  expect(request).toHaveBeenCalledTimes(1);
});

it("shows the single available introducer without a redundant selector", async () => {
  const p = view.people[0];
  request.mockResolvedValueOnce({
    ...room,
    decision: {
      ...view,
      people: [p, { ...p, id: "q", alias: "Jo", direct: false }],
      routes: {
        p: { independent: 1, paths: [["p"]], shared: [] },
        q: { independent: 1, paths: [["p", "q"]], shared: ["p"] },
      },
    },
  });
  render(<DealsPanel {...props} />);
  await click("Referral map");
  expect(screen.queryByRole("combobox", { name: "Key introducer" })).toBeNull();
  expect(screen.getByText("Key introducer · 1 dependent")).toBeVisible();
  const target = document.querySelector("[data-dependency-target]")!;
  expect(target).toHaveTextContent("Jo · #2");
  fireEvent.click(target);
  expect(document.querySelector('[data-review-item="q"]')).toHaveFocus();
  await click("Back to coverage");
  expect(target).toHaveFocus();
  expect(request).toHaveBeenCalledTimes(1);
});
