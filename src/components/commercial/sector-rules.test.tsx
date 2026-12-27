import { render, fireEvent, screen, cleanup } from "@testing-library/react";
import { it, expect, vi, afterEach } from "vitest";
import { SectorRules } from "./sector-rules";
afterEach(cleanup);
it("补行业、同义词和区域不抹去人工修订，试算仅新增别名", () => {
  const change = vi.fn();
  render(
    <SectorRules
      tuning
      words={{ terms: "原始关键词", title_exclusions: "勘察", regions: "广州" }}
      change={change}
    />,
  );
  fireEvent.click(screen.getByText("按行业补充词表"));
  fireEvent.change(screen.getByLabelText("行业主题"), {
    target: { value: "1" },
  });
  fireEvent.change(screen.getByLabelText("追加地区"), {
    target: { value: "深圳，广州" },
  });
  fireEvent.click(screen.getByText("追加到草稿"));
  expect(change).toHaveBeenCalledWith(
    expect.objectContaining({
      terms: "原始关键词",
      aliases: "知识库，知识检索",
      regions: "广州，深圳",
      title_exclusions: "勘察，监理服务，造价咨询",
      synonym_groups: expect.stringContaining("语义检索"),
    }),
  );
});
