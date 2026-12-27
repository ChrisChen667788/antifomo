import { afterEach, describe, it, expect } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import {
  MeasurementSummary,
  type MeasurementAudit,
} from "./portfolio-measurement";

afterEach(cleanup);

function audit(): Required<MeasurementAudit> {
  const sample = {
    observed: 3,
    independent: 2,
    unobserved: 2,
    lower_rate: 0.4,
    upper_rate: 0.8,
  };
  return {
    timing: {
      participants: 2,
      unlinked_runs: 1,
      conflicting_runs: 2,
      observed_us: 70850000,
      removed_us: 20000000,
      rounding_us: 850000,
      credited_seconds: 50,
    },
    coverage: {
      planned_tasks: 5,
      missing_tasks: 2,
      window_start: "2026-06-01T01:00:00Z",
      window_end: "2026-07-01T01:00:00Z",
      min_tasks: 3,
      min_people: 3,
      weak_groups: 1,
      issues: ["incomplete_assignment", "simultaneous_methods"],
      methods: {
        native: sample,
        local: { ...sample, independent: 3, lower_rate: 0.6, upper_rate: 1 },
        memory: {
          ...sample,
          observed: 0,
          independent: 0,
          unobserved: 5,
          lower_rate: 0,
          upper_rate: 1,
        },
      },
    },
  };
}

describe("Measurement audit", () => {
  it("explains task denominators and credits disjoint time", () => {
    render(<MeasurementSummary audit={audit()} en={false} />);
    expect(screen.getByText(/样本与计时核对.*重叠扣除 20 s/)).toBeTruthy();
    expect(screen.getByText(/同人跨方法计时重叠/)).toBeTruthy();
    expect(
      screen.getByText(
        /各任务工时合计 70.85 s.*不足整秒 0.85 s.*计入工时 50 s/,
      ),
    ).toBeTruthy();
    expect(screen.getByText(/独立完成 2\/3.*缺测 2/)).toBeTruthy();
    expect(screen.getByText(/可能范围 40% – 80%/)).toBeTruthy();
    expect(screen.queryByText("可选记忆")).toBeNull();
  });
  it("distinguishes a missing target from zero observations", () => {
    const data = audit();
    data.coverage.planned_tasks = null;
    data.coverage.missing_tasks = null;
    data.coverage.min_people = null;
    for (const row of Object.values(data.coverage.methods)) {
      row.lower_rate = row.upper_rate = row.unobserved = null;
    }
    render(<MeasurementSummary en audit={data} />);
    expect(screen.getByText(/Target tasks —.*Unrecorded —/)).toBeTruthy();
    expect(screen.queryByText(/Possible range/)).toBeNull();
    expect(screen.getByText(/Concurrent methods for one person/)).toBeTruthy();
  });
  it("does not infer linked counts from legacy snapshots", () => {
    render(<MeasurementSummary en audit={{}} />);
    expect(screen.getByText(/Legacy timing/)).toBeTruthy();
    expect(screen.queryByText(/Participants/)).toBeNull();
  });
});
