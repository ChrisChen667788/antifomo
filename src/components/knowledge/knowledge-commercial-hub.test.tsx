import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { KnowledgeCommercialHub } from "./knowledge-commercial-hub";

vi.mock("@/lib/api", () => ({ createTask: vi.fn() }));

const account = {
  slug: "example", name: "样例账户", priority: "high", report_count: 1,
  opportunity_count: 0, confidence_score: 80, budget_probability: 25,
  maturity_stage: "piloting", latest_signal: "", next_best_action: "确认试点时间",
  benchmark_cases: [], related_entry_ids: [],
};
const dashboard = {
  account_count: 1, opportunity_count: 0, high_confidence_report_count: 1,
  benchmark_case_count: 0, top_accounts: [account], top_opportunities: [],
  top_alerts: [], role_views: [], review_queue: [],
};

afterEach(cleanup);

it("filters the priority summary together with the account list and restores search focus", () => {
  render(<KnowledgeCommercialHub dashboard={dashboard} accounts={[account]} opportunities={[]} />);
  const search = screen.getByRole("searchbox");
  fireEvent.click(screen.getByRole("button", { name: "高预算" }));
  expect(screen.getByText(/没有匹配的记录/)).toBeVisible();
  expect(screen.queryByText("样例账户")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "清除筛选" }));
  expect(search).toHaveFocus();
  expect(screen.getAllByText("样例账户")).toHaveLength(2);
  fireEvent.change(search, { target: { value: "不匹配" } });
  expect(screen.queryByText("样例账户")).toBeNull();
  fireEvent.keyDown(search, { key: "Escape", isComposing: true });
  expect(search).toHaveValue("不匹配");
  fireEvent.keyDown(search, { key: "Escape" });
  expect(search).toHaveValue("");
  expect(screen.getAllByText("样例账户")).toHaveLength(2);
});
