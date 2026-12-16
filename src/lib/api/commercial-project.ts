import { CommercialApiError, commercialRequest } from "./commercial";
import type { EvidenceRef } from "./commercial-business";
export interface ProjectRecord<T> {
  id: string;
  revision: number;
  data: T;
  created_at: string;
}
export interface WorkAssignment {
  origin_key?: string;
  weekly_decision?: string;
  weekly_receipt?: {
    pending?: {assignee_id: string; due_at: string} | null;
    reason: string;
    abandoned: boolean;
    can_respond: boolean;
  };
  id: string;
  title: string;
  opportunity_id: string;
  owner_id: string | null;
  due_at: string | null;
  status: string;
  revision: number;
  in_focus: boolean;
}
export interface ActionCard {
  action_type: string;
  title: string;
  summary: string;
  evidence: string[];
  recommended_steps: string[];
}
export interface Playbook {
  id: string;
  revision: number;
  opportunity_id?: string;
  migration_item_id: string;
  mode: string;
  cards: ActionCard[];
  rule_version: string;
}
export type VisitRole = "sales" | "sa";
export interface Guide {
  preparation?: {
    verified: {topic:string; title:string; subject:string; category:string|null; statement:string; limit:string; valid_until:string; revision:number; evidence:string[]; citation_id?:string; claim_type?:string; product_version?:string; partner_responsibility?:string;
      source_refs?: {signal_id:string;revision_id:string;span_id:string;quote:string;title:string;url:string}[]}[];
    pending: {topic:string; question:string; reason?:string}[];
    lot?: {status:string;review_required:boolean;submission_at:string|null;qualification_changed:boolean;
      sources:{revision_id:string;title:string;url:string;notice_kind:string}[]}|null;
    field_checks: {confirmed:number; needs_evidence:number; stale:number};
  };
  role: VisitRole;
  questions: string[];
  people: string[];
  materials: string[];
  completion: string[];
  guide_mode?: "source_linked" | "generic";
  source_refs?: Partial<EvidenceRef>[];
}
export interface MeetingData {
  role: VisitRole;
  customer_facts: string;
  unconfirmed: string;
  next_contact: string;
  next_action: string;
  owner_id: string;
  due_at?: string;
  comments?: { field: string; comment: string }[];
}
export type MeetingRow = ProjectRecord<MeetingData>;
export type BidChoice = "continue" | "partner" | "defer" | "verify";
export type Qualification = "met" | "unknown" | "failed";
export interface DecisionData {
  choice: BidChoice;
  qualification: Qualification;
  buyer_role: string;
  assignment_id?: string | null;
  gaps: string;
  reason: string;
}
export interface DecisionView {
  current: ProjectRecord<DecisionData> | null;
  procurement: {
    deadline_status: string;
    notice_deadlines?: { id: string; kind: string; raw_text: string; at: string | null; status: string }[];
    deadlines: { id: string; kind: string; raw_text: string; at: string | null; status: string }[];
  };
  schedule: {
    offset_days: number;
    role: string;
    task: string;
    suggested_at: string;
    requires_reschedule: boolean;
  }[];
}
const enc = encodeURIComponent;
export const projectPath = (opportunity: string) =>
  "/api/commercial/opportunities/" + enc(opportunity);
export const sendJSON = (value: unknown, method = "POST") => ({
  method,
  body: JSON.stringify(value),
});
export type PlanSummary = Pick<Playbook, "id" | "revision" | "mode" | "rule_version" | "opportunity_id"> & {
  card_count?: number;
  actor_id?: string;
  title?: string;
};
export interface PlanPage {
  items: PlanSummary[];
  current_revision?: number;
  next_cursor?: string | null;
}

// Keep cursor encoding and page size consistent across the three commercial selectors.
export function summaryQuery(after?: string) {
  const query = new URLSearchParams({ summary: "true", limit: "25" });
  if (after) query.set("after", after);
  return query;
}

export async function summaryRequest<T>(base: string, token: string, params: URLSearchParams, signal?: AbortSignal): Promise<T> {
  try {
    return await commercialRequest<T>(base + "?" + params, token, {signal});
  } catch (error) {
    if (params.has("after") && error instanceof CommercialApiError && error.status === 422) {
      throw new CommercialApiError(422, {code: "commercial_page_expired"});
    }
    throw error;
  }
}

function playbooks(t: string, o: string): Promise<{ items: Playbook[]; current_revision?: number }>;
function playbooks(t: string, o: string, page: { after?: string; signal?: AbortSignal }): Promise<PlanPage>;
function playbooks(t: string, o: string, page?: { after?: string; signal?: AbortSignal }) {
  const base = projectPath(o) + "/playbooks";
  if (!page) return commercialRequest<{ items: Playbook[]; current_revision?: number }>(base, t);
  return summaryRequest<PlanPage>(base, t, summaryQuery(page.after), page.signal).then((result) => {
    if (result.items.some((row) => row.opportunity_id !== undefined && row.opportunity_id !== o)) {
      throw new Error("Unexpected playbook scope");
    }
    return result;
  });
}

export const projectApi = {
  playbooks,
  playbook: (t: string, o: string, revision: number, signal?: AbortSignal) =>
    commercialRequest<Playbook>(projectPath(o) + "/playbooks?" + new URLSearchParams({ revision: String(revision) }), t, {signal}),
  preview: (t: string, o: string, item: string) =>
    commercialRequest<Playbook>(
      projectPath(o) + "/playbooks/preview",
      t,
      sendJSON({ migration_item_id: item }),
    ),
  savePlan: (t: string, o: string, data: unknown) =>
    commercialRequest<Playbook>(projectPath(o) + "/playbooks", t, sendJSON(data)),
  compare: (t: string, o: string, v: number, base: number) =>
    commercialRequest<{ changed_action_types: string[] }>(
      projectPath(o) + "/playbooks/" + v + "/compare?base_revision=" + base,
      t,
    ),
  assignments: (t: string, o: string) =>
    commercialRequest<{ items: WorkAssignment[] }>(projectPath(o) + "/assignments", t),
  assign: (t: string, o: string, data: unknown) =>
    commercialRequest<WorkAssignment>(projectPath(o) + "/assignments", t, sendJSON(data)),
  updateAssignment: (t: string, a: string, data: unknown) =>
    commercialRequest<WorkAssignment>(
      "/api/commercial/assignments/" + enc(a),
      t,
      sendJSON(data, "PATCH"),
    ),
  focus: (t: string, space: string) =>
    commercialRequest<{ items: WorkAssignment[] }>(
      "/api/commercial/focus?space_id=" + enc(space),
      t,
    ),
  guide: (t: string, o: string, r: VisitRole) =>
    commercialRequest<Guide>(projectPath(o) + "/meeting-guide?role=" + r, t),
  meetings: (t: string, o: string) =>
    commercialRequest<{ items: MeetingRow[] }>(projectPath(o) + "/meetings", t),
  visit: (t: string, o: string, data: unknown) =>
    commercialRequest<MeetingRow>(projectPath(o) + "/meetings", t, sendJSON(data)),
  comment: (t: string, o: string, m: string, data: unknown) =>
    commercialRequest<MeetingRow>(
      projectPath(o) + "/meetings/" + enc(m) + "/comments",
      t,
      sendJSON(data),
    ),
  decision: (t: string, o: string) =>
    commercialRequest<DecisionView>(projectPath(o) + "/bid-decision", t),
  saveDecision: (t: string, o: string, data: unknown) =>
    commercialRequest<ProjectRecord<DecisionData>>(
      projectPath(o) + "/bid-decision",
      t,
      sendJSON(data),
    ),
};
