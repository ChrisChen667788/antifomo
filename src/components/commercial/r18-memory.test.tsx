import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MemoryPanel } from "./memory-panel";
import { MatchReview, MethodTools } from "./r18-memory";
import type { MemoryApi, RecallResult } from "@/lib/api/commercial-memory";
import type { IntelligenceApi } from "@/lib/api/intelligence";
import type { CommercialApi } from "@/lib/api/commercial";
afterEach(cleanup);
const hit: RecallResult["items"][number] = {
  id: "approved",
  kind: "procedure",
  audience: "project",
  revision: 2,
  content: "签发范围",
  source_refs: [
    {
      resource_type: "evidence",
      resource_id: "ref",
      revision: 1,
      content_digest: "a".repeat(64),
    },
  ],
  retrieval_mode: "local_lexical",
  lexical_overlap: 0.5,
  method_evidence: {
    topic: "交付范围与变更",
    question: "签发范围覆盖吗？",
    section: "方法正文",
    tokens: ["范围", "移交"],
  },
};
it("2.197.1 explains the visible card without presenting overlap as confidence", () => {
  render(<MatchReview item={hit} />);
  expect(screen.getByText(/第 2 版 · 1 条来源/)).toBeTruthy();
  expect(screen.getByText(/范围、移交/)).toBeTruthy();
  expect(screen.queryByText(/50%/)).toBeNull();
  fireEvent.click(screen.getByText(/采用前自查/));
  fireEvent.click(screen.getByText("签发范围覆盖吗？"));
  expect(screen.getByText(/已核 1\/3 项/)).toBeTruthy();
});
it("2.197.1 never synthesizes match reasons for old servers", () => {
  const { container } = render(
    <MatchReview item={{ ...hit, method_evidence: null }} />,
  );
  expect(container.textContent).toBe("");
});
it("2.197.2 role prompts are editable before a lookup and never search on selection", () => {
  const fill = vi.fn(),
    run = vi.fn();
  render(
    <MethodTools
      busy={false}
      project={false}
      query=""
      recall={null}
      fill={fill}
      run={run}
    />,
  );
  expect(screen.queryByText(/用本机向量复核/)).toBeNull();
  fireEvent.click(screen.getByText(/按岗位选择示例/));
  for (const role of ["销售", "售前", "交付", "服务"]) {
    fireEvent.click(screen.getByText(role));
    fireEvent.click(screen.getAllByText("填入问题")[0]);
  }
  expect(fill).toHaveBeenCalledTimes(4);
  expect(run).not.toHaveBeenCalled();
});
it("2.197.2 task mode is local, unchecks provider consent and does not persist", async () => {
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
      .mockResolvedValue({
        items: [],
        provider_status: {},
        method_mode: "task",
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
  fireEvent.change(screen.getByLabelText("需要什么上下文或经验"), {
    target: { value: "怎样核对服务计时？" },
  });
  fireEvent.click(screen.getByLabelText(/本次允许调用/));
  fireEvent.click(screen.getByText("按任务找方法"));
  await screen.findByText("本次按任务匹配");
  expect(screen.getByLabelText(/本次允许调用/)).not.toBeChecked();
  fireEvent.click(screen.getByText("检索当前有权使用的经验"));
  await waitFor(() => expect(api.recall).toHaveBeenCalledTimes(2));
  const calls = vi.mocked(api.recall).mock.calls;
  expect(calls.map((c) => c[2].method_mode)).toEqual(["task", undefined]);
  expect(calls.map((c) => c[2].use_providers)).toEqual([false, false]);
});

it("2.198.2 compares applicable conditions and handoff for the first two only", () => {
  const entry = (n: number) => ({
    ...hit,
    id: String(n),
    skill_fields: {
      role: "交付",
      applies: "适用" + n,
      steps: "核对",
      stop: "暂停" + n,
      handoff: "交接" + n,
    },
  });
  const recall = {
    items: [entry(1), entry(2), entry(3)],
    method_mode: "task",
    provider_status: {},
    evidence_class: "local",
  } as RecallResult;
  const renderTools = (r: RecallResult | null) => (
    <MethodTools
      query="复验后交接"
      recall={r}
      busy={false}
      project
      run={vi.fn()}
      fill={vi.fn()}
    />
  );
  const { rerender } = render(renderTools(recall));
  fireEvent.click(screen.getByText(/对照前两条/));
  expect(screen.getByText("暂停1")).toBeTruthy();
  expect(screen.getByText("交接2")).toBeTruthy();
  expect(screen.queryByText("暂停3")).toBeNull();
  rerender(renderTools(null));
  expect(screen.queryByText("交接2")).toBeNull();
  rerender(renderTools({ ...recall, items: [entry(1), hit] }));
  expect(screen.queryByText(/对照前两条/)).toBeNull();
  rerender(renderTools({ ...recall, method_mode: "baseline" }));
  expect(screen.queryByText(/对照前两条/)).toBeNull();
});
