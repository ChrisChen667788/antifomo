import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RuntimeComparison, type Comparison } from "./v4-comparison";

afterEach(cleanup);

function sample(blocked: string[]): Comparison {
  const score = {
    samples: 1,
    missed: 0,
    hard_missed: 0,
    false_positive: 0,
    unavailable: 0,
    elapsed_ms: 22,
    rows: [
      {
        case: "D01",
        stage: "delivery",
        actual: ["payment"],
        expected: ["payment"],
        missed: [],
        extra: [],
        critical: [],
      },
    ],
  };
  return {
    version: "test/1",
    manifest: "fixed",
    at: "2029-01-01",
    current: score,
    rules: score,
    candidate: { ...score, unavailable: blocked.length ? 1 : 0 },
    blocked,
    configs: {
      current: { name: "prior", digest: "digest-a" },
      candidate: { name: "llama", digest: "digest-b" },
    },
  };
}
it("keeps the manual promotion control hidden when a mandatory answer is missing", () => {
  const activate = vi.fn();
  render(
    <RuntimeComparison
      report={sample(["hard_missed"])}
      en={false}
      canActivate
      locked={false}
      activate={activate}
    />,
  );
  expect(screen.getByRole("status")).toHaveTextContent("hard_missed");
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.getByText(/不可用 1\/1/)).toBeVisible();
  expect(activate).not.toHaveBeenCalled();
});
it("requires a deliberate action after passing all comparisons", () => {
  const activate = vi.fn();
  render(
    <RuntimeComparison
      report={sample([])}
      en
      canActivate
      locked={false}
      activate={activate}
    />,
  );
  expect(activate).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: /Accept results/ }));
  expect(activate).toHaveBeenCalledOnce();
});
