import type { CommercialSpace } from "@/lib/api/commercial";
import type { Opportunity } from "@/lib/api/commercial-business";
import type { AuthBoundary } from "./use-commercial-action";

export type Language = "zh" | "en";
export type TeamPanelProps = AuthBoundary & {
  token: string;
  space: CommercialSpace;
  userId: string;
  persona: string;
  lang: Language;
  opportunity: Opportunity;
};

const stages = {
  lead: ["线索", "Lead"],
  discovery: ["需求发现", "Discovery"],
  qualified: ["已确认条件", "Qualified"],
  solution: ["方案验证", "Solution validation"],
  proposal: ["商务提案", "Proposal"],
  won: ["赢单", "Closed won"],
  lost: ["关闭或丢单", "Closed lost"],
};
export function stageName(stage: Opportunity["stage"], lang: Language) {
  return stages[stage]?.[lang === "en" ? 1 : 0] ?? "—";
}
export function failureText(lang: Language, code: number) {
  const pair =
    code === 403 || code === 404
      ? [
          "没有当前记录的权限，请刷新权限。",
          "Access changed. Refresh your permissions.",
        ]
      : code === 409
        ? [
            "内容或授权已变化，请重新核对。",
            "Record or authorisation changed. Reload and check the latest version.",
          ]
        : code === 422
          ? [
              "请核对必填项、岗位、来源和时间。",
              "Check required fields, role, evidence and dates.",
            ]
          : [
              "暂时无法完成操作，请重试。",
              "Could not complete this step. Please retry.",
            ];
  return pair[lang === "en" ? 1 : 0];
}
