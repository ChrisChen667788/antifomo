import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { R11Coverage } from "./r11-coverage";
import { intelligenceApi } from "@/lib/api/intelligence";
import type { SpaceRole } from "@/lib/api/commercial";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function setup(role: SpaceRole) {
  let revision = 1;
  const requests: { path: string; body: Record<string, unknown> }[] = [];
  const interval = {
    start: "2026-11-16T00:00:00Z",
    end: "2026-11-23T00:00:00Z",
    visible_runs: 1,
    restricted: 0,
    truncated: false,
    reached_sources: 1,
    configured_readable_sources: 2,
    documents: 3,
    diagnoses: { incomplete_zero: 1 },
  };
  const rules = { aliases: [], exclude_terms: [], regions: [] };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const u = new URL(url),
        path = u.pathname + u.search;
      const body = JSON.parse(String(init.body || "{}"));
      requests.push({ path, body });
      if (path.endsWith("/coverage/tracks"))
        return Response.json({ items: [{ id: "T", name: "工业软件" }] });
      if (path.includes("/report?"))
        return Response.json({
          name: "工业软件",
          rules: revision > 1 ? { ...rules, aliases: ["机器视觉"] } : rules,
          terms: ["知识库"],
          revision,
          current: interval,
          previous: interval,
          sources: [],
          domains: [],
          can_trial: true,
          resume_key: "due-now",
          revision_runs: [],
        });
      if (path.endsWith("/preview"))
        return Response.json({
          sample_size: 1,
          revision,
          token: "abc",
          as_of: "2026-12-01T02:00:00Z",
          changed_rules: true,
          counts: { added: 1 },
          cases: [
            {
              id: "S",
              url: "https://public.example/one",
              source: "采购栏目",
              title: "光学检测项目",
              change: "added",
              before: { reason: "no_terms" },
              after: {
                reason: "matched",
                terms: ["机器视觉"],
                quote: "原文需要机器视觉能力",
              },
            },
          ],
        });
      if (path.endsWith("/runs")) return Response.json({ id: "run" });
      if (path.endsWith("/adopt")) {
        revision++;
        return Response.json({ revision });
      }
      return Response.json({}, { status: 404 });
    }),
  );
  render(
    <R11Coverage
      {...({
        token: "t",
        api: intelligenceApi,
        space: { space_id: "S", name: "覆盖验证", role },
        onExpired: vi.fn(),
        onForbidden: vi.fn(),
      })}
    />,
  );
  return requests;
}
it("compares periods and publishes exactly the previewed rule set to the selected track", async () => {
  const requests = setup("editor");
  fireEvent.change(await screen.findByLabelText("对比周期"), {
    target: { value: "14" },
  });
  await screen.findByText("来源续扫顺序");
  expect(
    requests.some((r) => r.path.endsWith("/coverage/tracks/T/report?days=14")),
  ).toBe(true);
  fireEvent.change(screen.getByLabelText("行业别名"), {
    target: { value: "机器视觉" },
  });
  fireEvent.click(screen.getByText("试算命中变化"));
  await screen.findByText("原文需要机器视觉能力");
  fireEvent.change(screen.getByLabelText("试算明细"), {
    target: { value: "lost" },
  });
  expect(screen.queryByText("光学检测项目")).toBeNull();
  fireEvent.click(screen.getByText("发布试算词表"));
  await screen.findByText("本版词表运行结果（修订 2）");
  expect(requests.find((r) => r.path.endsWith("/adopt"))?.body).toMatchObject({
    token: "abc",
    expected_revision: 1,
    rules: { aliases: ["机器视觉"] },
  });
});
it("keeps trial publication unavailable to a read-only viewer and clears stale comparison after edits", async () => {
  setup("viewer");
  fireEvent.click(await screen.findByText("试算命中变化"));
  await screen.findByText("光学检测项目");
  expect(screen.queryByText("发布试算词表")).toBeNull();
  fireEvent.change(screen.getByLabelText("地域条件"), {
    target: { value: "深圳" },
  });
  await waitFor(() => expect(screen.queryByText("光学检测项目")).toBeNull());
});

it("queues eligible work through the actual subscription endpoint with a repeatable key", async () => {
  const requests = setup("editor");
  fireEvent.click(await screen.findByText("续扫此赛道"));
  await screen.findByText("本赛道已提交续扫。稍后刷新窗口查看运行回执。");
  expect(
    requests.find((r) => r.path === "/api/commercial/spaces/S/tracks/T/runs")
      ?.body.idempotency_key,
  ).toEqual("continue-due-now");
});
