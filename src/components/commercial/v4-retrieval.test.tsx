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

function setupRecovery(
  query: string,
  reply: Partial<NonNullable<Retrieval["search"]>>,
) {
  const submit = vi.fn();
  const show = (search?: Retrieval["search"]) => {
    const data: Retrieval = {
      retrieval: {
        available: 3,
        aliases: [],
        cases: 0,
        partition: "tuning",
        indices: {},
      },
      documents: [],
      search,
    };
    return (
      <SearchPanel
        t={(_, en) => en}
        data={data}
        desk={{ volumes: [{ id: "v", lot: "Lot 1" }] } as Desk}
        volumeId="v"
        userId="me"
        manager={false}
        send={(build) => (event) => {
          event.preventDefault();
          submit(build(new FormData(event.currentTarget)));
        }}
        request={vi.fn()}
        jump={vi.fn()}
      />
    );
  };
  const { rerender } = render(show());
  fireEvent.click(screen.getByText(/Search project evidence/));
  const field = screen.getByLabelText(/Question, clause/);
  fireEvent.change(field, { target: { value: query } });
  fireEvent.change(screen.getByLabelText(/Limit to lot/), {
    target: { value: "v" },
  });
  fireEvent.change(screen.getByLabelText(/Alias domain/), {
    target: { value: "Tech" },
  });
  fireEvent.change(screen.getByLabelText(/Historical view/), {
    target: { value: "2026-01-01T09:00" },
  });
  fireEvent.click(screen.getByLabelText(/Local vectors/));
  rerender(
    show({
      groups: [],
      zone: "Asia/Singapore",
      limits: {},
      historical: true,
      path: "lexical",
      status: "insufficient",
      ...reply,
    }),
  );
  return { submit, field };
}

it("applies a chosen currency while preserving the historical, lot and model controls", () => {
  const { submit, field } = setupRecovery("Delivery under 200", {
    issue: "currency_needed",
    fixes: [{ code: "SGD", query: "Delivery under SGD 200" }],
  });
  expect(screen.getByText(/Which currency/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "SGD" }));
  expect(field).toHaveValue("Delivery under SGD 200");
  expect(submit).toHaveBeenCalledWith({
    action: "search",
    volume: "v",
    domain: "Tech",
    filters: true,
    expand: false,
    hybrid: true,
    rerank: false,
    historical: new Date("2026-01-01T09:00").toISOString(),
    query: "Delivery under SGD 200",
  });
  expect(screen.queryByText(/Which currency/)).toBeNull();
  fireEvent.click(
    screen.getByRole("button", { name: "Restore previous query" }),
  );
  expect(field).toHaveValue("Delivery under 200");
  expect(submit).toHaveBeenCalledTimes(2);
});

it("removes only the selected condition on empty results and hides stale limits", () => {
  const { submit, field } = setupRecovery(
    "Delivery under SGD 200 before 2027-01-01",
    {
      eligible: 0,
      accessible: 3,
      facets: [
        {
          kind: "below",
          value: "200",
          currency: "SGD",
          assumed: false,
          without: "Delivery before 2027-01-01",
        },
        {
          kind: "before",
          value: "2027-01-01",
          currency: "",
          assumed: false,
          without: "Delivery under SGD 200",
        },
      ],
    },
  );
  expect(screen.getByText(/No line unambiguously/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Remove < SGD 200" }));
  expect(field).toHaveValue("Delivery before 2027-01-01");
  expect(submit).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("button", { name: /Remove Before/ })).toBeNull();
  fireEvent.change(field, { target: { value: "New question" } });
  expect(screen.queryByText("Restore previous query")).toBeNull();
});

it("does not silently submit an unrestricted query after dropping the final limit", () => {
  const { submit, field } = setupRecovery("低于200", {
    eligible: 0,
    accessible: 3,
    facets: [
      {
        kind: "below",
        value: "200",
        currency: "CNY",
        assumed: true,
        without: "",
      },
    ],
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Remove < CNY 200 (default)" }),
  );
  expect(field).toHaveFocus();
  expect(field).toHaveValue("");
  expect(submit).not.toHaveBeenCalled();
});

it("distinguishes empty scope from missing terms and focuses controls without widening access", () => {
  const { submit, field } = setupRecovery("Delivery", {
    eligible: 0,
    accessible: 0,
  });
  expect(screen.getByText(/No readable evidence/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Review date" }));
  expect(screen.getByLabelText(/Historical view/)).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "Review lot" }));
  expect(screen.getByLabelText(/Limit to lot/)).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "Edit query" }));
  expect(field).toHaveFocus();
  fireEvent.change(field, { target: { value: "Training" } });
  expect(screen.queryByText(/No readable evidence/)).toBeNull();
  expect(submit).not.toHaveBeenCalled();
});
