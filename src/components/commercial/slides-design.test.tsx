import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CompositionPicker } from "./slides-composition";
import { rankDesigns } from "./slides-design";
import { craftFits, prepareCraft } from "./slides-design-fit";
import type { Slide } from "./slides-types";

const slide: Slide = {
  title: "Operating review",
  layout: "brief",
  body: ["Collect evidence", "Confirm the owner"],
  locked: false,
  source: "",
  notes: "",
  image: "",
};
afterEach(cleanup);

it("ranks five distinct directions against the brief without consulting speaker notes", () => {
  const original = { ...slide, notes: "workflow", source: "evidence" };
  for (const [purpose, expected] of [
    ["比较两个方案的差异", "compare"],
    ["Overview", "brief"],
    ["讲清系统依赖", "layers"],
    ["Walk through the process", "journey"],
    ["核对投标截止日", "evidence"],
  ]) {
    const choices = rankDesigns(original, "en", purpose);
    expect(choices[0].id).toBe(expected);
    expect(new Set(choices.map((x) => x.id)).size).toBe(5);
    expect(choices.every((x) => x.reason && x.tradeoff)).toBe(true);
    expect(choices).toEqual(rankDesigns(slide, "en", purpose));
  }
});

it("fits real slide geometry and does not promise a timeline for uncertain dates", () => {
  const page: Slide = {
    ...slide,
    layout: "evidence",
    body: [
      "原件｜截止 6 月 5 日，有效至 6 月 8 日。",
      "更正｜同年 6 月 11 日。",
    ],
  };
  const frame = prepareCraft({ slide: page, index: 0, total: 1 });
  expect(frame?.key).toBe("dates-2-0");
  expect(rankDesigns(page, "zh")[0].reason).toContain("时间线");
  const other = {
    ...page,
    body: page.body.map((line) => line.replace("同年", "次年")),
  };
  expect(rankDesigns(other, "zh")[0].reason).not.toContain("时间线");
  expect(
    rankDesigns(
      { ...slide, body: ["接口｜接入服务", "检索｜验证权限", "数据库｜原文"] },
      "zh",
    )[0].id,
  ).toBe("layers");
  expect(
    rankDesigns({ ...slide, body: ["申请", "确认", "提交"] }, "zh")[0].id,
  ).toBe("journey");
});

it("does not recommend an overflowing diagram, and excludes pages with other renderers from that warning", () => {
  const dense: Slide = {
    ...slide,
    title: "架".repeat(96),
    body: ["规则\n要求\n条件\n范围", "交接", "复判", "请确认"],
    layout: "layers",
  };
  expect(craftFits(dense)).toBe(false);
  const options = rankDesigns(dense, "en", "layers");
  expect(options[0].available).toBe(true);
  expect(options.find((x) => x.id === "layers")?.available).toBe(false);
  expect(craftFits({ ...dense, layout: "brief" })).toBe(true);
  expect(craftFits({ ...dense, image: "data:image/png;base64,aaaa" })).toBe(
    true,
  );
  const chart: Slide = {
    ...dense,
    chart: {
      series: "Time",
      kind: "column",
      unit: "min",
      points: [
        { label: "A", value: 2 },
        { label: "B", value: 5 },
      ],
    },
  };
  expect(craftFits(chart)).toBe(true);
  render(
    <CompositionPicker
      slide={chart}
      index={0}
      lang="en"
      disabled={false}
      onApply={vi.fn()}
      preview={() => null}
    />,
  );
  expect(
    screen.getByRole("button", { name: "Compare layouts" }),
  ).toBeDisabled();
});

it("switches from a recommended design to the generic comparison only on explicit application", () => {
  const onApply = vi.fn();
  render(
    <CompositionPicker
      slide={slide}
      index={1}
      lang="zh"
      designGoal="核对授权"
      disabled={false}
      onApply={onApply}
      preview={(s) => <span>{s.title}</span>}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "比较版式" }));
  const modal = within(screen.getByRole("dialog"));
  const options = modal.getAllByRole("radio");
  expect(options[0]).toHaveAccessibleName("证据对照");
  expect(options[0]).toHaveFocus();
  fireEvent.click(modal.getByRole("radio", { name: "双栏对照" }));
  expect(modal.getByText(/前 1 项在左/)).toBeVisible();
  expect(onApply).not.toHaveBeenCalled();
  fireEvent.click(modal.getByRole("button", { name: "应用到本页" }));
  expect(onApply).toHaveBeenCalledWith("compare");
  expect(onApply).toHaveBeenCalledTimes(1);
});

it("can inspect an unavailable split without changing the page", () => {
  const onApply = vi.fn();
  render(
    <CompositionPicker
      slide={{ ...slide, body: ["Single point"] }}
      index={0}
      lang="en"
      disabled={false}
      onApply={onApply}
      preview={(s) => <span>{s.title}</span>}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Compare layouts" }));
  fireEvent.click(screen.getByRole("radio", { name: "Two columns" }));
  expect(screen.getByRole("button", { name: "Apply to slide" })).toBeDisabled();
  expect(screen.getByText(/at least two points/)).toBeVisible();
  expect(onApply).not.toHaveBeenCalled();
});

it("prioritizes component headings over repeated policy words but respects a specific brief", () => {
  const architecture = {
    ...slide,
    title: "退款检索只提供依据，不自动批准退款",
    body: [
      "门店要核实适用条款。",
      "服务台｜展示适用条款。",
      "检索服务｜按订单筛选适用条款。",
      "制度库｜登记条款生效日。",
      "条款有冲突时转交店长。",
    ],
  };
  expect(rankDesigns(architecture, "zh")[0].id).toBe("layers");
  expect(rankDesigns(architecture, "zh", "重点核对授权条款")[0].id).toBe(
    "evidence",
  );
  expect(
    rankDesigns(
      {
        ...slide,
        body: [
          "查找制度｜找到条款",
          "核对版本｜确认条款生效日",
          "提交店长｜确认条款",
        ],
      },
      "zh",
    )[0].id,
  ).not.toBe("layers");
});
