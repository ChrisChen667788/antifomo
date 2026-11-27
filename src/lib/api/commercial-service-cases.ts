import { commercialRequest } from "./commercial";
import { projectPath, sendJSON } from "./commercial-project";
import type { ProjectRecord } from "./commercial-project";

export function serviceDuration(minutes: number | null | undefined) {
  if (typeof minutes !== "number" || !Number.isFinite(minutes)) return "待核";
  if (minutes > 0 && minutes < 1)
    return Math.max(1, Math.round(minutes * 60)) + " 秒";
  return Number(minutes.toFixed(1)) + " 分钟";
}

export const caseStates: Record<string, string> = {
  open: "处理中",
  waiting: "等待客户",
  verifying: "解决待验证",
  closed: "已验证关闭",
};
export const caseActions: Record<string, string> = {
  open: "受理",
  assign: "分派",
  respond: "首次响应",
  note: "回访记录",
  wait: "等待客户",
  resume: "恢复处理",
  resolve: "提交解决措施",
  verify: "验证关闭",
  reopen: "复发重开",
};
export const reviewStates: Record<string, string> = {
  draft: "草稿",
  submitted: "待审阅",
  approved: "可复用",
  returned: "退回补充",
};
export interface ServiceReview {
  id: string;
  author_id: string;
  evidence?: {
    signal_id: string;
    revision_id: string;
    span_id: string;
    quote: string;
  };
  reviewer_id?: string;
  scope: string;
  status: string;
  cause?: string;
  measure?: string;
  verification?: string;
  remaining?: string;
  conditions?: string;
  decision?: string;
}
export interface Expansion {
  id: string;
  kind: string;
  department: string;
  value: string;
  counterevidence: string;
  next_step: string;
  owner_id: string;
  status: string;
  contract_end?: string;
  opportunity_id?: string;
  decision_reason?: string;
  proposed_by?: string;
  created_at?: string;
  decided_at?: string;
  reply_id?: string;
}
export interface CrmState {
  external_id?: string;
  external_revision?: string;
  remote_status?: string;
  remote_impact?: string;
  status_diff?: boolean;
  impact_diff?: boolean;
  conflict?: boolean;
  synced?: boolean;
  intent?: {
    status: string;
    note: string;
    request_id?: string;
    settled_via?: "write" | "lookup";
    receipt_id_complete?: boolean;
    proposer?: string;
    last_lookup?: { status: "matched" | "unverified" };
    value?: string;
    receipt_id?: string;
  };
}
export interface ServiceData {
  title: string;
  impact: string;
  state: string;
  owner_id: string;
  delivery_id: string;
  delivery_revision: number;
  purpose: string;
  item_id: string;
  contract?: { id: string; revision: number };
  contract_ref?: string;
  r7_followup?: {
    reason: string;
    action: string;
    due_on: string;
    status: string;
    owner_id?: string;
  };
  sla_minutes?: number;
  calendar: string;
  pause_while_waiting: boolean;
  events: {
    action: string;
    at: string;
    state: string;
    note: string;
    actor_id: string;
    owner_id: string;
  }[];
  reviews: ServiceReview[];
  expansions: Expansion[];
  crm: CrmState;
}
export type ServiceCase = ProjectRecord<ServiceData> & {
  opportunity_id: string;
  opportunity_title: string;
  next_visit_status?: string | null;
  baseline: {
    title: string;
    item: string;
    acceptance: string;
    revision: number;
    digest: string;
  };
  clocks: {
    work_minutes: number;
    verification_minutes: number;
    waiting_minutes: number;
    first_response_minutes: number | null;
    first_close_minutes: number | null;
    last_verified_at: string | null;
    remaining_minutes: number | null;
    overdue: boolean | null;
    reopen_count: number;
  };
};
export const casesPath = (id: string) => projectPath(id) + "/service-cases";
export const casesApi = {
  list: (token: string, id: string) =>
    commercialRequest<{ items: ServiceCase[]; crm_write_enabled: boolean }>(
      casesPath(id),
      token,
    ),
  queue: (
    token: string,
    space: string,
    options?: { view: string; limit: number; cursor?: string },
  ) =>
    commercialRequest<{
      items: ServiceCase[];
      crm_write_enabled: boolean;
      next_cursor?: string | null;
    }>(
      `/api/commercial/spaces/${encodeURIComponent(space)}/service-cases` +
        (options
          ? "?" +
            new URLSearchParams({
              view: options.view,
              limit: String(options.limit),
              ...(options.cursor ? { cursor: options.cursor } : {}),
            })
          : ""),
      token,
    ),
  read: (token: string, oid: string, cid: string) =>
    commercialRequest<ServiceCase>(
      casesPath(oid) + "/" + encodeURIComponent(cid),
      token,
    ),
  save: (
    token: string,
    oid: string,
    suffix: string,
    body: Record<string, unknown>,
  ) =>
    commercialRequest<ServiceCase>(
      casesPath(oid) + suffix,
      token,
      sendJSON(body),
    ),
};
