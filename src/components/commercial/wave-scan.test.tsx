import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { commercialRequest } from "@/lib/api/commercial";
import { WaveScan } from "./wave-scan";
import type { Props } from "./wave-bid-net";

vi.mock("@/lib/api/commercial", async (loader) => ({
  ...(await loader<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const props = {
  space: { space_id: "id", role: "admin" },
  opportunity: { id: "oid", revision: 1 },
  assignees: [],
  userId: "user",
  token: "token",
  language: "en",
} as unknown as Props;
const base = { stamp: "stamp", manual_review: true, write_allowed: false };
afterEach(() => {
  cleanup();
  req.mockReset();
});
it("requires a visible volume and sends no scans on initial load", async () => {
  render(<WaveScan {...props} />);
  expect(req).not.toHaveBeenCalled();
  req.mockResolvedValueOnce({
    ...base,
    action: "scan",
    lot: null,
    result: { volumes: [] },
  });
  fireEvent.click(screen.getByRole("button", { name: "Find source volumes" }));
  await screen.findByText(/Import a complete bid/);
  expect(req.mock.calls[0][0]).toContain("/opportunities/oid/review-lab/scan");
  expect(screen.queryByLabelText("Page image")).toBeNull();
});
it("anchors batch images to a visible lot, shows differences and clears stale results on changes", async () => {
  render(<WaveScan {...props} />);
  req.mockResolvedValueOnce({
    ...base,
    action: "scan",
    lot: null,
    result: { volumes: [{ id: "v", lot: "Lot A", pages: 4 }] },
  });
  fireEvent.click(screen.getByRole("button", { name: "Find source volumes" }));
  fireEvent.change(await screen.findByLabelText("Input mode"), {
    target: { value: "manifest" },
  });
  const manifest = new File(["{}"], "batch.json", { type: "application/json" });
  const image = new File(["ABC"], "image.png", { type: "image/png" });
  // JSDOM file controls omit user-supplied test files from FormData.
  const append = vi
    .spyOn(FormData.prototype, "getAll")
    .mockReturnValue([image]);
  const get = vi
    .spyOn(FormData.prototype, "get")
    .mockImplementation((k) => (k === "manifest" ? manifest : "2"));
  try {
    req.mockResolvedValueOnce({
      ...base,
      action: "inspect",
      lot: "Lot A",
      result: {
        binding: "verified",
        input_order: [1],
        pages: [
          {
            order: 1,
            physical: 2,
            part: 1,
            sha256: "sha",
            document: "doc",
            clockwise: 0,
            exif_orientation: 1,
            preview_jpeg: "AAAA",
            result_size: [120, 180],
            layout: { reading: [], margin_notes: [] },
            regions: [],
          },
        ],
        table: {
          rows: [{ cells: ["item"], fragments: [], issues: ["invalid_end"] }],
          sum_fen: "19007199254740993",
          agrees: false,
        },
        assessment: {
          pairs: 0,
          quality: [],
          disagreements: 0,
          needs_third: [],
        },
      },
    });
    fireEvent.submit(
      screen
        .getByRole("button", { name: "Review pages and differences" })
        .closest("form")!,
    );
    await screen.findByText(/Invalid end/);
    expect(screen.getByText(/190071992547409.93/)).toBeTruthy();
    expect(JSON.parse(String(req.mock.calls[1][2]?.body))).toMatchObject({
      lot: "Lot A",
      action: "inspect",
      stamp: "stamp",
      start: 2,
      manifest: "{}",
      files: { "image.png": "QUJD" },
    });
    fireEvent.change(screen.getByLabelText("First source page"), {
      target: { value: "3" },
    });
    expect(screen.queryByText(/Invalid end/)).toBeNull();
  } finally {
    append.mockRestore();
    get.mockRestore();
  }
});
