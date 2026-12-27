import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectorDiagnostics } from "./connector-diagnostics";
import { SourceHealth } from "./source-health";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("reads diagnostics twice without an outbound probe", async () => {
  const net = vi.fn(async () =>
    Response.json({
      latest: {
        at: "2026-01-01T01:00:00Z",
        operation: "search",
        actual_mode: "hybrid_degraded",
        ms: 10,
        request_id: "SYNTHETIC",
      },
      pending: { delete_unknown: 2 },
      window: 500,
      registered: 2,
      explicit: 6,
      assessed: 0,
    }),
  );
  vi.stubGlobal("fetch", net);
  render(
    <ConnectorDiagnostics
      token="fake"
      spaceId="space"
      provider="memos"
      base="/api/commercial/spaces/space/connectors"
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  expect(net).not.toHaveBeenCalled();
  for (let i = 0; i < 2; i++) {
    fireEvent.click(screen.getByText("刷新诊断"));
    await screen.findByText(/混合已降级/);
  }
  expect(net).toHaveBeenCalledTimes(2);
  for (const call of net.mock.calls as unknown as [string, RequestInit][]) {
    expect(call[0]).toContain("/connectors/diagnostics?provider=memos");
    expect(call[1].method ?? "GET").toBe("GET");
  }
  screen.getByText(/首项正确 未评审/);
  screen.getByText(/待删除或核销 2/);
});
it("only labels a complete scan as no match", () => {
  render(
    <SourceHealth
      rows={["no_match", "backlog", "stalled", "source_failure"].map((state, i) => ({
        state,
        run_id: "job",
        source_name: state,
        source_id: String(i),
        heartbeat_at: null,
        last_progress_at: null,
        last_success_at: null,
        oldest_pending_at: null,
        pending: i === 1 ? 2 : 0,
        responsible: "operator",
      }))}
    />,
  );
  expect(screen.getAllByText(/本轮无匹配/)).toHaveLength(1);
  screen.getByText(/等待 2 项/);
  screen.getByText(/任务停滞/);
  screen.getByText(/来源连续失败/);
});

import { ProjectControl } from "./connector-project-control";

it("previews one affected project and refuses resume with the prior permit", async () => {
  const net = vi.fn(async () => Response.json({}));
  vi.stubGlobal("fetch", net);
  const refresh = vi.fn(async () => {});
  const props = {
    base: "/api/commercial/spaces/s/connectors",
    token: "synthetic",
    provider: "memos",
    project: "A",
    title: "合成项目 A",
    refresh,
    onExpired: vi.fn(),
    onForbidden: vi.fn(),
  };
  const state = {
    revision: 0,
    permit_revision: 1,
    stopped: false,
    binding_hash: "a".repeat(64),
    binding_changed: false,
    can_resume: false,
    receipts: [
      {
        memory_id: "A-1",
        operation: "A-1",
        status: "delete_unknown",
        current_binding: true,
        checks: { graph: true, vector: false, control: true },
      },
    ],
  };
  const view = render(<ProjectControl {...props} state={state} />);
  screen.getByText(/向量存储待核/);
  expect((screen.getByText("按原操作核销") as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByText("停用项目增强"));
  screen.getByText(/保留 1 项未决回执/);
  expect(net).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("确认停用项目增强"));
  await vi.waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  const [url, init] = net.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toContain("/memos/project-control");
  expect(JSON.parse(String(init.body))).toMatchObject({
    project_id: "A",
    permit_revision: 1,
    action: "stop",
  });
  view.rerender(<ProjectControl {...props} state={{ ...state, stopped: true, revision: 1 }} />);
  expect((screen.getByText("恢复项目增强") as HTMLButtonElement).disabled).toBe(true);
  expect(net).toHaveBeenCalledTimes(1);
});
