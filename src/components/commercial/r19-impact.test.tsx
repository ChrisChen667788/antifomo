import { expect, it } from "vitest";
import { parsePairs, asFen, briefText } from "./r19-impact-data";
it("2.240.2 允许粘贴制表符并保留不合格样本", () => {
  const valid = "S1\t20\t12\t5\t通过\r\nS2 22 10 4 未过";
  expect(parsePairs(valid)).toEqual([
    { key: "S1", before: 20, after: 12, rework: 5, quality: "met" },
    { key: "S2", before: 22, after: 10, rework: 4, quality: "failed" },
  ]);
  for (const raw of [
    "",
    valid.replace("S2", "s1"),
    valid.replace("12", "-1"),
    valid.replace("22", "0"),
    valid.replace("通过", "未核"),
    valid.replace("10", "1.2"),
    valid + " 备注",
  ])
    expect(typeof parsePairs(raw)).toBe("string");
});
it("2.241.2 以分提交，拒绝截断及科学计数", () => {
  expect(
    ["89.1", "0.03", "12.80", "0", "1.003", "1e3", "-3", ""].map(asFen),
  ).toEqual([8910, 3, 1280, 0, null, null, null, null]);
});
it("2.243.2 复制摘要只采纳指定的统计字段", () => {
  const brief = {
    revision: 2,
    trial_revision: 1,
    baseline: "2026-01-10",
    observed: "2026-01-24",
    size: 3,
    before: 90,
    after: 71,
    rework: 5,
    slower: 1,
    failed: 0,
    credit: 19,
    median: 5,
    without_best: 1,
    reference: "sample-99",
    cost_fen: 98765,
  };
  const summary = briefText(brief);
  expect(summary).toContain("含返工 71");
  expect(summary).toContain("未证明现金收益");
  expect(summary).not.toMatch(/sample-99|98765/);
});
