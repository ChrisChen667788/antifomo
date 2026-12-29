import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { CraftPreview } from "./slides-craft-preview";
import { prepareCraft } from "./slides-design-fit";
import type { Slide } from "./slides-types";

afterEach(cleanup);
const retrieval = [
  "服务台｜展示匹配条款。",
  "检索服务｜按日期筛选。",
  "制度库｜保留版本。",
];
const review = [
  "还原订单｜遮盖姓名。",
  "查找制度｜比对日期。",
  "复核例外｜交由店长处理。",
  "留存结果｜记录复核意见。",
];
const cycle = [
  "收集原题｜保留交易日。",
  "定位偏差｜核实原文。",
  "修改规则｜核准后发布。",
  "重放验证｜回到第一步，用同一订单复查。",
];
function frame(layout: Slide["layout"], body: string[]) {
  const slide: Slide = {
    layout,
    title: "门店演练",
    body,
    source: "演练题",
    locked: false,
    notes: "回到第一步",
    image: "",
  };
  return { slide, index: 0, total: 1 };
}
const full = (items: string[]) => ["本轮复测", ...items, "请核实。"];
it.each([
  ["retrieval-3-1", "layers", full(retrieval)],
  ["retrievalUp-3-0", "layers", [...retrieval].reverse()],
  [
    "retrieval-3-0",
    "layers",
    ["Service desk｜A", "Search｜B", "Knowledge base｜C"],
  ],
  ["gate-4-1", "journey", full(review)],
  ["gate-3-0", "journey", ["Submit｜A", "Review｜B", "Issue｜C"]],
  ["cycle-4-1", "journey", full(cycle)],
  [
    "cycle-4-1",
    "journey",
    full([...cycle.slice(0, 3), "Repeat｜Return to step 1."]),
  ],
] as const)(
  "selects %s with original text in reading order",
  (key, layout, items) => {
    const props = frame(layout, [...items]);
    const scene = prepareCraft(props);
    expect(scene?.key).toBe(key);
    expect(scene?.sizes.get("text")).toBeGreaterThanOrEqual(13);
    const { container } = render(
      <CraftPreview {...props} theme="azure" lang="zh" />,
    );
    const heads = items
      .filter((line) => line.includes("｜"))
      .map((line) => line.split("｜")[0]);
    expect(
      Array.from(
        container.querySelectorAll('[data-slot^="head"]'),
        (el) => el.textContent,
      ),
    ).toEqual(heads);
    expect(screen.getByRole("img")).toHaveAccessibleName(
      ["第 1 页", props.slide.title, ...items, props.slide.source].join(" · "),
    );
  },
);

it("does not infer a closed loop or approval from absent, conditional or negative copy", () => {
  const ordinary = (items: string[]) =>
    prepareCraft(frame("journey", full(items)))?.key;
  for (const end of [
    "归档｜不得返回起点。",
    "重放｜如有问题，回到第一步。",
    "归档｜回到第二步。",
    "End｜Don't return to step 1.",
    "End｜Return to step 11.",
  ]) {
    expect(ordinary([...cycle.slice(0, 3), end])).toBe("journey-4-1");
  }
  for (const gate of [
    "跳过复核｜登记。",
    "核验｜无需复核。",
    "不审核｜示例。",
    "Review｜No review required.",
  ]) {
    expect(ordinary([...review.slice(0, 2), gate, review[3]])).toBe(
      "journey-4-1",
    );
  }
  expect(
    prepareCraft(frame("layers", ["服务台｜工单", "检索服务", "制度库｜条款"]))
      ?.key,
  ).toBe("layers-3-0");
  expect(
    prepareCraft(frame("layers", [retrieval[1], retrieval[0], retrieval[2]]))
      ?.key,
  ).toBe("layers-3-0");
});

it("uses a separate responsibility strip only after three ordered date rows", () => {
  const events = [
    "原截止｜6 月 28 日。",
    "授权｜6月30日。",
    "更正｜同年7月5日。",
    "分工｜商务补件。",
  ];
  expect(prepareCraft(frame("evidence", full(events)))?.key).toBe(
    "timeline-4-1",
  );
  expect(
    prepareCraft(frame("evidence", full([...events].reverse())))?.key,
  ).toBe("dates-4-1");
  expect(
    prepareCraft(
      frame("evidence", full(events.map((s) => s.replace("同年", "不同年")))),
    )?.key,
  ).toBe("evidence-4-1");
});

it("moves a delimited date prefix to the timeline and leaves dates in sentences intact", () => {
  const page = prepareCraft(
    frame(
      "evidence",
      full([
        "原截止｜6 月 28 日，同年原截止日。",
        "原授权｜06月30日，未覆盖新截止日。",
        "更正｜延期至7月5日，须补件。",
      ]),
    ),
  );
  expect(page?.key).toBe("timeline-3-1");
  expect(page?.values).toMatchObject({
    date1: "06月30日",
    text1: "未覆盖新截止日。",
    text2: "延期至7月5日，须补件。",
  });
});

it("separates conditional returns from completion and leaves ambiguous journeys alone", () => {
  const path = [
    "登记｜保留原题。",
    "核查｜查原文。",
    "复验｜用原题。",
    "退回｜没有依据时退回登记。",
  ];
  expect(prepareCraft(frame("journey", full(path)))?.key).toBe(
    "returnBranch-4-1",
  );
  for (const row of [
    "退回｜若材料齐全禁止退回登记。",
    "退回｜缺少附件时退回第二岗。",
    "退回｜如有问题，返回起点。",
    "退回｜缺少附件时退回登记岗。",
    "归档｜记录结果。",
  ]) {
    expect(
      prepareCraft(frame("journey", full([...path.slice(0, 3), row])))?.key,
    ).not.toBe("returnBranch-4-1");
  }
});
it("keeps the shared decision outside both alternatives and distinguishes peers", () => {
  const f = frame("compare", full(["直营｜继续。", "加盟｜先复验。"]));
  expect(prepareCraft(f)?.key).toBe("alternatives-2-1");
  expect(
    prepareCraft(frame("compare", ["直营｜继续。", "加盟｜先复验。"])),
  ).toBeUndefined();
  expect(
    prepareCraft(frame("compare", ["一｜甲", "二｜乙", "三｜丙", "四｜丁"])),
  ).toBeUndefined();
  expect(
    prepareCraft(frame("journey", full(["运营｜甲", "交付｜乙", "售前｜丙"])))
      ?.key,
  ).toBe("peers-3-1");
  expect(
    prepareCraft(
      frame("compare", full(["接收条件｜甲", "退回条件｜乙", "办理责任｜丙"])),
    )?.key,
  ).toBe("peers-3-1");
});

it.each([
  [
    "indicators-4-0",
    "evidence",
    ["覆盖：48 家", "确认：83%", "待复核：3 项", "响应：120 ms"],
  ],
  [
    "indicators-3-1",
    "evidence",
    full(["覆盖｜48 家", "确认｜83%", "待复核｜3 项"]),
  ],
  [
    "change-2-0",
    "evidence",
    ["Before: Re-key entries", "After: Review changes"],
  ],
  [
    "diagnosis-3-0",
    "evidence",
    ["现象：查询慢", "原因：队列积压", "处置：限流"],
  ],
  [
    "inference-3-1",
    "layers",
    full(["输入：脱敏问题", "推理：匹配条款", "输出：附出处的答复"]),
  ],
] as const)(
  "shares editable design %s with the native exporter",
  (key, layout, items) => {
    const args = frame(layout, [...items]);
    const result = prepareCraft(args);
    expect(result?.key).toBe(key);
    const { container } = render(
      <CraftPreview {...args} theme="azure" lang="zh" />,
    );
    expect(screen.getByRole("img").getAttribute("data-scene")).toBe(key);
    expect(container.querySelectorAll("[data-slot^=head]").length).toBe(
      result?.ops.filter(
        (x) => x[0] === "text" && String(x[6]).startsWith("head"),
      ).length,
    );
    expect(container.querySelector("[data-slot=text0]")?.textContent).toBe(
      result?.values.text0,
    );
    expect(container.querySelector('rect[width="0"]')).toBeNull();
  },
);
it("preserves authored ambiguity instead of inferring metrics or a technical pipeline", () => {
  for (const items of [
    ["售前：12天", "售前：3天"],
    ["处理：10天", "周期：待确认"],
    ["输入：提问", "跳过推理：不处理", "输出：未定"],
  ]) {
    const result = prepareCraft(frame("evidence", items));
    expect(result?.key).toMatch(/^evidence-/);
  }
});
it("does not promote duplicate or excess figures into a lead or closing claim", () => {
  const first = ["A: 4", "B: 6", "C: 2"];
  expect(prepareCraft(frame("evidence", [...first, "A: 2"]))).toBeUndefined();
  expect(
    prepareCraft(frame("evidence", [...first, "D: 9", "E: 7"])),
  ).toBeUndefined();
  const valid = prepareCraft(
    frame("evidence", [...first, "D: 123456.1234万元"]),
  );
  expect(valid?.key).toBe("indicators-4-0");
  expect(valid?.sizes.get("text")).toBeLessThan(20);
});

it("keeps illustrated evidence editable and distinguishes explicit returns", () => {
  const v = frame("evidence", full(["现状：审核", "目标：复核"]));
  expect(prepareCraft(v)?.key).toBe("change-2-1");
  v.slide.treatment = "focus";
  expect(prepareCraft(v)?.key).toBe("focus-2-1");
  const steps = ["登记｜记录问题", "核对｜查原文", "复验｜用原题"];
  expect(
    prepareCraft(frame("journey", [...steps, "退回｜若缺材料，送回登记。"]))
      ?.key,
  ).toBe("returnBranch-4-0");
  expect(
    prepareCraft(frame("journey", [...steps, "退回｜若缺材料，不再退回登记。"]))
      ?.key,
  ).toBe("exceptionRow-4-0");
  expect(
    prepareCraft(
      frame("layers", [
        "接入层｜门店端",
        "编排层｜租户策略",
        "模型层｜本地推理",
        "数据层｜已生效文件",
      ]),
    )?.key,
  ).toBe("planes-4-0");
  expect(
    prepareCraft(frame("evidence", ["已办｜3 件。", "待办｜1 件。"]))?.key,
  ).toBe("indicators-2-0");
});

it("keeps negated returns and revised layouts separate", () => {
  const steps = ["登记｜记录原题", "核查｜查原文", "复验｜用原题"];
  const v = frame(
    "journey",
    full([...steps, "退回｜如果找不到原文，不要直接退回登记。"]),
  );
  expect(prepareCraft(v)?.key).toBe("exceptionRow-4-1");
  v.slide.treatment = "focus";
  expect(prepareCraft(v)?.key).toBe("conditionList-4-1");
});

it("keeps a nonchronological date next to its event", () => {
  const v = prepareCraft(
    frame("evidence", [
      "三个日期均在同一年。",
      "原截止｜3月12日。",
      "公告｜3月6日。",
      "新截止｜3月26日。",
      "按新日期复核。",
    ]),
  );
  expect(v?.key).toBe("datePairs-3-1");
  expect(v?.values).toMatchObject({
    head0: "原截止",
    text0: "3月12日。",
    head1: "公告",
    text1: "3月6日。",
  });
});

it.each([
  [
    "先试一个展厅，还是一次覆盖全馆？",
    ["单厅｜一组", "全馆｜两组"],
    "focusChoice-2-1",
  ],
  [
    "Three roles",
    ["场馆｜检查", "主办｜确认", "服务｜留存"],
    "focusPeople-3-1",
  ],
  ["三方职责", ["场馆｜检查", "主办｜确认"], "focus-2-1"],
  ["二选一", ["没有标题", "全馆｜两组"], "focus-2-1"],
] as const)("uses a scoped metaphor for %s", (title, items, key) => {
  const v = frame("evidence", full([...items]));
  v.slide.treatment = "focus";
  v.slide.title = title;
  expect(prepareCraft(v)?.key).toBe(key);
});
