import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MemoryPanel } from "./memory-panel";
import { MemorySources } from "./memory-sources";
import { SourceCheck, RoleTransfer, passages } from "./r19-memory";
import type { MemoryApi, RecallResult } from "@/lib/api/commercial-memory";
import type { IntelligenceApi } from "@/lib/api/intelligence";
import type { CommercialApi } from "@/lib/api/commercial";

const chosen = {
  choice: { focus: "retest", context: "a".repeat(64) },
  title: "只核对版本",
  limit: "不能用作验收结论",
};
const first = {
  method_mode: "task",
  items: [],
  provider_status: {},
  method_options: [chosen],
};
const body = {
  revision_id: "v1",
  space_id: "space",
  content_digest: "a".repeat(64),
  raw_text: "🔷验收样本。验收口径。",
  spans: [
    {
      revision_id: "v1",
      text: "验收样本。",
      char_start: 1,
      char_end: 6,
      page_no: 4,
    },
    {
      revision_id: "v1",
      text: "验收口径。",
      char_start: 6,
      char_end: 11,
      page_no: 5,
    },
  ],
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("2.223.1 the second turn preserves the full question and resets on edit", async () => {
  const api = {
    projectId: "project",
    list: vi.fn().mockResolvedValue({ items: [], limit: 100 }),
    configuration: vi
      .fn()
      .mockResolvedValue({
        configured_providers: ["memos"],
        local_source_guard_configured: true,
      }),
    recall: vi
      .fn()
      .mockResolvedValueOnce(first)
      .mockResolvedValueOnce({
        ...first,
        method_selected: chosen,
        method_options: [],
      }),
  } as unknown as MemoryApi;
  render(
    <MemoryPanel
      api={api}
      intelligenceApi={
        { signals: async () => [] } as unknown as IntelligenceApi
      }
      workspaceApi={
        {
          drafts: async () => [],
          reviews: async () => [],
        } as unknown as CommercialApi
      }
      token="synthetic"
      space={{ space_id: "space", name: "项目组", role: "owner" }}
      onGoReviews={vi.fn()}
      onForbidden={vi.fn()}
      onExpired={vi.fn()}
    />,
  );
  await screen.findByText("本地基线 · 可选外部增强");
  const query = "原环境已换，复测条件怎么比较？";
  const input = screen.getByLabelText("需要什么上下文或经验");
  fireEvent.change(input, { target: { value: query } });
  fireEvent.click(screen.getByText("按任务找方法"));
  fireEvent.click(await screen.findByText(chosen.title));
  await screen.findByText("本次只查核验方法");
  const calls = vi.mocked(api.recall).mock.calls;
  expect(calls).toHaveLength(2);
  expect(calls[1][2]).toMatchObject({
    method_mode: "task",
    method_choice: chosen.choice,
    query,
    use_providers: false,
  });
  fireEvent.click(screen.getByText("返回修改原问题"));
  expect(screen.queryByText(chosen.title)).toBeNull();
  expect(input).toHaveValue(query);
  expect(input).toHaveFocus();
});

it("2.223.1 a cross-role handover presents its own stop and receiver", () => {
  const item = {
    method_evidence: { role_match: "cross" },
    skill_fields: { role: "服务", handoff: "工单时间线", stop: "缺授权暂停" },
  } as RecallResult["items"][number];
  render(<RoleTransfer item={item} />);
  fireEvent.click(screen.getByText(/跨岗参考/));
  expect(screen.getByText(/工单时间线/)).toHaveTextContent(/缺授权暂停/);
});

it("2.223.2 anchored passages check original code points, revision, and bounds", () => {
  const span = body.spans[0];
  expect(
    passages(
      {
        ...body,
        spans: [
          { ...span, revision_id: "v2" },
          { ...span, text: "伪造的验收原文" },
          { ...span, char_end: 99 },
          { ...span, char_start: -1 },
        ],
      },
      ["验收"],
    ),
  ).toEqual([]);
  expect(passages(body, ["验收", "口径"])[0]).toMatchObject({
    page: 5,
    start: 6,
  });
  render(<SourceCheck body={body} markers={["验收", "口径"]} />);
  fireEvent.click(screen.getByRole("checkbox"));
  expect(screen.getByRole("checkbox")).toBeChecked();
  fireEvent.click(screen.getByText(/第 4 页/));
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  expect(screen.getByText(/第 2–6 字/)).toBeTruthy();
});

it("2.223.2 no fabricated location when the source does not discuss this task", () => {
  render(<SourceCheck body={body} markers={["审批"]} />);
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.getByText(/找不到能在当前原文/)).toBeTruthy();
});

it("2.223.2 mismatched evidence digest prevents the source and excerpts from rendering", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify(body), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
  );
  render(
    <MemorySources
      markers={["验收"]}
      token="fixture"
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
      refs={[
        {
          resource_id: "v1",
          resource_type: "evidence",
          revision: 1,
          content_digest: "f".repeat(64),
        },
      ]}
      spaceId="space"
      memoryId="m"
    />,
  );
  fireEvent.click(screen.getByText(/查看第 1 版原文/));
  expect(await screen.findByRole("alert")).toHaveTextContent(/不一致/);
  expect(screen.queryByText(/验收样本/)).toBeNull();
});
