import {
  cleanup,
  render,
  fireEvent,
  screen,
  waitFor,
} from "@testing-library/react";
import { it, afterEach, expect, vi } from "vitest";
import { ManifestActions } from "./manifest-actions";
import { CoverageGaps, type GapSummary } from "./coverage-gaps";
import type { IntelligenceProps } from "./source-panels";
const auth: IntelligenceProps = {
  token: "synthetic",
  space: { space_id: "s", role: "editor", name: "测试" },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  api: {
    importSource: vi.fn(async () => ({ captured: 1, signals: [] })),
  } as unknown as IntelligenceProps["api"],
};
const item: GapSummary = {
  audit: {
    counts: { read: 0, missed: 1, duplicate: 1, expired: 0, pending: 0 },
    manual_allowed: true,
    frozen_reason: "http_403",
    last_read_at: null,
  },
  rows: [
    {
      url: "https://tender.example/1",
      status: "missing",
      audit_bucket: "missed",
      stage: "failed",
      track_id: "t",
    },
    {
      url: "https://tender.example/2",
      status: "covered",
      audit_bucket: "duplicate",
      duplicate_of: "https://tender.example/original",
    },
  ],
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("阻断后隐藏续扫，人工补录只可选择缺口，筛选保留原始计数", async () => {
  const refresh = vi.fn();
  render(
    <>
      <ManifestActions auth={auth} item={item} source="src" refresh={refresh} />
      <CoverageGaps item={item} complete />
    </>,
  );
  fireEvent.click(screen.getByText("漏读 1"));
  expect(screen.queryByText(/与下列目录项/)).toBeNull();
  expect(screen.queryByText(/核对续扫/)).toBeNull();
  expect(screen.getByText(/站点拒绝访问/)).toBeTruthy();
  fireEvent.click(screen.getByText("补录获准使用的原文"));
  for (const field of ["原始标题", "正文", "补录授权依据"])
    fireEvent.change(screen.getByLabelText(field), {
      target: { value: "合成" },
    });
  fireEvent.click(screen.getByText("保存补录，待复核"));
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(auth.api.importSource).toHaveBeenCalledWith(
    "synthetic",
    "src",
    expect.objectContaining({ url: item.rows[0].url }),
  );
});
it("仅续扫当前栏目", async () => {
  const fetch = vi.fn(async () =>
    Response.json({
      resume: {
        token: "cursor",
        items: ["src", "other"].map((source_id) => ({
          source_id,
          name: source_id,
          remaining: 2,
          retry_count: 0,
          reason: null,
        })),
      },
    }),
  );
  vi.stubGlobal("fetch", fetch);
  render(
    <ManifestActions
      auth={auth}
      item={{ ...item, audit: { ...item.audit!, frozen_reason: null } }}
      source="src"
      refresh={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText(/核对续扫/));
  fireEvent.click(await screen.findByRole("checkbox"));
  expect(screen.queryByText(/other/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "确认续扫 1 个来源" }));
  await waitFor(() =>
    expect(fetch).toHaveBeenCalledWith(
      expect.stringMatching(/tracks\/t\/runs/),
      expect.objectContaining({
        body: JSON.stringify({
          idempotency_key: "continue-cursor",
          resume: { token: "cursor", source_ids: ["src"] },
        }),
      }),
    ),
  );
});
