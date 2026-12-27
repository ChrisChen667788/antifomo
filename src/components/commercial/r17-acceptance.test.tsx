import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import {
  checks,
  consistentRuns,
  RunComparison,
  AcceptanceSteps,
} from "./r17-acceptance";
import type { Lot } from "./r11-delivery-fields";
afterEach(cleanup);
const protocol = {
  basis_digest: "scope",
  conditions_digest: "conditions",
  sample_size: 7,
  minimum_percent: 90,
};
const run = {
  ...protocol,
  kind: "sample",
  run_id: "1",
  parent_run: null,
  trace_id: "1",
  tested: 7,
  passed: 5,
  meets: false,
  workflow_minutes: 20,
  author: "operator",
};
const retry = {
  ...run,
  kind: "retest",
  run_id: "2",
  parent_run: "1",
  passed: 7,
  meets: true,
  workflow_minutes: 14,
};
const verification = {
  ...retry,
  kind: "verify_sample",
  run_id: "3",
  parent_run: "2",
  workflow_minutes: 15,
  author: "reviewer",
};
const data = {
  state: "passed",
  protocol,
  samples: [run, retry, verification],
  dependencies: [],
  packets: [],
} as unknown as Lot["data"];
it("2.185 rejects disconnected, changed, rounded or historical records", () => {
  expect(consistentRuns(data)).toBe(true);
  for (const change of [
    { parent_run: "1" },
    { trace_id: "2" },
    { conditions_digest: "x" },
    { passed: 6 },
    { basis_digest: "new" },
    { run_id: "2" },
  ]) {
    expect(
      consistentRuns({
        ...data,
        samples: [
          ...data.samples.slice(0, -1),
          { ...data.samples[2], ...change },
        ],
      }),
    ).toBe(false);
  }
  expect(consistentRuns({ ...data, history_only: true })).toBe(false);
});
it("2.185 compares last run with selectable reference using unrounded counts", () => {
  render(<RunComparison data={data} />);
  fireEvent.click(screen.getByText(/本轮与历史/));
  expect(screen.getByText("至少合格 7 项")).toBeTruthy();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "1" } });
  expect(screen.getByText("+28.57 个百分点")).toBeTruthy();
  expect(screen.getByText("-5")).toBeTruthy();
});
it("2.186 requires independence, current packet and matched receipt", () => {
  expect(checks(data).filter((r) => r.ok).length).toBe(3);
  expect(checks({ ...data, corrections: [{ author: "reviewer" }] })[2].ok).toBe(
    false,
  );
  const packet = {
    digest: "xyz",
    receipt: {
      packet_digest: "xyz",
      checked: { finding: "ok" },
      decision: "accepted",
    },
  } as Lot["data"]["packets"][number];
  const live = { ...data, state: "receipt_checked", packets: [packet] };
  expect(checks(live)[4].ok).toBe(true);
  expect(
    checks({ ...live, packets: [{ ...packet, digest: "other" }] })[4].ok,
  ).toBe(false);
  expect(
    checks({
      ...live,
      packets: [{ ...packet, withdrawn: { reason: "old" } }],
    })[4].ok,
  ).toBe(false);
});
it("2.186 offers only the current user's relevant operation without submitting", () => {
  const jump = vi.fn();
  const { rerender } = render(
    <AcceptanceSteps data={data} actions={[]} jump={jump} />,
  );
  expect(screen.queryByText(/定位办理事项/)).toBeNull();
  rerender(
    <AcceptanceSteps
      data={data}
      actions={[{ key: "seal", fields: [] }]}
      jump={jump}
    />,
  );
  fireEvent.click(screen.getByText(/定位办理事项/));
  expect(jump).toHaveBeenCalledTimes(1);
});
