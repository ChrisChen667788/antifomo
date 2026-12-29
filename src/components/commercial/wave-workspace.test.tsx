import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import type { ReviewProps } from "./wave-lab";
import { WaveEvidence } from "./wave-evidence";
import { WaveSales } from "./wave-sales";
import { cents } from "./wave-data";
vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const props: ReviewProps = {
  language: "en",
  space: { space_id: "s", name: "Demo", role: "owner" },
  opportunity: {
    id: "one",
    space_id: "s",
    revision: 4,
  } as ReviewProps["opportunity"],
  assignees: [{ name: "Helen", user_id: "self", role: "editor" }],
  userId: "self",
  token: "token",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const lots = [
  { lot: "A", revision: "r1", count: 1 },
  { lot: "B", revision: "r2", count: 4 },
];
const hits = [
  {
    address: { lot: "A", ref: "h", document: "source" },
    text: "Clause 1",
    page: 7,
    part: 1,
  },
];
const follow = {
  revision: 2,
  project_revision: 4,
  owner: "self",
  me: "self",
  overlaps: [],
  stage: "qualified",
  followup: { state: "unknown" },
  data: {},
};
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
it("requires the exact displayed address and drops the excerpt when access is revoked", async () => {
  req
    .mockResolvedValueOnce({ lots })
    .mockResolvedValueOnce({ lots, hits, total: 1 })
    .mockRejectedValueOnce(new CommercialApiError(403, { code: "revoked" }));
  render(<WaveEvidence {...props} />);
  fireEvent.click(await screen.findByText("Open source"));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.queryByText("Clause 1")).toBeNull();
  expect(JSON.parse(String(req.mock.calls[2][2]?.body))).toEqual({
    action: "open",
    address: hits[0].address,
    lot: "A",
    revision: "r1",
    role: "presales",
  });
});
it("cancels the previous lot and ignores a late response", async () => {
  let late!: (v: unknown) => void;
  req
    .mockResolvedValueOnce({ lots })
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          late = resolve;
        }),
    )
    .mockResolvedValueOnce({ lots, hits: [], total: 0 });
  render(<WaveEvidence {...props} />);
  fireEvent.change(await screen.findByLabelText("Lot"), {
    target: { value: "B" },
  });
  await screen.findByText("No matching readable clauses");
  expect(req.mock.calls[1][2]?.signal?.aborted).toBe(true);
  late({ lots, hits, total: 1 });
  await waitFor(() => expect(screen.queryByText("Clause 1")).toBeNull());
  expect(JSON.parse(String(req.mock.calls[2][2]?.body)).revision).toBe("r2");
});
it("only broadens an unsuccessful AND search on explicit confirmation", async () => {
  req
    .mockResolvedValueOnce({ lots })
    .mockResolvedValueOnce({ lots, hits, total: 1 })
    .mockResolvedValueOnce({
      lots,
      status: "filter_conflict",
      suggested_any: 2,
      hits: [],
      total: 0,
    })
    .mockResolvedValueOnce({ lots, hits, total: 1 });
  render(<WaveEvidence {...props} />);
  await screen.findByText("Open source");
  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "budget，service" },
  });
  fireEvent.click(screen.getByText("Search"));
  const change = await screen.findByText(/Match any instead/);
  expect(req).toHaveBeenCalledTimes(3);
  fireEvent.click(change);
  await screen.findByText("Open source");
  expect(JSON.parse(String(req.mock.calls[3][2]?.body))).toMatchObject({
    mode: "any",
    terms: ["budget", "service"],
    lot: "A",
  });
});
it("requires a second reviewer and makes repeat contacts visible", async () => {
  req.mockResolvedValueOnce({
    ...follow,
    overlaps: [
      { topic: "discovery", channel: "call", at: "2026-02-01T09:00:00Z" },
    ],
    data: {
      contacts: {
        discovery: {
          pending: {
            author: "self",
            channel: "call",
            note: "Call log",
            at: "2026-02-01T10:00:00Z",
          },
        },
      },
    },
  });
  render(<WaveSales {...props} />);
  expect(await screen.findByText("Second reviewer needed")).toBeTruthy();
  expect(screen.getByText(/Another project/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Verify/ })).toBeNull();
});
it("keeps entered sales notes on conflict and requires reload", async () => {
  req
    .mockResolvedValueOnce(follow)
    .mockRejectedValueOnce(new CommercialApiError(409, { code: "conflict" }));
  render(<WaveSales {...props} />);
  fireEvent.change(await screen.findByLabelText("Contact time"), {
    target: { value: "2026-02-01T09:30" },
  });
  fireEvent.change(
    screen.getByLabelText("Source reference or withdrawal reason"),
    { target: { value: "Call log" } },
  );
  const submit = screen.getByText("Submit for review");
  fireEvent.click(submit);
  await screen.findByText(/Reload and check/);
  expect(screen.getByDisplayValue("Call log")).toBeTruthy();
  expect((submit as HTMLButtonElement).disabled).toBe(true);
  expect(JSON.parse(String(req.mock.calls[1][2]?.body))).toMatchObject({
    action: "contact",
    expected: 2,
    project_revision: 4,
  });
});
it("preserves minor units and rejects rounded, negative and non-finite input", () => {
  expect(cents("0.29")).toBe(29);
  expect(cents("999999999999.99")).toBe(99999999999999);
  for (const s of ["0.001", "01", "Infinity", "4e3", "-1", "12.000", ""])
    expect(cents(s)).toBeNull();
});

const verified = {
  lots,
  hits,
  total: 1,
  index: { active: false, complete: 0, size: 1, batch: 100, undo: false },
  dictionary: { version: 1, aliases: {} },
};
it("does not upload a citation from another project and asks before opening a rebased reference", async () => {
  req
    .mockResolvedValueOnce({ lots })
    .mockResolvedValueOnce(verified)
    .mockResolvedValueOnce({
      ...verified,
      hits: undefined,
      location: { status: "review_rebase", address: hits[0].address },
    });
  render(<WaveEvidence {...props} />);
  const label = await screen.findByLabelText(
    "Verify a citation or manifest from this lot",
  );
  const load = (project_id: string) =>
    fireEvent.change(label, {
      target: {
        files: [
          {
            size: 128,
            text: async () =>
              JSON.stringify({
                address: { project_id, space_id: "s", lot: "A" },
                paragraph_digest: "abc",
              }),
          },
        ],
      },
    });
  load("other");
  await screen.findByText(/Invalid file/);
  expect(req).toHaveBeenCalledTimes(2);
  load("one");
  await screen.findByText("Revision changed. Review required.");
  expect(req).toHaveBeenCalledTimes(3);
  expect(JSON.parse(String(req.mock.calls[2][2]?.body)).action).toBe("locate");
});
it("only sends the selected reference for calibration and distinguishes an idle semantic channel", async () => {
  req
    .mockResolvedValueOnce({ lots })
    .mockResolvedValueOnce(verified)
    .mockResolvedValueOnce({
      ...verified,
      calibration: {
        hit_at_5: { keyword: 1, semantic: 0, experience: 0, fusion: 1 },
      },
      semantic: false,
    });
  render(<WaveEvidence {...props} />);
  fireEvent.click(await screen.findByText("Mark as relevant"));
  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "Alpha" },
  });
  fireEvent.click(screen.getByText("Check current keywords"));
  await screen.findByText(/Semantics Not run/);
  expect(JSON.parse(String(req.mock.calls[2][2]?.body))).toMatchObject({
    action: "evaluate",
    relevant: ["h"],
    terms: ["Alpha"],
  });
  expect(String(req.mock.calls[2][2]?.body)).not.toContain("Clause 1");
});

it("preserves business project and group context across languages without exposing review links to viewers", async () => {
  const { reviewLinks } = await import("./wave-links");
  const cn = reviewLinks(props.space, "one", false);
  const en = reviewLinks(props.space, "one", true);
  expect(cn).toHaveLength(7);
  expect(en.find((item) => item.label === "AI presentation studio")?.route).toEqual({
    tab: "business", section: "presales", opportunityId: "one", tool: "slides",
  });
  expect(cn.map((x) => x.route)).toEqual(en.map((x) => x.route));
  expect(cn.find((x) => x.label === "原文核对")?.route).toEqual({
    tab: "business",
    section: "history",
    opportunityId: "one",
    tool: "evidenceCheck",
  });
  expect(reviewLinks({ ...props.space, role: "viewer" }, "one", false)).toEqual(
    [],
  );
  expect(reviewLinks(props.space, "", false)).toEqual([]);
});
