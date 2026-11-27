import { describe, expect, it } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import { QualityPanel } from "./quality-panel";

describe("quality dashboard", () => {
  it("shows unresolved costs and submission scope, registering and pausing at an explicit revision", async () => {
    const requests: { url: string; body?: Record<string, unknown> }[] = [];
    let paused = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path: string, options: RequestInit) => {
        const url = new URL(path);
        const body = options.body
          ? JSON.parse(String(options.body))
          : undefined;
        requests.push({ url: url.pathname, body });
        let value: unknown;
        if (url.pathname.endsWith("/policy")) {
          paused = true;
          value = { id: "policy" };
        } else if (url.pathname.endsWith("/quality")) {
          value = {
            samples: [{
              id: "trial", revision: 2,
              data: {
                role: "presales", question: "谁实际签署了验收单？", provenance: "synthetic",
                comparisons: [], observations: [], source_revision: "r1",
                split: "development", release: "2.23", baseline_tool: "人工",
              },
            }],
            policy: {
              revision: paused ? 3 : 2,
              data: {
                release: "2.20",
                max_p95_seconds: 90,
                min_citation_fraction: 0.95,
                max_cost_minor: 0,
                candidate_enabled: !paused,
              },
            },
            gates: {
              status: "insufficient",
              missing: ["participant_trial", "model_cost"],
              reasons: [],
              citation_fraction: null,
              citation_denominator: 0,
            },
            metrics: [
              {
                role: "service",
                provenance: "synthetic",
                workflow: "assisted",
                denominator: 1,
                excluded: 1,
                failed: 0,
                abandoned: 0,
                completed: 1,
                p95_seconds: 60,
                model_cost_minor: { known_total: 0, unknown: 1 },
                human_cost_minor: { known_total: 0, unknown: 1 },
              },
            ],
            operational: {
              runs: [],
              sources: [],
              recent_failures: [],
              queue_wait_denominator: 0,
              stage_denominator: 0,
            },
          };
        } else value = [];
        return new Response(JSON.stringify(value), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );
    try {
      render(
        <QualityPanel
          token="synthetic"
          space={{ space_id: "space", name: "销售团队", role: "owner" }}
          onExpired={vi.fn()}
          onForbidden={vi.fn()}
        />,
      );
      expect(
        await screen.findByText("待补记录：真实岗位记录、模型费用"),
      ).toBeTruthy();
      expect(screen.getByText("服务回访 / 隔离演练")).toBeTruthy();
      const unknown = screen.getByRole("columnheader", {
        name: "未知成本项（模型 / 人工）",
      }) as HTMLTableCellElement;
      const row = screen.getByText("服务回访 / 隔离演练").closest("tr")!;
      expect(row.cells[unknown.cellIndex]).toHaveTextContent("1 / 1");
      fireEvent.change(screen.getByLabelText("查看任务"), {
        target: { value: "trial" },
      });
      const method = screen.getByLabelText("对照模块");
      expect(method).toHaveValue("ranked");
      fireEvent.change(method, { target: { value: "field_checked" } });
      fireEvent.click(screen.getByRole("button", { name: "生成盲评对照" }));
      await waitFor(() =>
        expect(requests.find((r) => r.url.endsWith("/trial/replay"))?.body).toMatchObject({
          expected_revision: 2,
          candidate: "field_checked",
          baseline: "ranked",
        }),
      );
      await waitFor(() => expect(screen.getByRole("status")).toBeInTheDocument());
      fireEvent.click(screen.getByText("登记门槛与候选流程"));
      fireEvent.change(screen.getByLabelText("本地对照"), {
        target: { value: "no" },
      });
      fireEvent.change(screen.getByLabelText("依据或回退原因"), {
        target: { value: "来源已更正，先复核" },
      });
      fireEvent.click(screen.getByRole("button", { name: "保存发布条件" }));
      await waitFor(() =>
        expect(
          requests.find((r) => r.url.endsWith("/policy"))?.body,
        ).toMatchObject({
          expected_revision: 2,
          candidate_enabled: false,
          reason: "来源已更正，先复核",
        }),
      );
      expect(await screen.findByRole("status")).toBeTruthy();
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
