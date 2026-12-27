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
  accept_shift: "接班核对",
  return_shift: "退回补证",
  link_contract: "补录登记合同",
  amend_terms: "补充条款重算",
  approve_pause: "核对暂停批复",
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
    approver?: string;
    protocol?: number;
    complete_lookup?: boolean;
    external_revision?: string;
    approved_revision?: number;
    local_revision?: number;
    old_value?:string;
    costs?: { net_seconds?:number|null };
    remote_conflict?: { current_revision?:string; current_status?:string };
    last_lookup?: { status: "matched" | "unverified" };
    value?: string;
    receipt_id?: string;
  };
}
export interface CaseInterval {
  start: string;
  end: string;
  reason: string;
  calendar_rev: number | null;
  charged_seconds: number;
  response_seconds: number;
}
export interface ClockVersion {
  as_of: string;
  charged_minutes: number;
  terms_digest: string;
  due_at: string | null;
  segments: CaseInterval[];
}
export interface ServiceData {
  clock_revisions?: {case_revision:number;effective_at:string;original:ClockVersion;updated:ClockVersion;delta_minutes:number}[];
  clock_alerts?: {key:string;kind:string;threshold_minutes:number;deadline:string;at:string}[];
  temporary_owner_id?: string;
  proof_owner_id?: string;
  contract_origin?: "registered" | "manual" | "absent";
  contract_terms?: { opens: string; closes: string; calendar: string; pause_rule?: string };
  shift?: {
    receiver_id: string;
    case_revision: number;
    received: boolean;
    readback: {
      lot: {id:string;revision:number};
      contact: string;
      waiting_for: string;
      escalation: string;
      window_start: string;
      window_end: string;
      first_inspection: string;
      observe_until: string;
      next_visit_at: string;
    };
  };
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
    wait_target?: string;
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
export type InternalRead = {
  revision: number;
  request_revision: number;
  focus: "triage" | "contract" | "retest" | "visit";
  receiver_id: string;
  actor_id: string;
  action: "request" | "confirm" | "return" | "withdraw";
  note: string;
  due_at: string;
  at: string;
};
export type ServiceCase = ProjectRecord<ServiceData> & {
  coordination?: {
    state: InternalRead["action"] | "stale";
    assigned_to_me: boolean;
    overdue: boolean;
    as_of: string;
    history: InternalRead[];
  };
  opportunity_id: string;
  opportunity_title: string;
  next_visit_status?: string | null;
  handover?: {
    state: "pending" | "accepted";
    can_promise: boolean;
    missing: string[];
    on_duty: string;
  };
  baseline: {
    title: string;
    item: string;
    acceptance: string;
    revision: number;
    digest: string;
    open_issues?: { item_id:string; title:string; status:string; owner_id:string }[];
  };
  clocks: {
    as_of?: string;
    response_status?: "closed" | "responded" | "waiting" | "due" | "late" | "unverified";
    segments?: CaseInterval[];
    charged_minutes?: number;
    due_at?: string | null;
    response_due_at?: string | null;
    pending_review?: boolean;
    paused?: boolean;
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
  eventResult: (token: string, oid: string, cid: string, requestId: string) =>
    commercialRequest<{status:"committed" | "not_submitted" | "unknown"; revision?:number}>(
      casesPath(oid) + "/" + encodeURIComponent(cid) + "/event-result/" + encodeURIComponent(requestId),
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
