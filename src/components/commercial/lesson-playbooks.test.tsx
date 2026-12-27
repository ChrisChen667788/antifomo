import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import type { TeamPanelProps } from "./r21-shared";
import { LearningPanel } from "./r21-learning";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const request = vi.mocked(commercialRequest);
const p: TeamPanelProps = {
  lang: "en",
  token: "synthetic",
  space: { space_id: "team", name: "Test", role: "owner" },
  opportunity: {
    id: "project",
    space_id: "team",
  } as TeamPanelProps["opportunity"],
  userId: "a",
  persona: "sales",
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
};
const state = {
  jobs: ["sales", "sa"],
  revision: 1,
  source_revision: "s",
  source_version: 2,
  proposal_revision: 3,
  can_record: true,
  patterns: {},
  entries: [],
  result: {
    handoff: "returned",
    signed: false,
    paid: false,
    issued: true,
    service: false,
  },
};
const card = {
  id: "card",
  project_id: "project",
  space_id: "team",
  kind: "procedure",
  audience: "project",
  destination: "local",
  review_ref: "ok",
  status: "approved",
  content_digest: "a".repeat(64),
  revision: 7,
  display_ttl_ms: 25000,
  skill_fields: {
    role: "销售",
    applies: "Prior meeting",
    question: "Who signs?",
    steps: "List dependencies",
    stop: "Missing owner",
    counterexample: "Procurement delayed",
    handoff: "Decision notes",
    verify: "Check signatures",
    alternative: "Request extension",
  },
};
const sa = {
  ...card,
  id: "other",
  skill_fields: {
    ...card.skill_fields,
    role: "售前",
    applies: "Tender",
    counterexample: undefined,
  },
};
const page = { items: [card, sa], next_offset: 10 };
const finder = "Search this page of playbooks";
const find = "Find local project playbooks";
const link = "Link procedure and request review";
const change = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const outcome = () => change("Outcome of this check", "no_change");
const click = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
async function open() {
  render(<LearningPanel {...p} />);
  fireEvent.click(await screen.findByText(find));
}
function select() {
  click("销售 · Prior meeting");
  click("Use this playbook");
  outcome();
}
afterEach(() => {
  cleanup();
  request.mockReset();
  vi.restoreAllMocks();
});
it("uses only local approved cards, excludes holds and out-of-scope rows, and rejects nonadvancing offsets", async () => {
  request.mockResolvedValueOnce(state).mockResolvedValueOnce({
    items: [
      { ...card, destination: "memos" },
      { ...card, review_hold: "promise_conflict" },
      { ...card, space_id: "other" },
      { ...card, project_id: "other" },
      { ...card, status: "pending" },
      { ...card, display_ttl_ms: 0 },
      { ...card, audience: "personal" },
    ],
    next_offset: 0,
  });
  await open();
  expect(
    await screen.findByText("No eligible local procedures on this page."),
  ).toBeVisible();
  expect(screen.queryByText(/Prior meeting/)).toBeNull();
  expect(screen.queryByText("Next page")).toBeNull();
  expect(request.mock.calls[1][0]).toContain("project_id=project");
});
it("finds a same-role playbook through handoff and stop terms, opens examples and preserves IME editing", async () => {
  request.mockResolvedValueOnce(state).mockResolvedValueOnce(page);
  await open();
  const input = await screen.findByLabelText(finder);
  expect(input).toHaveFocus();
  change(finder, "Ｄｅｃｉｓｉｏｎ owner");
  click("Same role only");
  expect(screen.getByText("Matched on this page · 1 / 2")).toBeVisible();
  expect(screen.queryByText("售前 · Tender")).toBeNull();
  change("Coaching content", "counterexample");
  fireEvent.keyDown(input, { key: "Enter", isComposing: true });
  expect(input).toHaveFocus();
  fireEvent.keyDown(input, { key: "Enter" });
  expect(screen.getByText("销售 · Prior meeting")).toHaveFocus();
  click("销售 · Prior meeting");
  for (const text of [
    "Who signs?",
    "Procurement delayed",
    "Request extension",
    "Decision notes",
    "Check signatures",
    "Missing owner",
  ])
    expect(screen.getByText(text)).toBeVisible();
  fireEvent.keyDown(input, { key: "Escape" });
  expect(input).toHaveValue("");
  expect(screen.getByText("售前 · Tender")).toBeVisible();
  expect(request).toHaveBeenCalledTimes(2);
});
it("keeps a filtered selection visible and submits only its pinned identity", async () => {
  request
    .mockResolvedValueOnce(state)
    .mockResolvedValueOnce(page)
    .mockResolvedValueOnce(state);
  await open();
  await screen.findByLabelText(finder);
  select();
  change(finder, "tender");
  expect(screen.getByText(/Selected playbook · 销售/)).toBeVisible();
  expect(screen.getByText("Next page")).toBeDisabled();
  click("Show selected card outside filters");
  click(link);
  await waitFor(() => expect(request).toHaveBeenCalledTimes(3));
  const body = JSON.parse(String(request.mock.calls[2][2]?.body));
  expect(body).toEqual({
    action: "observe",
    job: "sales",
    impact: "no_change",
    expected_revision: 1,
    source_revision: "s",
    proposal_revision: 3,
    idempotency_key: expect.any(String),
    procedure: {
      memory_id: "card",
      card_revision: 7,
      content_digest: card.content_digest,
    },
  });
  expect(screen.queryByText(/Prior meeting/)).toBeNull();
});
it("clears selected outcomes if the card expires during system sleep, never silently saving without the card", async () => {
  const now = Date.now();
  request.mockResolvedValueOnce(state).mockResolvedValueOnce(page);
  await open();
  await screen.findByLabelText(finder);
  select();
  vi.spyOn(Date, "now").mockReturnValue(now + 30000);
  click(link);
  expect(screen.getByText(/link and outcome were cleared/)).toBeVisible();
  expect(screen.getByLabelText("Outcome of this check")).toHaveValue("");
  expect(screen.getByText("Request role review")).toBeDisabled();
  expect(screen.queryByText(/Prior meeting/)).toBeNull();
  expect(request).toHaveBeenCalledTimes(2);
});
it("re-reads each visited page, without retaining a copy, and removes the choice on role change", async () => {
  request
    .mockResolvedValueOnce(state)
    .mockResolvedValueOnce(page)
    .mockResolvedValueOnce({ items: [sa], next_offset: null })
    .mockResolvedValueOnce({ items: [card] });
  await open();
  await screen.findByLabelText(finder);
  click("Next page");
  await screen.findByText("Previous page");
  expect(screen.queryByText("销售 · Prior meeting")).toBeNull();
  click("Previous page");
  await screen.findByText("销售 · Prior meeting");
  expect(request.mock.calls[2][0]).toContain("offset=10");
  expect(request.mock.calls[3][0]).toContain("offset=0");
  select();
  change("Review as", "sa");
  expect(screen.queryByText(link)).toBeNull();
  expect(screen.queryByText(/Prior meeting/)).toBeNull();
  expect(screen.getByLabelText("Outcome of this check")).toHaveValue("");
});
it("discards a stale lookup after hiding and rechecks access on return", async () => {
  let resolve!: (response: typeof page) => void;
  const late = new Promise<typeof page>((done) => {
    resolve = done;
  });
  request
    .mockResolvedValueOnce(state)
    .mockReturnValueOnce(late)
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "source_access_denied" }),
    );
  await open();
  const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
  fireEvent(document, new Event("visibilitychange"));
  await act(async () => resolve(page));
  expect(screen.queryByText(/Prior meeting/)).toBeNull();
  hidden.mockReturnValue(false);
  fireEvent(document, new Event("visibilitychange"));
  await waitFor(() => expect(p.onForbidden).toHaveBeenCalledWith("source"));
  expect(screen.queryByLabelText("Review as")).toBeNull();
});
it("allows consultation without offering a link when the role already recorded an observation", async () => {
  request
    .mockResolvedValueOnce({
      ...state,
      entries: [
        {
          job: "sales",
          status: "pending",
          valid: true,
          proposal_revision: 3,
          result: state.result,
          impact: "no_change",
          id: "observation",
        },
      ],
    })
    .mockResolvedValueOnce(page);
  await open();
  await screen.findByLabelText(finder);
  click("售前 · Tender");
  expect(screen.getByText(/Different role label/)).toBeVisible();
  expect(screen.getByText("Decision notes")).toBeVisible();
  expect(screen.queryByText("Use this playbook")).toBeNull();
  expect(screen.queryByText("Request role review")).toBeNull();
});
