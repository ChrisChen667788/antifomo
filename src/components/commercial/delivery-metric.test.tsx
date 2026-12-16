import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { AttachmentRevision } from "@/lib/api/commercial-radar";
import type { IntelligenceSignal } from "@/lib/api/intelligence";
import type { Handoff } from "./project-delivery-data";
import {
  ChangeConfirmation,
  MetricPreview,
  SiteObservation,
  scopeChange,
  withMetric,
} from "./delivery-metric";

afterEach(cleanup);
const metric = {
  metric: "响应时间",
  comparison: "at_most",
  threshold: "100",
  unit: "ms",
  statistic: "peak",
  baseline: "甲机 110 ms",
  sample: "甲组",
  environment: "甲机",
};
const item = {
  id: "line",
  title: "查询",
  revision: 4,
  measurement: { ...metric, threshold: 100, digest: "f" },
} as Handoff;

it("keeps qualitative handoff compatible and refuses incomplete plans", () => {
  expect(withMetric({ owner_id: "u", sample: "" })).toEqual({ owner_id: "u" });
  expect(() => withMetric({ metric: "耗时" })).toThrow("量化验收还需填写目标值");
  expect(withMetric({ ...metric, owner_id: "u" })).toEqual({
    owner_id: "u",
    measurement: { ...metric, threshold: 100 },
  });
});
it("avoids computing a difference for a different statistic or environment", () => {
  render(
    <MetricPreview
      item={{
        ...item,
        site_checks: [
          {
            id: "x",
            item_revision: 3,
            plan_digest: "f",
            outcome: "incomparable",
            delta: null,
            observed_value: 98,
            statistic: "mean",
            unit: "ms",
          },
          {
            id: "y",
            item_revision: 4,
            plan_digest: "f",
            outcome: "rebaseline",
            delta: null,
            environment: "乙机",
            observed_value: 95,
          },
        ],
      }}
    />,
  );
  expect(screen.getByText(/峰值 不高于 100 ms/)).toBeVisible();
  expect(screen.getByText(/统计口径不可比.*均值 98 ms.*历史记录/)).toBeVisible();
  expect(screen.getByText(/条件变化，须重定基线.*乙机/)).toBeVisible();
  expect(screen.queryByText(/实测减目标/)).toBeNull();
});
it("sends only a field observation and its source, never a self-awarded pass", async () => {
  const write = vi.fn(async () => true);
  const signal = {
    id: "source",
    revision_id: "v",
    spans: [{ id: "proof", text: "峰值 95 ms" }],
  } as IntelligenceSignal;
  render(<SiteObservation item={item} busy={false} write={write} signal={signal} />);
  fireEvent.click(screen.getByText("记录验收实测"));
  fireEvent.change(screen.getByLabelText("实测值（ms）"), { target: { value: "95" } });
  fireEvent.change(screen.getByLabelText("实测原文"), { target: { value: "proof" } });
  fireEvent.click(screen.getByText("核对现场实测"));
  await waitFor(() =>
    expect(write).toHaveBeenCalledWith("/acceptance/line/measurements", {
      observed_value: 95,
      statistic: "peak",
      environment: "甲机",
      sample: "甲组",
      evidence: { signal_id: "source", revision_id: "v", span_id: "proof", quote: "峰值 95 ms" },
    }),
  );
});
it("keeps internal approval distinct from a confirmed revision", async () => {
  const write = vi.fn(async () => true);
  const change = {
    id: "c",
    item_id: "line",
    field: "deliverable",
    old_value: "甲",
    new_value: "乙",
    impact: "接口",
    status: "approved",
    item_revision: 4,
    effort_days: 2,
    additional_cost: 3000,
    delay_days: 1,
  };
  const props = {
    change,
    item,
    attachments: [{ id: "a", version: 2, filename: "客户变更函" } as AttachmentRevision],
    busy: false,
    write,
    lead: true,
  };
  const root = render(<ChangeConfirmation {...props} item={{ ...item, revision: 5 }} />);
  expect(screen.queryByText("登记客户确认并重开本项")).toBeNull();
  root.rerender(<ChangeConfirmation {...props} />);
  expect(screen.getByText(/增加 2 人日 · 3000 元 · 延长 1 天/)).toBeVisible();
  for (const [label, value] of [
    ["变更签认人", "张工"],
    ["变更确认件", "a"],
    ["客户确认时间", "2026-12-12T10:00"],
    ["确认变更原文", "张工确认变更"],
  ]) {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  }
  fireEvent.click(screen.getByText("登记客户确认并重开本项"));
  await waitFor(() =>
    expect(write).toHaveBeenCalledWith("/changes/c/confirm", {
      item_revision: 4,
      signer_name: "张工",
      attachment_id: "a",
      quote: "张工确认变更",
      confirmed_at: new Date("2026-12-12T10:00").toISOString(),
    }),
  );
  expect(
    scopeChange({
      scope_record_id: "ticket",
      additional_cost: "3000",
      delay_days: "1",
      effort_days: "2.5",
    }),
  ).toEqual({ scope_record_id: "ticket", additional_cost: 3000, delay_days: 1, effort_days: 2.5 });
});
