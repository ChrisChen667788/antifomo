import {
  render,
  screen,
  fireEvent,
  cleanup,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import type { TeamPanelProps } from "./r21-shared";
import type { Board, Book } from "./r22-bids-data";
import { BidsPanel } from "./r22-bids";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const send = vi.mocked(commercialRequest);
const p: TeamPanelProps = {
  token: "local",
  userId: "a",
  persona: "sales",
  space: { space_id: "s", name: "Test", role: "owner" },
  lang: "en",
  opportunity: { id: "procurement" } as TeamPanelProps["opportunity"],
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
};
const state: Board = {
  basis: "basis",
  revision: 5,
  roles: ["sales", "manager"],
  team: [
    { id: "a", name: "Anne" },
    { id: "b", name: "Bo" },
  ],
  closed: false,
  as_of: "2026-06-01T12:00:00Z",
  books: [],
  events: [],
  spans: [{ id: "signal", page: 9, text: "Provide a narrative." }],
};
const lot: Book = {
  id: "v1",
  lot: "6",
  title: "Schedule B",
  ready: false,
  counts: { unassigned: 2 },
  deadline: "2029-07-01T09:00:00Z",
  decision_live: false,
  rows: [
    {
      line: 1,
      number: 4,
      page: 8,
      hint: "required",
      text: "Supplier must train team",
      status: "unassigned",
    },
    {
      line: 2,
      number: 7,
      page: 9,
      hint: "required",
      text: "Must hand over",
      status: "unassigned",
    },
  ],
};
const active = { ...state, books: [lot] };
const change = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
async function last() {
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  return JSON.parse(String(send.mock.calls[1][2]?.body));
}
afterEach(() => {
  cleanup();
  send.mockReset();
  vi.clearAllMocks();
});
it("2.253 only checks FTS on explicit request and respects the server retry window", async () => {
  const feed = { ocid: "bound", notice: "07", checked: state.as_of, lots: [] };
  send.mockResolvedValueOnce({ ...state, feed }).mockResolvedValueOnce({
    ...state,
    feed: { ...feed, block: "check_feed" },
    probe: {
      state: "limited",
      at: state.as_of,
      retry: "2026-06-01T13:00:00Z",
    },
  });
  render(<BidsPanel {...p} />);
  const button = await screen.findByText("Compare with Find a Tender");
  expect(send.mock.calls[0][0]).toBe(
    "/api/commercial/opportunities/procurement/bidroom",
  );
  expect(send).toHaveBeenCalledTimes(1);
  fireEvent.click(button);
  expect(await last()).toEqual({
    action: "probe",
    basis: "basis",
    expected_revision: 5,
    idempotency_key: expect.any(String),
  });
  expect(await screen.findByText(/Rate limit/)).toBeTruthy();
  expect(screen.getByText("Compare with Find a Tender")).toBeDisabled();
  expect(screen.queryByText("Build checklist")).toBeNull();
});
it("2.255 submits a pinned excerpt with its page and no file path", async () => {
  send.mockResolvedValueOnce(state).mockResolvedValueOnce(active);
  render(<BidsPanel {...p} />);
  await screen.findByText("Build checklist");
  change("Lot code", "6");
  change("Submission deadline (local)", "2029-07-02T12:00");
  change("Document and revision", "Rev 6");
  change("Evidence source", "signal");
  change("Notice, lot and amendment check", "Latest notice reviewed");
  expect(screen.getByLabelText("Source excerpt")).toHaveAttribute("readonly");
  fireEvent.click(screen.getByText("Build checklist"));
  expect(await last()).toEqual({
    action: "edition",
    lot: "6",
    title: "Rev 6",
    span: "signal",
    text: "Provide a narrative.",
    page: 9,
    deadline: new Date("2029-07-02T12:00").toISOString(),
    confirmation: "Latest notice reviewed",
    basis: "basis",
    expected_revision: 5,
    idempotency_key: expect.any(String),
  });
});
it("2.258 preserves the selected row across a scoped batch assignment", async () => {
  send
    .mockResolvedValueOnce(active)
    .mockResolvedValueOnce({ ...active, revision: 6 });
  render(<BidsPanel {...p} />);
  fireEvent.click(await screen.findByText("Must hand over"));
  change("Response owner", "b");
  change("Internal deadline (local)", "2028-06-01T13:10");
  fireEvent.click(screen.getByLabelText(/Assign all unassigned/));
  fireEvent.click(screen.getByRole("button", { name: "Assign" }));
  expect(await last()).toMatchObject({
    action: "assign",
    line: 2,
    owner: "b",
    category: "required",
    same_hint: true,
  });
  expect(await screen.findByText("Page 9 · Line 7")).toBeTruthy();
});
it("2.262 hides self-review and clears the excerpt on revoked access", async () => {
  const self = {
    ...lot.rows[0],
    status: "review",
    owner: { actor: "a" },
    response: {
      text: "Included",
      reference: "Ref7",
      valid_to: "2029-06-30T12:00:00Z",
      variance: false,
      quote: "Sensitive response",
    },
  };
  send
    .mockResolvedValueOnce({ ...state, books: [{ ...lot, rows: [self] }] })
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "source_access_denied" }),
    );
  render(<BidsPanel {...p} lang="zh" />);
  expect(
    await screen.findByText("Sensitive response", { selector: "blockquote" }),
  ).toBeTruthy();
  expect(screen.queryByText("保存复核")).toBeNull();
  fireEvent.click(screen.getByText("刷新"));
  await waitFor(() => expect(p.onForbidden).toHaveBeenCalledWith("source"));
  expect(screen.queryByText("Sensitive response")).toBeNull();
});
it("2.264 presents an internal checksum for acknowledgment, not outbound submission", async () => {
  const live = {
    ...lot,
    checksum: "a".repeat(64),
    decision: { actor: "b", proceed: true, reason: "Complete" },
    decision_live: true,
    packet: { lines: [] },
  };
  send
    .mockResolvedValueOnce({ ...state, books: [live] })
    .mockResolvedValueOnce({
      ...state,
      books: [{ ...live, receipt: { actor: "a", at: state.as_of } }],
    });
  render(<BidsPanel {...p} />);
  fireEvent.click(await screen.findByText("Verify and acknowledge handoff"));
  expect(await last()).toMatchObject({
    action: "verify",
    checksum: live.checksum,
    edition: "v1",
  });
  expect(await screen.findByText(/Handoff verified/)).toBeTruthy();
});
