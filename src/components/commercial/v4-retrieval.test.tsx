import {
  fireEvent,
  render,
  screen,
  within,
  cleanup,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SearchPanel, type Retrieval } from "./v4-retrieval";
import type { Desk } from "./v3-volumes-data";

afterEach(cleanup);

it("labels per-part fallback, keeps the true rerank denominator and opens folded evidence by its own ref", () => {
  const jump = vi.fn(),
    request = vi.fn();
  const data: Retrieval = {
    retrieval: {
      available: 2,
      aliases: [],
      cases: 0,
      partition: "tuning",
      indices: {},
    },
    documents: [
      {
        name: "trial.docx",
        volume: "v",
        rows: ["first", "second"].map((ref) => ({
          ref,
          location: ref,
          effective: ref + " passage",
          usable: true,
        })),
      },
    ],
    search: {
      limits: {},
      zone: "Asia/Shanghai",
      historical: false,
      status: "review",
      path: "partial",
      groups: [
        {
          query: "Training",
          original: [],
          top: ["first"],
          aliases: [],
          approximate: [],
          count: 1,
          raw_count: 2,
          collapsed: 1,
          overlaps: [{ anchor: "first", refs: ["second"] }],
          vector_used: false,
          reranked: 2,
          semantic: 0,
          clarify: [],
          conflict: false,
        },
      ],
    },
  };
  render(
    <SearchPanel
      t={(_, en) => en}
      data={data}
      desk={{ volumes: [{ id: "v", lot: "Lot 1" }] } as Desk}
      volumeId="v"
      userId="me"
      manager={false}
      send={() => () => {}}
      request={request}
      jump={jump}
    />,
  );
  fireEvent.click(screen.getByText(/Search project evidence/));
  expect(screen.getByText(/Lexical fallback on some/)).toBeVisible();
  expect(screen.getByText(/Using lexical fallback/)).toBeVisible();
  expect(screen.getByText(/Reranked 2\/2/)).toBeVisible();
  const summary = screen.getByText(/Review overlapping passages/);
  fireEvent.click(summary);
  const panel = within(summary.closest("details")!);
  expect(panel.getByText("second passage")).toBeVisible();
  fireEvent.click(panel.getByRole("button", { name: "Locate in attachment" }));
  expect(jump).toHaveBeenCalledWith("second");
  expect(request).not.toHaveBeenCalled();
});
