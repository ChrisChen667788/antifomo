import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { DealCouncil, strategy, type Council } from "./deal-council";

it("keeps exact fen and separates advice from authority", () => {
  const request = strategy({ primary_fen: "0.29", alternative_fen: "100.12", cost_basis: "每月" });
  expect(request.primary_fen).toBe(29);
  expect(request.alternative_fen).toBe(10012);
  const plan: Council = {
    stage: "check_permissions",
    comparison: {
      sample: "样本甲",
      metric: "吞吐",
      unit: "次",
      statistic: "peak",
      load: "100并发",
      environment: "离线",
    },
    scope: "月",
    boundary: "本地接口",
    threshold: 90,
    direction: "at_least",
    stop: "越界停止",
    criterion: "按原件",
    counterexample: "并发不足",
    cost_basis: "含算力",
    methods: [
      { route: "ai", reason: "可试", cost_fen: 29 },
      { route: "process", reason: "人工回退", cost_fen: 10012 },
    ],
    roles: [
      { role: "sa", position: "support", facts: ["现场原句"], counter: "不可替代均值", gap: "需授权" },
      { role: "product", facts: [] },
    ],
  };
  const html = renderToStaticMarkup(<DealCouncil plan={plan} />);
  for (const s of [
    "现场原句",
    "峰值",
    "独立意见未展示",
    "禁止承诺上线",
    "需授权",
    "人工回退",
    "0.29",
    "100.12",
  ])
    expect(html).toContain(s);
});
