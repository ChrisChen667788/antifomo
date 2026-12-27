import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { commercialRequest } from "@/lib/api/commercial";
import { VolumeReader } from "./v3-volumes";
import type { Board } from "./r22-bids-data";
import type { Desk, Line, Volume } from "./v3-volumes-data";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const send = vi.mocked(commercialRequest);
const board: Board = {
  basis: "basis",
  revision: 0,
  roles: ["manager"],
  team: [
    { id: "m", name: "Mira" },
    { id: "s", name: "Sky" },
  ],
  closed: false,
  as_of: "2026-07-01T12:00:00Z",
  books: [],
  events: [],
  spans: [],
};
const props = {
  board,
  lang: "en" as const,
  userId: "s",
  oid: "procurement",
  token: "local",
  dirty: false,
  invalidate: vi.fn(),
};
const row: Line = {
  ref: "r1",
  line: 1,
  part: 1,
  location: "p.1",
  page: 1,
  mandatory: true,
  text: "Training",
  task: "new",
  common: [],
  owner: "s",
  status: "respond",
  required: [],
  needs_proof: false,
  needs_metric: false,
};
const volume: Volume = {
  id: "v",
  lot: "A",
  title: "Framework",
  issuer: "OEM",
  bidder: "Direct",
  product: "Server",
  delegated: false,
  deadline: board.as_of,
  opening: board.as_of,
  performance: board.as_of,
  total: 2,
  parts: [
    {
      part: 1,
      start: 1,
      end: 2,
      name: "A.pdf",
      digest: "digest",
      attempts: 1,
      version: "test",
      readable: true,
      status: "done",
      count: 2,
    },
  ],
  rows: [row, { ...row, ref: "r2", text: "Service hours", page: 2, line: 2 }],
  ready: false,
  frozen: false,
  before: [],
  maps: [],
  suggestions: {},
  counts: {
    pages: 2,
    total: 2,
    applicable: 2,
    reviewed: 0,
    proofs: 0,
    usable: 0,
    arbitrations: 0,
  },
  missing: [],
  manifest_missing: [],
  unassigned: [],
  spans: [],
};
const desk: Desk = {
  basis: board.basis,
  revision: 6,
  roles: ["sa"],
  volumes: [volume],
  proofs: [],
  position_revision: 3,
  position: { volume: "v", part: 1, ref: "r2", offset: 0 },
};
afterEach(() => {
  cleanup();
  send.mockReset();
});
it("loads on demand, waits for explicit resume and sends an opaque personal locator only", async () => {
  send.mockResolvedValue(desk);
  render(<VolumeReader {...props} />);
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  await screen.findByRole("heading", { name: /Original page 1/ });
  fireEvent.click(screen.getByRole("button", { name: "Resume page 2" }));
  expect(screen.getByRole("heading", { name: /Original page 2/ })).toBeTruthy();
  fireEvent.click(
    screen.getByRole("button", { name: "Save reading position" }),
  );
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  const payload = JSON.parse(String(send.mock.calls[1][2]?.body));
  expect(payload).toEqual({
    action: "position",
    volume: "v",
    position_revision: 3,
    ref: "r2",
    expected_revision: 6,
    basis: "basis",
    idempotency_key: expect.any(String),
  });
});
it("records a reply and a nested evidence requirement with no implicit review", async () => {
  send.mockResolvedValue(desk);
  render(<VolumeReader {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  fireEvent.change(await screen.findByLabelText("New internal response"), {
    target: { value: "Six visits" },
  });
  fireEvent.click(screen.getByLabelText("Evidence required"));
  fireEvent.click(screen.getByRole("button", { name: "Make a group" }));
  screen.getAllByLabelText("Proof type").forEach((input, index) =>
    fireEvent.change(input, {
      target: { value: index ? "Annex" : "Report" },
    }),
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Submit for internal review" }),
  );
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  const payload = JSON.parse(String(send.mock.calls[1][2]?.body));
  expect(payload).toMatchObject({
    action: "respond",
    ref: "r1",
    note: "Six visits",
    rule: { children: [{ kind: "Report" }, { kind: "Annex" }] },
  });
  expect(payload.approve).toBeUndefined();
});
it("shows page gaps and a stale position never restores a different edition", async () => {
  send.mockResolvedValue({
    ...desk,
    position: null,
    volumes: [
      { ...volume, missing: [[301, 301]], manifest_missing: [[301, 301]] },
    ],
  });
  render(<VolumeReader {...props} lang="zh" />);
  fireEvent.click(screen.getByRole("button", { name: "长卷与证明" }));
  expect(await screen.findByText(/登记缺页.*301/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /续读/ })).toBeNull();
  expect(screen.queryByRole("button", { name: /冻结/ })).toBeNull();
});

it("keeps attachment inspection opt-in and marks hidden values and missing labels", async () => {
  send.mockResolvedValueOnce(desk).mockResolvedValueOnce({
    basis: desk.basis,
    revision: 2,
    renderer: false,
    documents: [
      {
        id: "doc",
        volume: "v",
        name: "scan.pdf",
        digest: "digest",
        version: "local",
        warnings: [],
        pages: [{ physical: 2, status: "image", label: null, rotation: 90 }],
        rows: [
          {
            ref: "source",
            text: "Original",
            effective: "Original",
            location: "p.1",
            mode: "text",
            usable: true,
            chain: ["source"],
            candidates: [],
          },
        ],
      },
    ],
  });
  render(<VolumeReader {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Inspect attachments" }),
  );
  expect(send).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Load lot attachments" }));
  expect(await screen.findByText(/Printed label Unknown/)).toBeTruthy();
  expect(screen.getByText("Page images and OCR disabled")).toBeTruthy();
  expect(send.mock.calls[1][0]).toContain("/bidroom/inspection");
  expect(screen.queryByRole("img")).toBeNull();
});

it("labels unavailable vector retrieval, shows the original and never sends a saved evaluation by default", async () => {
  const indexed = {
    basis: desk.basis,
    revision: 3,
    renderer: false,
    documents: [
      {
        id: "doc",
        volume: "v",
        name: "scope.docx",
        digest: "original",
        version: "inspection",
        warnings: [],
        pages: [],
        rows: [
          {
            ref: "ref",
            text: "Training",
            effective: "Training",
            location: "p.1",
            mode: "text",
            usable: true,
            chain: ["ref"],
            candidates: [],
          },
        ],
      },
    ],
    retrieval: {
      partition: "holdout",
      available: 1,
      aliases: [],
      cases: 0,
      indices: {},
    },
  };
  send
    .mockResolvedValueOnce(desk)
    .mockResolvedValueOnce(indexed)
    .mockResolvedValueOnce({
      ...indexed,
      search: {
        path: "fallback",
        zone: "Asia/Shanghai",
        status: "review",
        limits: {},
        groups: [
          {
            query: "Training",
            top: ["ref"],
            original: ["ref"],
            aliases: [],
            approximate: [],
            count: 1,
            reranked: 0,
            semantic: 0,
            clarify: [],
            conflict: false,
          },
        ],
      },
    });
  render(<VolumeReader {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Inspect attachments" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Load lot attachments" }));
  fireEvent.click(await screen.findByText(/Search project evidence/));
  fireEvent.change(
    screen.getByLabelText("Question, clause or exact identifier"),
    { target: { value: "Training" } },
  );
  fireEvent.click(screen.getByLabelText("Local vectors"));
  fireEvent.click(screen.getByRole("button", { name: "Search attachments" }));
  expect(await screen.findByText(/Using lexical fallback/)).toBeTruthy();
  expect(
    screen.getByText("Candidate evidence only. Review required."),
  ).toBeTruthy();
  expect(JSON.parse(String(send.mock.calls[2][2]?.body))).toMatchObject({
    action: "search",
    hybrid: true,
    query: "Training",
  });
});

function longBook() {
  const rows: Array<Line> = Array.from({ length: 600 }, (_, i) => ({
    ...row,
    ref: "line-" + (i + 1),
    text: "Term " + (i + 1),
    part: 1 + Math.floor(i / 150),
    line: 1 + (i % 150),
    page: 1 + i,
    owner: i < 150 ? "s" : "m",
    status: i < 150 ? "approved" : "respond",
  }));
  const parts = Array.from({ length: 4 }, (_, i) => ({
    ...volume.parts[0],
    name: "Part-" + (i + 1) + ".pdf",
    part: i + 1,
    start: i * 150 + 1,
    end: i * 150 + 150,
    count: 150,
  }));
  return {
    ...volume,
    rows,
    parts,
    total: 600,
    counts: {
      ...volume.counts,
      pages: 600,
      total: 600,
      reviewed: 150,
      applicable: 600,
    },
  };
}
async function openVolume(v: Volume) {
  send.mockResolvedValue({ ...desk, volumes: [v], position: undefined });
  render(<VolumeReader {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  await screen.findByLabelText("Exact page");
}
it("locates an exact original page across 600 lines, drills into part counts, then restores the filtered position", async () => {
  await openVolume(longBook());
  const search = screen.getByLabelText("Page or keyword") as HTMLInputElement;
  fireEvent.change(search, { target: { value: "Term 90" } });
  fireEvent.click(screen.getByLabelText("Mine"));
  const field = screen.getByLabelText("Exact page");
  fireEvent.change(field, { target: { value: "600" } });
  fireEvent.keyDown(field, { key: "Enter" });
  const last = screen.getByRole("heading", {
    name: /Original page 600 .* Part-4/,
  });
  await waitFor(() => expect(document.activeElement).toBe(last));
  fireEvent.click(screen.getByText(/Review progress by part/));
  expect(screen.getByText(/Applicable reviewed 150\/150/)).toBeTruthy();
  fireEvent.click(screen.getByText("First pending · Part-3.pdf"));
  expect(
    screen.getByRole("heading", { name: /Original page 301 / }),
  ).toBeTruthy();
  fireEvent.click(screen.getByText("Return to filtered view"));
  expect(
    screen.getByRole("heading", { name: /Original page 90 / }),
  ).toBeTruthy();
  expect(search.value).toEqual("Term 90");
  expect((screen.getByLabelText("Mine") as HTMLInputElement).checked).toBe(
    true,
  );
  expect(send).toHaveBeenCalledTimes(1);
});
it("reviews owner and part boundaries as well as adjacent interior pages without skipping gaps", async () => {
  const book = longBook();
  book.parts[2].readable = false;
  book.parts[2].status = "pending";
  book.spans = [
    {
      id: "range",
      owner: { actor: "m" },
      start: 151,
      end: 250,
      reason: "handoff",
    },
  ];
  await openVolume(book);
  fireEvent.click(screen.getByText(/Compare adjacent pages/));
  expect(
    screen.getByRole("region", { name: "Check page 150" }).textContent,
  ).toContain("Term 150");
  expect(
    screen.getByRole("region", { name: "Check page 151" }).textContent,
  ).toContain("Term 151");
  fireEvent.click(screen.getByText("Next pending boundary"));
  expect(
    screen.getByRole("region", { name: "Check page 250" }).textContent,
  ).toContain("Term 250");
  fireEvent.click(screen.getByText("Shift forward one page"));
  expect(
    screen.getByRole("region", { name: "Check page 252" }).textContent,
  ).toContain("Term 252");
  fireEvent.click(screen.getByText("Next pending boundary"));
  expect(screen.getByText(/301 · Page not fully read/)).toBeTruthy();
  expect(screen.queryByText("Term 301")).toBeNull();
  const target = screen.getByLabelText("Exact page");
  fireEvent.change(target, { target: { value: "301" } });
  fireEvent.click(screen.getByText("Go to page"));
  expect(target.getAttribute("aria-invalid")).toBe("true");
  expect(
    screen.getByRole("heading", { name: /Original page 1 / }),
  ).toBeTruthy();
  fireEvent.change(target, { target: { value: "601" } });
  fireEvent.click(screen.getByText("Go to page"));
  expect(screen.getByText(/Enter a whole page number/)).toBeTruthy();
  expect(send).toHaveBeenCalledTimes(1);
});
it("a saved bookmark never suppresses the unsaved-response warning", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  try {
    await openVolume(volume);
    fireEvent.change(screen.getByLabelText("New internal response"), {
      target: { value: "Unsent response" },
    });
    fireEvent.click(screen.getByText("Save reading position"));
    await screen.findByText(/Your draft is still unsaved/);
    fireEvent.click(screen.getByText("Next page"));
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(screen.getByDisplayValue("Unsent response")).toBeTruthy();
    expect(
      screen.getByRole("heading", { name: /Original page 1 / }),
    ).toBeTruthy();
  } finally {
    confirm.mockRestore();
  }
});
it("shows remaining prior lines even when all current lines were mapped, preserving choices across batches", async () => {
  const v = {
    ...volume,
    replaces: "prior",
    before: Array.from({ length: 600 }, (_, i) => ({
      ref: "old-" + i,
      page: i + 1,
      text: "Prior line " + i,
      mandatory: false,
      pending: true,
    })),
    counts: { ...volume.counts, arbitrations: 600 },
  };
  await openVolume(v);
  fireEvent.click(screen.getByRole("button", { name: /Pending incl. prior/ }));
  expect(screen.getByText(/Review pending prior lines/)).toBeTruthy();
  expect(screen.queryByText(/Prior line 599/)).toBeNull();
  fireEvent.click(screen.getByLabelText(/1 · Prior line 0$/));
  fireEvent.click(screen.getByText("Prior · Next 20"));
  fireEvent.click(screen.getByLabelText(/21 · Prior line 20$/));
  fireEvent.change(screen.getByLabelText("Old page or keyword"), {
    target: { value: "Prior line 599" },
  });
  fireEvent.click(screen.getByLabelText(/600 · Prior line 599$/));
  fireEvent.click(screen.getByText(/Show selected · Prior 3\/12/));
  expect(screen.getByLabelText(/1 · Prior line 0$/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText(/Mapping reason/), {
    target: { value: "Documented exclusions" },
  });
  fireEvent.click(screen.getByText("Save mapping"));
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  expect(JSON.parse(String(send.mock.calls[1][2]?.body))).toMatchObject({
    action: "map",
    decision: "removed",
    before: ["old-0", "old-20", "old-599"],
    after: [],
    carry: false,
  });
});
it("withholds unverified text and offers an explicit source recheck for an affected part", async () => {
  const source = { ...volume.parts[0], readable: false, recheckable: true };
  const v = {
    ...volume,
    parts: [source],
    rows: [],
    invalid_prior: [{ ...source, name: "prior.pdf" }],
  };
  send.mockResolvedValue({ ...desk, volumes: [v], position: undefined });
  render(<VolumeReader {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  expect((await screen.findAllByText("Recheck original")).length).toBe(2);
  expect(screen.getByText(/Earlier parts unavailable/)).toBeTruthy();
  expect(screen.queryByText("Training")).toBeNull();
  expect(screen.queryByText("Save reading position")).toBeNull();
});
it("moves from an impacted proof to the exact other lot and restores the original proof and focus", async () => {
  const v = {
    ...volume,
    id: "second",
    lot: "B",
    rows: volume.rows.map((r) => ({
      ...r,
      ref: "second-" + r.ref,
      ...(r.page === 2
        ? {
            response: {
              actor: "s",
              note: "Confirmed training",
              proofs: ["P1"],
            },
          }
        : {}),
    })),
  };
  const proof = {
    id: "P1",
    serial: "AUTH-X",
    issuer: "OEM",
    bidder: "Direct",
    product: "Server",
    lots: ["B"],
    delegate: true,
    digest: "digest",
    start: "2026-01-01",
    end: "2027-01-01",
    kind: "Licence",
    location: "Appendix A",
  };
  send.mockResolvedValue({ ...desk, volumes: [volume, v], proofs: [proof] });
  render(<VolumeReader {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  fireEvent.click(await screen.findByText("Evidence versions"));
  fireEvent.click(screen.getByText(/Licence · AUTH-X/));
  fireEvent.click(screen.getByText(/Open clause · B · 2/));
  expect(screen.getByRole("heading", { name: /Original page 2 / })).toBe(
    document.activeElement,
  );
  expect(screen.getByText(/Sky · Confirmed training/)).toBeTruthy();
  fireEvent.click(screen.getByText(/Back to evidence · AUTH-X/));
  expect(screen.getByText(/Licence · AUTH-X/)).toBe(document.activeElement);
  expect(
    (screen.getByLabelText("Active volume") as HTMLSelectElement).value,
  ).toBe("v");
  expect(send).toHaveBeenCalledTimes(1);
});
it("replaces the complete lot allowlist with expiry, reason and revision", async () => {
  const restricted = {
    ...desk,
    roles: ["manager"],
    lot_access: { restricted: false, eligible: ["s"], grants: [] },
  };
  send.mockResolvedValue(restricted);
  render(<VolumeReader {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Lot permissions" }),
  );
  fireEvent.click(screen.getByRole("checkbox", { name: "A · Framework" }));
  fireEvent.change(screen.getByLabelText("Access until (local time)"), {
    target: { value: "2030-06-14T17:00" },
  });
  fireEvent.change(screen.getByLabelText("Reason for the access change"), {
    target: { value: "Review this lot only" },
  });
  fireEvent.click(
    screen.getByRole("checkbox", { name: /I reviewed the full list/ }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save lot permissions" }));
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  expect(JSON.parse(String(send.mock.calls[1][2]?.body))).toEqual({
    action: "lot_access",
    basis: "basis",
    expected_revision: 6,
    idempotency_key: expect.any(String),
    grants: [
      {
        user_id: "s",
        lots: ["A"],
        expires: new Date("2030-06-14T17:00").toISOString(),
      },
    ],
    reason: "Review this lot only",
  });
});
it("hides manager actions and registration when no lots are accessible", async () => {
  send.mockResolvedValue({
    ...desk,
    volumes: [],
    lot_access: { restricted: true },
  });
  render(<VolumeReader {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  await screen.findByText(/No authorised lots/);
  expect(screen.queryByRole("button", { name: "Lot permissions" })).toBeNull();
  expect(
    screen.queryByRole("button", { name: "Register or replace" }),
  ).toBeNull();
});
it("clears visible lots at the server grant deadline even with a skewed device clock", async () => {
  send.mockResolvedValue({
    ...desk,
    as_of: "2031-06-01T12:00:00Z",
    lot_access: { restricted: true, expires: "2031-06-01T12:00:00Z" },
  });
  render(<VolumeReader {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Lot access expired.",
  );
  expect(screen.queryByText("Training")).toBeNull();
});

it("keeps the active line visible in a long dossier and respects ownership, drafts and keyboard focus", async () => {
  const book = longBook();
  book.parts[1].readable = false;
  book.rows[598].owner = props.userId;
  await openVolume(book);
  const pending = screen.getByRole("button", {
    name: "Next pending line · 300",
  });
  fireEvent.click(pending);
  const heading = screen.getByRole("heading", { name: /Original page 301 / });
  await waitFor(() => expect(heading).toHaveFocus());
  const list = screen.getByRole("group", { name: /Filtered lines/ });
  const selected = () => list.querySelector("button[aria-pressed=true]")!;
  expect(selected()).toHaveTextContent("Term 301");
  fireEvent.keyDown(selected(), { key: "End" });
  await waitFor(() => expect(selected()).toHaveFocus());
  expect(selected()).toHaveTextContent("Term 600");
  fireEvent.keyDown(selected(), { key: "ArrowUp" });
  await waitFor(() => expect(selected()).toHaveFocus());
  expect(selected()).toHaveTextContent("Term 599");
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  try {
    fireEvent.change(screen.getByLabelText("New internal response"), {
      target: { value: "Unsent" },
    });
    fireEvent.keyDown(selected(), { key: "Home" });
    expect(selected()).toHaveTextContent("Term 599");
    expect(screen.getByDisplayValue("Unsent")).toBeVisible();
    expect(confirm).toHaveBeenCalledTimes(1);
  } finally {
    confirm.mockRestore();
  }
  expect(send).toHaveBeenCalledTimes(1);
});

it("keeps the physical page aligned to the selected line and clears a failed attachment search locally", async () => {
  const doc = {
    id: "attachment",
    volume: "v",
    name: "sample.pdf",
    version: "v1",
    digest: "abc",
    warnings: [],
    pages: [1, 2].map((physical) => ({
      physical,
      status: "image",
      rotation: 0,
    })),
    rows: [1, 2].map((page) => ({
      ref: "r" + page,
      page,
      text: "Clause " + page,
      effective: "Clause " + page,
      location: "Page " + page,
      mode: "text",
      usable: true,
      chain: [],
      candidates: [],
    })),
  };
  send.mockResolvedValueOnce(desk).mockResolvedValueOnce({
    basis: desk.basis,
    revision: 3,
    renderer: true,
    documents: [doc],
  });
  render(<VolumeReader {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "Volumes and evidence" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "Inspect attachments" }),
  );
  fireEvent.click(screen.getByText("Load lot attachments"));
  expect(await screen.findByLabelText("Physical page")).toHaveValue(1);
  fireEvent.click(screen.getByText("Next line"));
  expect(screen.getByLabelText("Physical page")).toHaveValue(2);
  const search = screen.getByLabelText("Location or keyword");
  fireEvent.change(search, { target: { value: "  CLAUSE 2 " } });
  expect(screen.getByLabelText("Physical page")).toHaveValue(2);
  fireEvent.change(search, { target: { value: "unmatched" } });
  fireEvent.click(screen.getByText("Clear inspection filters"));
  expect(search).toHaveFocus();
  expect(screen.getByLabelText("Physical page")).toHaveValue(2);
  expect(send).toHaveBeenCalledTimes(2);
});
