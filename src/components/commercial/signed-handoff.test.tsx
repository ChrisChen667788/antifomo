import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SignedHandoff } from "./signed-handoff";
import type { Delivery } from "./project-delivery-data";
import type { Opportunity } from "@/lib/api/commercial-business";

afterEach(() => vi.unstubAllGlobals());

it("carries a signed clause without retyping its wording and shows a scoped withdrawal", async () => {
  const source = {
    bid_id: "bid",
    book_revision: 6,
    bid_revision: 9,
    receipt_id: "signed",
    section_id: "s",
    criterion_id: "c",
  };
  const item = {
    source,
    heading: "实施",
    criterion: "回放要求",
    package_key: "A",
    wording: "交付可核验样本。",
    requirement_quote: "应提供样本。",
    imported_item_id: null,
  };
  const replies = [
    { items: [item], affected: [] },
    {
      items: [],
      affected: [{ item_id: "line", reason: "依据不可读取，请复核授权。" }],
    },
  ];
  const fetcher = vi.fn(
    async () => new Response(JSON.stringify(replies.shift())),
  );
  vi.stubGlobal("fetch", fetcher);
  const write = vi.fn(async () => true);
  render(
    <SignedHandoff
      base="/test"
      delivery={
        { id: "del", revision: 2, data: { delivery_owner_id: "u" } } as Delivery
      }
      write={write}
      busy={false}
      lead={true}
      token="t"
      userId="u"
      assignees={[{ user_id: "u", name: "交付经办", role: "editor" }]}
      space={{ space_id: "sp", role: "editor", name: "演练" }}
      opportunity={{ id: "a" } as Opportunity}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  fireEvent.click(await screen.findByText(/标包 A · 回放要求/));
  expect(screen.getByText(/对客承诺 · 交付可核验样本/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("怎样验收这项承诺"), {
    target: { value: "抽查10条" },
  });
  fireEvent.click(screen.getByText("带入交付清单"));
  await waitFor(() =>
    expect(write).toHaveBeenCalledWith("/signed-commitments", {
      source,
      owner_id: "u",
      acceptance_criteria: "抽查10条",
    }),
  );
  fireEvent.click(screen.getByText("重新核对签发依据"));
  await screen.findByText("依据不可读取，请复核授权。");
  expect(screen.queryByText(/对客承诺 ·/)).toBeNull();
  fireEvent.change(screen.getByLabelText("此次移出交付范围的理由"), {
    target: { value: "与项目负责人核对后撤下" },
  });
  fireEvent.click(screen.getByText("记录处置并移出当前范围"));
  await waitFor(() =>
    expect(write).toHaveBeenCalledWith("/signed-commitments/line/exclude", {
      reason: "与项目负责人核对后撤下",
    }),
  );
});
