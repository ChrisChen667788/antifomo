import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { intelligenceApi } from "@/lib/api/intelligence";
import { IntentLinks } from "./intent-links";
import { R11Coverage } from "./r11-coverage";

const props = {
  api: intelligenceApi,
  token: "isolated",
  space: { space_id: "S", name: "合成团队", role: "editor" as const },
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const event = (id: string, kind: string) => ({
  signal_id: id,
  revision_id: "rev-" + id,
  title: id + "公告",
  version: 1,
  buyer: "合成单位",
  project_number: "SYN-1",
  lot_id: id,
  kind,
  fetched_at: "2026-12-01T08:00:00+08:00",
});
it("销售按包并排核对两份授权原文，冲突项不可确认，撤权后不残留原件", async () => {
  const a = event("A", "invitation"),
    c = event("C", "invitation");
  const base = {
    decision: "pending",
    revision: 0,
    can_confirm: true,
    differences: { buyer: "same", lot_id: "split", project_number: "same" },
  };
  const posts: Record<string, unknown>[] = [];
  let visible = true;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      const path = new URL(url).pathname;
      if (init.body) {
        posts.push(JSON.parse(String(init.body)));
        return Response.json({});
      }
      if (path.endsWith("/revisions")) {
        const id = path.split("/").at(-2);
        return Response.json([
          {
            id,
            space_id: "S",
            revision_id: "rev-" + id,
            spans: [
              { id: "span", revision_id: "rev-" + id, text: "原件" + id },
              { id: "other", revision_id: "other", text: "错版原文" },
            ],
          },
        ]);
      }
      return Response.json({
        items: visible
          ? [
              {
                intent: event("I", "intention"),
                tracked: true,
                revision: 1,
                links: [
                  {
                    ...base,
                    notice: a,
                    timeline: [a],
                    decision: posts.length ? "confirm" : "pending",
                    revision: posts.length,
                  },
                  {
                    ...base,
                    notice: c,
                    timeline: [c],
                    can_confirm: false,
                    differences: { project_number: "conflict" },
                  },
                ],
              },
            ]
          : [],
      });
    }),
  );
  render(<IntentLinks {...props} />);
  await screen.findByText(/项目编号冲突/);
  expect(screen.queryByText("确认关联 C 包")).toBeNull();
  fireEvent.click(screen.getAllByText("并排核对原件")[0]);
  await screen.findByText("原件I");
  await screen.findByText("原件A");
  expect(screen.queryByText("错版原文")).toBeNull();
  fireEvent.click(screen.getByText("确认关联 A 包"));
  await screen.findByText("撤回关联 A 包");
  expect(posts[0]).toMatchObject({
    decision: "confirm",
    intent_revision: "rev-I",
    notice_revision: "rev-A",
    lot_id: "A",
    expected_revision: 0,
  });
  fireEvent.click(screen.getByText("撤回关联 A 包"));
  await waitFor(() =>
    expect(posts[1]).toMatchObject({
      decision: "withdraw",
      expected_revision: 1,
    }),
  );
  await screen.findByText("撤回关联 A 包");
  fireEvent.click(screen.getAllByText("并排核对原件")[0]);
  await screen.findByText("原件I");
  visible = false;
  fireEvent.focus(window);
  await screen.findByText("当前没有可跟踪的采购意向。");
  expect(screen.queryByText("原件I")).toBeNull();
});
it("续扫预览按来源冻结范围，只提交核准来源和本次游标凭据", async () => {
  const posts: Record<string, unknown>[] = [];
  const interval = {
    visible_runs: 1,
    diagnoses: {},
    configured_readable_sources: 2,
    documents: 2,
  };
  const row = {
    remaining: 2,
    retry_count: 1,
    max_pages: 2,
    max_items: 3,
    max_bytes: 5290,
    interval_minutes: 60,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      if (init.body) {
        posts.push(JSON.parse(String(init.body)));
        return Response.json({ id: "job" });
      }
      if (url.endsWith("/coverage/tracks"))
        return Response.json({ items: [{ id: "T", name: "测试" }] });
      return Response.json({
        current: interval,
        previous: interval,
        sources: [],
        domains: [],
        can_trial: false,
        terms: [],
        rules: { aliases: [], regions: [], exclude_terms: [] },
        revision_runs: [],
        resume_key: "old",
        resume: {
          token: "new",
          items: [
            { ...row, source_id: "X", name: "暂停栏目", reason: "paused" },
            { ...row, source_id: "Y", name: "到期栏目", reason: null },
          ],
        },
      });
    }),
  );
  render(<R11Coverage {...props} />);
  const first = await screen.findByRole("checkbox", { name: /暂停栏目/ });
  expect((first as HTMLInputElement).disabled).toBe(true);
  expect(screen.queryByText("续扫此赛道")).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: /到期栏目/ }));
  fireEvent.click(screen.getByText("确认续扫 1 个来源"));
  await screen.findByText(/本赛道已提交续扫/);
  expect(posts).toEqual([
    {
      idempotency_key: "continue-new",
      resume: { source_ids: ["Y"], token: "new" },
    },
  ]);
});
