import type { OpportunityStage } from "@/lib/api/commercial-business";
import type { CommercialIconName } from "./icons";

export const groups = [
  { id: "overview", label: "概览与行动", icon: "board" },
  { id: "presales", label: "售前与投标", icon: "review" },
  { id: "delivery", label: "交付与服务", icon: "handoff" },
  { id: "history", label: "资料与历史", icon: "folder" },
] as const;

export const sections = [
  { id: "plan", group: "overview", label: "六卡与行动" },
  { id: "slides", group: "presales", label: "AI 演示文稿" },
  { id: "firstVisit", group: "presales", label: "商机首访单" },
  { id: "meetings", group: "presales", label: "拜访准备与记录" },
  { id: "decision", group: "presales", label: "投标决策" },
  { id: "library", group: "history", label: "资料与引用" },
  { id: "memory", group: "history", label: "项目经验" },
  {
    id: "review",
    group: "presales",
    label: "会审与演练",
    modernLabel: "项目会审",
  },
  { id: "responseBook", group: "presales", label: "标包响应编审" },
  { id: "successPlan", group: "delivery", label: "客户成功计划" },
  { id: "pursuit", group: "presales", label: "追单推演" },
  { id: "acceptance", group: "delivery", label: "项目验收台账" },
  { id: "competitors", group: "presales", label: "竞品异议" },
  {
    id: "bid",
    group: "presales",
    label: "政策与投标响应",
    modernLabel: "标包资格与投标响应",
  },
  { id: "delivery", group: "delivery", label: "交付与服务移交" },
  { id: "service", group: "delivery", label: "工单与回访" },
  { id: "fulfillment", group: "delivery", label: "履约与续约" },
  { id: "followupCheck", group: "overview", label: "回访与代岗" },
  { id: "tenderCheck", group: "presales", label: "标书核对" },
  { id: "deliveryCheck", group: "delivery", label: "启动与复验" },
  { id: "evidenceCheck", group: "history", label: "原文核对" },
  { id: "coachCheck", group: "overview", label: "经验与练习" },
  { id: "partnerCheck", group: "presales", label: "伙伴范围" },
  { id: "coaching", group: "presales", label: "新人首访准备" },
] as const;

export type Tool = (typeof sections)[number];
type Key = Tool["id"];

export function toolLabel(tool: Tool) {
  return "modernLabel" in tool ? tool.modernLabel : tool.label;
}

// Local navigation only. No project text, customer name or search history is indexed.
export const catalog: Record<
  Key,
  { icon: CommercialIconName; task: string; aliases: string }
> = {
  slides: { icon: "slides", task: "用项目资料制作、改写和美化可编辑 PPT", aliases: "PPTX 幻灯片 方案汇报 路演 讲稿 slides powerpoint presentation" },
  followupCheck: { icon: "people", task: "对客查重、归还任务、锁定预测", aliases: "联系 回访 代岗 follow-up forecast duplicates" },
  tenderCheck: { icon: "agreement", task: "复核报价、印章与答疑", aliases: "分包 续页 报价 回传 tender pricing" },
  deliveryCheck: { icon: "handoff", task: "检查排期、复验条件与值班", aliases: "启动 复验 跨班 kickoff retest" },
  evidenceCheck: { icon: "folder", task: "在标包内找条款、校对金额并回到原件", aliases: "附件 搜索 金额 OCR evidence" },
  coachCheck: { icon: "coaching", task: "验证建议出处、岗位练习与本机推理", aliases: "训练 新人 经验 模型 practice" },
  partnerCheck: { icon: "network", task: "检查外部企业的邀请与可见资料", aliases: "分包 合作方 企业邀请 partner" },
  plan: {
    icon: "board",
    task: "行动分工、截止日与进度",
    aliases: "任务 逾期 待办 跟进 负责人 分派 6卡 tasks plan",
  },
  firstVisit: {
    icon: "business",
    task: "填写首访单，确认本包问题",
    aliases: "首次拜访 初访 客户访谈 first visit",
  },
  meetings: {
    icon: "people",
    task: "联访、决策链与售前申请",
    aliases:
      "客户原话 会后记录 联系人 引荐 预约 资源 约售前 售前协同 竞争路线 接单 协作 presales request meeting stakeholder",
  },
  decision: {
    icon: "check",
    task: "评估是否投标",
    aliases: "投不投 参与 放弃 go no go",
  },
  library: {
    icon: "folder",
    task: "查找材料与引用依据",
    aliases: "附件 文档 来源 原文 资料库 evidence documents",
  },
  memory: {
    icon: "memory",
    task: "查已审方法与适用条件",
    aliases: "复用 岗位知识库 经验库 SOP knowledge lessons",
  },
  review: {
    icon: "review",
    task: "核对项目判断与分歧",
    aliases: "审查 复盘 审议 策略 智囊团 review",
  },
  responseBook: {
    icon: "review",
    task: "补件分工、响应编写与签发",
    aliases: "补证 标书 编标 证明材料 复核 截标 导出 RFP response RFQ",
  },
  successPlan: {
    icon: "outcomes",
    task: "客户价值、工时与改进",
    aliases: "投入产出 成效 返工 成本 观察 复盘 客户成功 ROI success",
  },
  pursuit: {
    icon: "radar",
    task: "评估竞争与跟进策略",
    aliases: "商机推进 追单 策略 pursuit",
  },
  acceptance: {
    icon: "quality",
    task: "核实验收条件与结果",
    aliases: "验收单 签收 复验 acceptance",
  },
  competitors: {
    icon: "people",
    task: "客户质疑与竞争反馈",
    aliases: "友商 对手 异议处理 反驳 竞对 objection competitive",
  },
  bid: {
    icon: "business",
    task: "查资质、授权与条款缺口",
    aliases:
      "招标 资格核查 标包核查 证明 授权书 原厂 政策解读 bid tender eligibility",
  },
  delivery: {
    icon: "handoff",
    task: "移交、变更与人员排期",
    aliases:
      "交接 交付复测 复验 人日 工期 顺延 请假 资源调配 delivery handoff schedule",
  },
  service: {
    icon: "ticket",
    task: "跟进工单、首响与回访",
    aliases: "售后 报障 故障 服务时限 计时 SLA ticket support",
  },
  fulfillment: {
    icon: "clock",
    task: "跟踪合同、承诺和续约",
    aliases: "续签 到期 交付承诺 合同履约 renewal contract",
  },
  coaching: {
    icon: "today",
    task: "新人会前演练",
    aliases: "带教 训练 辅导 新手 coaching practice",
  },
};

function normalize(text: string) {
  return text
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[\p{P}\s]+/gu, " ")
    .trim();
}

export function findTools(query: string, reviewer: boolean) {
  const term = normalize(query);
  const parts = term.split(" ");
  const results: { tool: Tool; task: string; score: number }[] = [];
  for (const group of groups) {
    for (const tool of sections) {
      if (tool.group !== group.id || (!reviewer && tool.id === "slides")) continue;
      // Read-only members cannot see the staffing widget inside meeting notes.
      const viewOnly = !reviewer && tool.id === "meetings";
      const { task, aliases } = viewOnly
        ? { task: "查看拜访资料", aliases: "meeting" }
        : catalog[tool.id];
      const name = normalize(toolLabel(tool));
      const terms = normalize(
        [name, tool.label, group.label, task, aliases].join(" "),
      );
      if (parts.every((part) => terms.includes(part))) {
        const score = !term
          ? 0
          : name === term
            ? 3
            : name.includes(term)
              ? 2
              : normalize(task).includes(term)
                ? 1
                : 0;
        results.push({ tool, task, score });
      }
    }
  }
  return results.sort((a, b) => b.score - a.score);
}

const byStage: Record<OpportunityStage, Key[]> = {
  lead: ["meetings", "plan", "coaching"],
  discovery: ["meetings", "plan", "competitors"],
  qualified: ["bid", "decision", "meetings"],
  solution: ["meetings", "review", "competitors"],
  proposal: ["responseBook", "bid", "decision"],
  won: ["delivery", "acceptance", "successPlan"],
  lost: ["memory", "library", "review"],
};

export function shortcuts(
  group: string,
  current: string,
  stage: OpportunityStage,
  reviewer: boolean,
  persona?: string,
) {
  let ids: Key[];
  if (!reviewer) ids = ["library", "memory", "plan"];
  else if (group === "history") ids = ["library", "memory", "plan"];
  else if (
    group === "delivery" ||
    (group === "overview" &&
      ["delivery", "service"].includes(persona ?? "") &&
      stage !== "lost")
  ) {
    ids =
      persona === "service"
        ? ["service", "successPlan", "fulfillment", "delivery"]
        : ["delivery", "acceptance", "service", "fulfillment"];
  } else if (group === "presales") {
    ids =
      current === "bid" || current === "responseBook" || current === "decision"
        ? ["bid", "responseBook", "decision", "meetings"]
        : ["meetings", "competitors", "review", "bid"];
  } else ids = byStage[stage] ?? byStage.lead;
  return ids
    .filter((id) => id !== current)
    .slice(0, 3)
    .map((id) => sections.find((tool) => tool.id === id)!);
}
