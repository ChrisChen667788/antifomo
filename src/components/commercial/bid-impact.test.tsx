import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { it, expect, afterEach, vi } from "vitest";
import type { Book } from "./r12-bid-editor";
import { BidImpact } from "./bid-impact";

afterEach(cleanup);
function fixture(revision = 2) {
  return {
    revision,
    criteria: ["a", "b"].map((id, i) => ({
      id,
      check: "条件" + id,
      can_batch_review: i === 0,
      pin: { quote: "旧引文" + id },
      assessment: { proof: { evidence: { quote: "证明" + id } } },
    })),
    sections: [{ id: "section", wording: "原应答" }],
    impact: {
      package_key: "甲",
      bid_id: "lot",
      manual: false,
      terminated: false,
      rows: ["a", "b"].map((id, i) => ({
        criterion_id: id,
        row_id: "r" + id,
        edition: 1,
        category: "hard_gate",
        reason: i ? "proof_stale" : "submitted",
        changed: i > 0,
        current_quotes: ["新引文" + id],
        sections: ["section"],
        proof_digest: "digest",
        dependent_ids: ["a", "b"],
      })),
    },
  } as unknown as Book;
}
it("变更筛选与定位只作用在当前包，无法选择失效证明", () => {
  const locate = vi.fn();
  render(
    <BidImpact
      book={fixture()}
      editor
      busy={false}
      locate={locate}
      send={vi.fn()}
      member={() => "主管"}
    />,
  );
  expect(screen.queryByText("复核「条件b」")).toBeNull();
  fireEvent.click(screen.getByLabelText("只看变更"));
  expect(screen.queryByText("旧引文a")).toBeNull();
  expect(screen.getByText(/新引文b/)).toBeInTheDocument();
  expect(screen.getByText("原应答")).toBeInTheDocument();
  fireEvent.click(screen.getByText("定位条款"));
  expect(locate).toHaveBeenCalledWith("rb", "b");
});
it("旧版冲突后保留意见，新版需主动重新勾选", async () => {
  const send = vi.fn().mockResolvedValueOnce(false).mockResolvedValueOnce(true);
  const view = (revision: number) => (
    <BidImpact
      book={fixture(revision)}
      editor
      busy={false}
      locate={vi.fn()}
      send={send}
      member={() => "主管"}
    />
  );
  const root = render(view(2));
  fireEvent.click(screen.getByLabelText("复核「条件a」"));
  fireEvent.change(screen.getByLabelText("本次复核意见"), { target: { value: "对照原文" } });
  fireEvent.click(screen.getByText("通过所选 1 项"));
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith({
      action: "review_many",
      targets: ["a"],
      decision: "accept",
      reason: "对照原文",
    }),
  );
  root.rerender(view(3));
  expect(screen.getByLabelText("本次复核意见")).toHaveValue("对照原文");
  expect(screen.getByText("通过所选 0 项")).toBeDisabled();
  expect(screen.getByLabelText("复核「条件a」")).not.toBeChecked();
  fireEvent.click(screen.getByLabelText("复核「条件a」"));
  fireEvent.click(screen.getByText("退回所选项"));
  await waitFor(() => expect(screen.getByLabelText("本次复核意见")).toHaveValue(""));
});
