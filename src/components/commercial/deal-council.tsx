import type { ProjectField } from "./project-form";
const names = { sales: "销售", sa: "架构", product: "产品", delivery: "交付" };
const choices = { process: "流程优化", data: "数据治理", ai: "AI 应用" };
const options = Object.entries(choices) as [string, string][];
export const comparisonFields: ProjectField[] = [
  { key: "preferred", label: "首选路线（提案已采用）", required: true, options },
  { key: "fallback", label: "备选路线（不得已排除）", required: true, options },
  {
    key: "cost_basis",
    label: "两条路线共同的估算周期、数据量与费用范围",
    required: true,
    placeholder: "如每月 10 万次，含实施分摊、算力、运维",
  },
  ...["primary", "alternative"].map((key, i) => ({
    key: key + "_fen",
    kind: "number" as const,
    label: (i ? "备选" : "首选") + "估算成本（元）",
    step: 0.01,
    min: 0,
    required: true,
  })),
];
export function strategy(f: Record<string, string>) {
  return {
    preferred: f.preferred,
    fallback: f.fallback,
    cost_basis: f.cost_basis,
    primary_fen: Math.round(Number(f.primary_fen) * 100),
    alternative_fen: Math.round(Number(f.alternative_fen) * 100),
  };
}
const states = {
  collect: "待各岗独立提交",
  discuss: "待裁决",
  stop: "已停止",
  check_permissions: "转验证条件核查",
};
const statistic = { peak: "峰值", mean: "均值", p95: "P95", rate: "比例" };
const direction = { at_least: "≥", at_most: "≤", equal: "=" };
const position = { support: "支持", oppose: "反对", defer: "待核" };
export interface Council {
  stage: keyof typeof states;
  scope: string;
  boundary: string;
  cost_basis: string;
  threshold: number;
  direction?: keyof typeof direction;
  comparison: {
    metric: string;
    statistic: keyof typeof statistic;
    unit: string;
    load: string;
    environment: string;
    sample: string;
  };
  methods: { route: keyof typeof choices; reason: string; cost_fen: number }[];
  roles: {
    role: keyof typeof names;
    position?: keyof typeof position;
    judgment?: string;
    facts: string[];
    counter?: string;
    gap?: string;
    action?: string;
  }[];
  criterion: string;
  counterexample: string;
  stop: string;
}
export function DealCouncil({ plan: p }: { plan: Council }) {
  const c = p.comparison;
  return (
    <section className="space-y-3 rounded-lg border p-3 text-sm break-words" aria-label="竞品会审">
      <h4 className="font-semibold">方案取舍 · {states[p.stage]}</h4>
      <p>
        {c.environment} · {c.sample} · {p.scope} · {c.load} · {p.boundary}
      </p>
      <p>
        验证目标　{c.metric}（{statistic[c.statistic]}）{p.direction ? direction[p.direction] : "，目标值 "}
        {p.threshold} {c.unit}，{p.criterion}
      </p>
      <div className="grid gap-3 md:grid-cols-2">
        {p.methods.map((x, i) => (
          <div key={x.route} className="border-l-2 pl-3">
            <strong>
              {i ? "备选" : "首选"} · {choices[x.route]}
            </strong>
            　¥{(x.cost_fen / 100).toLocaleString("zh-CN", { minimumFractionDigits: 2 })}
            <p>{x.reason}</p>
          </div>
        ))}
      </div>
      <p>同口径估算（待核）　{p.cost_basis}</p>
      <div className="overflow-x-auto">
        <table className="w-full text-left">
          <thead>
            <tr>
              {["岗位", "原件摘录与判断", "反例", "待核与行动"].map((h) => (
                <th key={h} className="p-2">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {p.roles.map((x) => (
              <tr key={x.role} className="border-t align-top">
                <th scope="row" className="whitespace-nowrap p-2">
                  {names[x.role]}
                </th>
                {x.position ? (
                  <>
                    <td className="p-2">
                      {x.facts.length ? x.facts.map((f, i) => <q key={i}>{f}</q>) : "未附可用原件"}
                      <p>
                        {position[x.position]} · {x.judgment}
                      </p>
                    </td>
                    <td className="p-2">{x.counter || "未提出"}</td>
                    <td className="p-2">
                      {x.gap || "未列明"}
                      <p>{x.action}</p>
                    </td>
                  </>
                ) : (
                  <td colSpan={3} className="p-2">
                    独立意见未展示
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        反例　{p.counterexample}　停止与回退　{p.stop}
      </p>
      {p.stage !== "stop" && (
        <p>
          缺样本授权、就绪环境、客户验收人、投入上限或退出条件时仅可补件或用合成数据演示。开测另办，禁止承诺上线。
        </p>
      )}
    </section>
  );
}
