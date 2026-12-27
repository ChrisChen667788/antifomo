import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { expect, vi, afterEach, it } from "vitest";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { WaveBid } from "./wave-bid";
import type { Props } from "./wave-bid-net";
vi.mock("@/lib/api/commercial", async (loader) => ({
  ...(await loader<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
afterEach(() => {
  cleanup();
  req.mockReset();
});
const props = {
  opportunity: { id: "project", revision: 2 },
  space: { space_id: "space", role: "manager" },
  assignees: [{ user_id: "owner", name: "Emma" }],
  userId: "me",
  token: "token",
  language: "en",
  onExpired: vi.fn(),
} as unknown as Props;
const point = {
  page: 7,
  line: 2,
  ref: "ref7",
  part: 1,
  text_sha256: "sha",
  document: "doc",
};
const scan = {
  volumes: [
    {
      lot: "A",
      state: "inspect",
      dates: {
        deadline: "2027-03-15",
        opening: "2027-03-18",
        performance: "2027-06-01",
      },
      pages: 15,
      verified: 1,
      gaps: [{ position: point, reason: "assign" }],
      continuations: [
        {
          column: 3,
          joined: "a revised clause",
          trace: [point, { ...point, page: 8, ref: "ref8" }],
        },
      ],
    },
  ],
  books: [{ id: "doc1", lot: "A" }],
};
function next(action: string, result: unknown, lot: string | null = "A") {
  req.mockResolvedValueOnce({
    stamp: "stamp",
    action,
    result,
    lot,
    manual_review: true,
    write_allowed: false,
  });
}
const click = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
const set = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
const payload = () => JSON.parse(String(req.mock.calls.at(-1)?.[2]?.body));
async function opened() {
  next("scan", scan, null);
  const app = render(<WaveBid {...props} />);
  click("Load lots");
  await screen.findByText(/a revised clause/);
  return app;
}
it("requires a deliberate read, links adjacent pages and surfaces the owner on a delayed award", async () => {
  await opened();
  expect(req.mock.calls[0][0]).toBe(
    "/api/commercial/opportunities/project/review-lab/bid",
  );
  expect(payload()).toEqual({});
  expect(screen.getByText(/p. 7 · row 2 → p. 8/)).toBeTruthy();
  next("delay", {
    tasks: [
      {
        owner: "owner",
        reason: "renew",
        position: point,
        missing: ["opening"],
      },
    ],
  });
  set("Deadline", "2027-03-17");
  click("Preview affected rows");
  await screen.findByText(/Emma · Renew evidence/);
  expect(payload()).toMatchObject({
    action: "delay",
    stamp: "stamp",
    lot: "A",
    dates: { deadline: "2027-03-17" },
  });
});
it("keeps quote strings in the original currency and clears stale results after edits", async () => {
  const app = await opened();
  set("Review area", "quote");
  set("Line ID", "Q-1");
  set("Price basis", "exclusive");
  set("Unit price", "1.005");
  next("quote", {
    issues: ["unresolved_rows"],
    rows: [{ id: "Q-1", issues: ["tax_base_required"] }],
  });
  click("Check lines");
  await screen.findByText(/Check tax base/);
  expect(payload().quote_sheet.rows[0]).toEqual({
    id: "Q-1",
    currency: "CNY",
    tax_included: false,
    unit_price: "1.005",
  });
  set("Unit price", "2");
  expect(screen.queryByText(/Check tax base/)).toBeNull();
  app.rerender(<WaveBid {...props} userId="other" />);
  expect(screen.queryByDisplayValue("Q-1")).toBeNull();
});
it("checks every released chapter and reuses only its matching snapshot", async () => {
  await opened();
  set("Review area", "docs");
  next("book", {
    book_stamp: "current",
    replies: [],
    formats: ["bid_summary", "bid_sources", "bid_technical"],
    questions: 2,
    sections: [
      { id: "A", heading: "Build" },
      { id: "B", heading: "Verify" },
    ],
  });
  click("Load response");
  await screen.findByText(/Document review/);
  set("Document review", "freeze");
  set("Build", "scope");
  set("Verify", "acceptance");
  next("freeze", { snapshot: "verified" });
  click("Check snapshot");
  await screen.findByText(/Snapshot · verified/);
  expect(payload()).toMatchObject({
    book_stamp: "current",
    bid_id: "doc1",
    terms: { acceptance: ["B"], scope: ["A"], exclusions: [] },
  });
  next("restore", {
    archive: "zip",
    inventory: [{ name: "response.md", bytes: 1, sha256: "sum" }],
  });
  click("Rebuild and compare");
  await screen.findByText(/Byte-for-byte match/);
  expect(payload().snapshot).toBe("verified");
  set("Verify", "scope");
  expect(screen.queryByText(/Byte-for-byte match/)).toBeNull();
});
it("discards old references after permission loss and keeps private server detail out of the UI", async () => {
  await opened();
  req.mockRejectedValueOnce(new CommercialApiError(403, "sensitive-data"));
  click("Preview affected rows");
  await waitFor(() =>
    expect(screen.getByRole("alert").textContent).toContain("lot access"),
  );
  expect(screen.queryByText(/a revised clause|sensitive-data/)).toBeNull();
});
