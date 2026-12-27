import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, it, expect } from "vitest";
import { PilotCapacity } from "./pilot-capacity";
afterEach(cleanup);
it("presents the failed endpoint separately from deployment and recovery", () => {
  render(
    <PilotCapacity
      data={{
        ready: false,
        checks: { target: { status: "missing" } },
        rehearsal: {
          status: "passed",
          passed: false,
          budget_p95_ms: 500,
          target: 4,
          requests_per_endpoint: 20,
          rounds: [
            {
              passed: false,
              cpu_seconds: 5,
              rss_peak_mb: 230,
              endpoints: {
                batch: {
                  passed: false,
                  p95_ms: 620,
                  concurrency: 4,
                  requests: 20,
                  unexpected_failures: 0,
                },
              },
            },
          ],
          restore: {
            passed: true,
            checks: { rto: true, rpo: true, authorization: true },
            rto_s: 3,
            rpo_s: 0,
            pending: 1,
            readable: 2,
            revoked_visible: 0,
            resends: 0,
          },
        },
      }}
    />,
  );
  expect(screen.getByText(/批量下载/).textContent).toContain("超时延预算");
  screen.getByText(/恢复演练 · 通过/);
  expect(screen.getByText("正式目标环境").parentElement?.textContent).toContain("缺回执");
});
it("shows the exact interrupted cycle without a resume action", () => {
  render(
    <PilotCapacity
      data={{
        ready: false,
        checks: {
          "2.20": { status: "deferred" },
          "2.21": {
            status: "invalid",
            continuous_seconds: 60,
            observed_max_gap_seconds: 126,
            breakpoint: { cycle: 2, reason: "heartbeat_gap" },
          },
        },
      }}
    />,
  );
  screen.getByText(/2.20 连续 24 小时 · 已延期/);
  screen.getByText(/2.21 连续 24 小时 · 回执不符.*126 秒.*第 2 周期心跳中断/);
  expect(screen.queryByRole("button")).toBeNull();
});
