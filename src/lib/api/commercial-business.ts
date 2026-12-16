import type { WorkAssignment } from "./commercial-project";
import { commercialRequest, readCommercialPages } from "./commercial";

export interface EvidenceRef { signal_id: string; revision_id: string; span_id: string; quote: string }
export interface AccountMerge { id: string; source_id: string; target_id: string; source_revision: number; reason: string; undone_at: string | null }
export interface BusinessAccount { id: string; space_id: string; name: string; identifier_scheme: string | null; identifier_value: string | null; identity_status: "strong" | "candidate"; parent_id: string | null; merged_into_id: string | null; owner_id: string; revision: number; signal_ids: string[]; aliases: { kind: string; value: string; status: string }[]; merges: AccountMerge[] }
export interface AccountCreate { space_id: string; name: string; signal_ids: string[]; identifier_scheme?: "uscc" | "registration" | "official_uri"; identifier_value?: string; parent_id?: string; legacy_slug?: string; idempotency_key: string }
export type OpportunityStage = "lead" | "discovery" | "qualified" | "solution" | "proposal" | "won" | "lost";
export interface FollowupPriority {
  basis:string; revision:number; customer_fit:string; qualification:string;
  qualification_gap:string; bid_choice:string|null; source_title:string; source_revision:string;
  submission:string|null; deadline_status:string|null; source_stage:string|null; source_type:string|null;
  preference:"normal"|"first"|"later"; reason:string; requires_review:boolean; can_edit:boolean;
  fit_evidence: EvidenceRef[]; qualification_evidence: EvidenceRef[];
}
export interface Opportunity { queue_context?: { account_name: string | null; package_number: string | null }; followup_priority?: FollowupPriority; id: string; space_id: string; account_id: string; signal_id: string; title: string; owner_id: string; stage: OpportunityStage; next_action: string; deadline: string | null; revision: number; stage_events: { id: string; from_stage: string | null; to_stage: string; reason: string; evidence: EvidenceRef[]; actor_id: string; created_at: string }[]; actions: { id: string; owner_id: string; summary: string; deadline: string | null; opportunity_revision: number; current: boolean }[]; latest_assessment: BusinessAssessment | null; priority?: Priority }
export interface OpportunityCreate { space_id: string; account_id: string; signal_id: string; title: string; owner_id: string; next_action: string; reason: string; deadline?: string; idempotency_key: string }
export type FactKey = "pain_value" | "timing" | "data_ready" | "data_authorized" | "interface_ready" | "capability_fit" | "stakeholder_path" | "qualification" | "multi_step" | "hardware_only";
export interface Finding { value: "yes" | "no" | "unknown"; evidence: EvidenceRef[]; note: string }
export interface AssessmentInput { expected_revision: number; idempotency_key: string; problem: string; value_baseline: string; current_process: string; problem_type: "knowledge" | "automation" | "document" | "analytics" | "migration" | "process"; one_off: boolean; facts: Partial<Record<FactKey, Finding>>; capability_review_id?: string; memory_mode: "none" | "local" | "memmy" | "memos" | "both" }
export interface Priority { lower: number; upper: number; coverage: number; dimensions?: Record<string, { value: string; lower: number; upper: number; reason: string }>; policy_version: string; profile_revision?: number; not_win_probability: true }
export interface BusinessAssessment { private_memory_context?: { status?: string; route?:string; guidance?: string; items?: { id?: string; content: string; display_ttl_ms?:number }[]; provider_status?: Record<string, string> }; id: string; opportunity_id: string; opportunity_revision: number; input: AssessmentInput; result: { facts?: Partial<Record<FactKey, Finding & { evidence_class?: string }>>; problem: string; value_baseline: string; current_process: string; problem_type: string; one_off: boolean; routes: { key: string; label: string; status: "candidate" | "prerequisite" | "baseline"; reason: string }[]; recommended_route: string; discovery_questions: string[]; unknowns: string[]; priority: Priority; memory: Record<string, unknown> }; profile_revision: number; created_at: string; stale: boolean }
export interface TodayWork { as_of?: string; assignments?: WorkAssignment[]; actionable: Opportunity[]; evidence_needed: Opportunity[]; exploration: Opportunity[]; closed: Opportunity[]; policy_version: string }
export interface Assignee { user_id: string; name: string; role: string; persona?: string }
export interface ProcurementDeadline { id: string; kind: string; raw_text: string; at: string | null; status: string; reminder_active: boolean; evidence: EvidenceRef; replaces_deadline_id: string | null }
export interface Procurement { opportunity_id: string; notice_kind: string; project: Record<string, unknown>; buyer: unknown; budget: { value: unknown; status: string }; deadlines: ProcurementDeadline[]; deadline_status: "ended" | "upcoming" | "unknown"; bid_recommendation: string; unknowns: string[]; automatic_submission: false }
export interface DeadlineInput { idempotency_key: string; notice_signal_id: string; kind: "registration" | "question" | "submission" | "opening"; raw_text: string; at?: string; evidence: EvidenceRef; replaces_deadline_id?: string }
export interface BusinessApi {
  assignees(token: string, space: string): Promise<Assignee[]>;
  procurement(token: string, opportunity: string): Promise<Procurement>;
  addDeadline(token: string, opportunity: string, value: DeadlineInput): Promise<Procurement>;
  accounts(token: string, space: string): Promise<BusinessAccount[]>;
  account(token: string, account: string): Promise<BusinessAccount>;
  createAccount(token: string, value: AccountCreate): Promise<BusinessAccount>;
  mergeAccount(token: string, account: string, value: { target_id: string; expected_revision: number; reason: string; idempotency_key: string }): Promise<BusinessAccount | AccountMerge>;
  undoMerge(token: string, merge: string, reason: string): Promise<unknown>;
  opportunities(token: string, space: string): Promise<Opportunity[]>;
  opportunity(token: string, opportunity: string): Promise<Opportunity>;
  createOpportunity(token: string, value: OpportunityCreate): Promise<Opportunity>;
  updateOpportunity(token: string, opportunity: string, value: { expected_revision: number; owner_id?: string; next_action?: string; deadline?: string | null }): Promise<Opportunity>;
  changeStage(token: string, opportunity: string, value: { expected_revision: number; stage: OpportunityStage; reason: string; exit_evidence: EvidenceRef[]; idempotency_key: string }): Promise<Opportunity>;
  assessments(token: string, opportunity: string): Promise<BusinessAssessment[]>;
  assess(token: string, opportunity: string, value: AssessmentInput): Promise<BusinessAssessment>;
  today(token: string, space: string): Promise<TodayWork>;
}
const id = encodeURIComponent;
const body = (method: string, value: unknown) => ({ method, body: JSON.stringify(value) });
export const businessApi: BusinessApi = {
  assignees: (token, space) => commercialRequest(`/api/commercial/spaces/${id(space)}/assignees`, token),
  procurement: (token, key) => commercialRequest(`/api/commercial/opportunities/${id(key)}/procurement`, token),
  addDeadline: (token, key, value) => commercialRequest(`/api/commercial/opportunities/${id(key)}/procurement/deadlines`, token, body("POST", value)),
  accounts: (token, space) => readCommercialPages<BusinessAccount>("/api/commercial/accounts", token, space, 200),
  account: (token, key) => commercialRequest(`/api/commercial/accounts/${id(key)}`, token),
  createAccount: (token, value) => commercialRequest("/api/commercial/accounts", token, body("POST", value)),
  mergeAccount: (token, key, value) => commercialRequest(`/api/commercial/accounts/${id(key)}/merge`, token, body("POST", value)),
  undoMerge: (token, key, reason) => commercialRequest(`/api/commercial/account-merges/${id(key)}/undo`, token, body("POST", { reason })),
  opportunities: (token, space) => readCommercialPages<Opportunity>("/api/commercial/opportunities", token, space, 200),
  opportunity: (token, key) => commercialRequest(`/api/commercial/opportunities/${id(key)}`, token),
  createOpportunity: (token, value) => commercialRequest("/api/commercial/opportunities", token, body("POST", value)),
  updateOpportunity: (token, key, value) => commercialRequest(`/api/commercial/opportunities/${id(key)}`, token, body("PATCH", value)),
  changeStage: (token, key, value) => commercialRequest(`/api/commercial/opportunities/${id(key)}/stage`, token, body("POST", value)),
  assessments: (token, key) => commercialRequest(`/api/commercial/opportunities/${id(key)}/assessments`, token),
  assess: (token, key, value) => commercialRequest(`/api/commercial/opportunities/${id(key)}/assessments`, token, body("POST", value)),
  today: (token, space) => commercialRequest(`/api/commercial/today?space_id=${id(space)}`, token),
};
