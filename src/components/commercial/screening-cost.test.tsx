import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ScreeningCost } from "./screening-cost";
import { SectorRules } from "./sector-rules";

afterEach(cleanup);
it("keeps the denominators and prices per true lead separate", () => {
  render(
    <ScreeningCost
      legacy={false}
      sampled
      totals={{
        eligible: 14,
        old_valid: 0,
        new_valid: 3,
        new_precision: 0.6,
        new_false_discovery_rate: 0.4,
        new_false_positive_rate: 0.2,
        new_miss_rate: 0.25,
        new_minutes: 7,
        new_minutes_per_valid: 7 / 3,
      }}
    />,
  );
  for (const t of ["60.0%", "40.0%", "20.0%", "25.0%", "2.3"])
    expect(screen.getByText(t)).toBeTruthy();
  expect(screen.getByText(/只代表已复核样本/)).toBeTruthy();
  const price = screen.getByLabelText(/综合人力单价/);
  fireEvent.change(price, { target: { value: "120" } });
  expect(screen.getByText("¥14.00")).toBeTruthy();
  expect(screen.getByText("¥4.67")).toBeTruthy();
  fireEvent.change(price, { target: { value: "-2" } });
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(screen.queryByText("¥14.00")).toBeNull();
});
it("does not show estimates before disputes are resolved", () => {
  render(<ScreeningCost legacy sampled={false} totals={{ dispute: 1 }} />);
  expect(screen.getByText(/历史批次/)).toBeTruthy();
  expect(screen.queryByText("有效线索率")).toBeNull();
});
it("adds the software track to a draft and protects manual words", () => {
  const change = vi.fn();
  const view = render(<SectorRules words={{}} change={change} />);
  fireEvent.click(screen.getByText("按行业补充词表"));
  fireEvent.change(screen.getByLabelText("行业主题"), {
    target: { value: "3" },
  });
  fireEvent.click(screen.getByText("追加到草稿"));
  const draft = change.mock.calls[0][0];
  expect(draft.terms).toContain("人工智能");
  expect(draft.synonym_groups.split("，")).toHaveLength(4);
  view.rerender(<SectorRules words={{ terms: "其他主题" }} change={change} />);
  expect(screen.getByRole("alert").textContent).toContain("最多 24 个");
  expect((screen.getByText("追加到草稿") as HTMLButtonElement).disabled).toBe(
    true,
  );
  view.rerender(
    <SectorRules words={{ synonym_groups: "其他=人工智能" }} change={change} />,
  );
  expect(screen.getByRole("alert").textContent).toContain("其他同义词组");
});
it("keeps infrastructure software opt-in and requires checking the entire lot", () => {
  const change = vi.fn();
  render(<SectorRules words={{ terms: "自定义" }} change={change} />);
  fireEvent.click(screen.getByText("按行业补充词表"));
  fireEvent.change(screen.getByLabelText("行业主题"), { target: { value: "4" } });
  expect(screen.getByText(/整包资质/)).toBeTruthy();
  expect(change).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("追加到草稿"));
  const draft = change.mock.calls[0][0];
  expect(draft.terms).toContain("自定义");
  expect(draft.synonym_groups).toContain("虚拟化软件");
  expect(draft.synonym_groups).toContain("数字档案");
});
