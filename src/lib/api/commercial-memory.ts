import { commercialRequest, CommercialReview } from "./commercial";
export interface MemoryRef { resource_type: "evidence"; resource_id: string; revision: number; content_digest: string }
export interface SkillFields {
  role: string; applies: string; stop: string; steps: string; handoff: string;
  question?: string; counterexample?: string; alternative?: string; verify?: string;
}
export interface MemoryDisplay {
  display_ttl_ms?: number;
  skill_fields?: SkillFields | null;
  review_hold?: "promise_conflict" | null;
}
export interface MemoryRecord extends MemoryDisplay { id: string; space_id: string; owner_user_id: string; audience: "personal" | "project"; destination: "local" | "memmy" | "memos"; kind: string; content: string; source_refs: MemoryRef[]; content_digest: string; revision: number; status: string; review_ref: string | null; expires_at: string | null }
export interface MemoryReceipt { memory_id?: string; cross_store_absence_verified?: boolean; status: string; provider?: string; remote_id_count: number; last_error_code?: string | null; retrieval_readiness: string }
export interface MemoryConfig { configured_providers: string[]; external_calls_default: boolean; local_source_guard_configured: boolean }
export interface ExperienceReview {
  can_accept?: boolean; review_id: string; draft_digest: string; record: MemoryRecord;
  sources: (MemoryRef & { title: string; url: string })[];
}
export interface ExperienceGuide {
  scene: "budget" | "metric" | "demo" | "clock";
  title: string;
  question: string;
  stop: string;
  source: string;
  prompt: string;
}
export type MethodMode = "baseline" | "task" | "hybrid";
export interface MethodEvidence {
  topic: string;
  section: string;
  question: string;
  tokens: string[];
  markers?: string[];
  role_match?: "same" | "cross" | "unknown";
}
export interface MethodChoice { focus:string; context:string }
export interface MethodOption { choice:MethodChoice;title:string;limit:string }
export interface RecallResult { method_mode?: MethodMode; method_options?:MethodOption[]; method_selected?:MethodOption|null; source_guide?: ExperienceGuide | null; lookup_id?:string; route?:string; reason?:string; semantic_status?:string | null;
  index_watermark?:string | null; clarify_key?:string | null; choice?: "matched" | "clarify" | "source_required" | "no_match"; guidance?: string; items: (MemoryDisplay & { method_evidence?: MethodEvidence | null; content_digest?: string; revision?: number; id: string; content: string; kind: string; audience: string; source_refs: MemoryRef[]; retrieval_mode: string; lexical_overlap: number })[]; provider_status: Record<string, string>; evidence_class: string }
export interface MemoryCandidate { idempotency_key: string; audience: MemoryRecord["audience"]; destination: MemoryRecord["destination"]; kind: "preference" | "working_context" | "lesson" | "procedure"; content: string; source_refs: MemoryRef[]; expires_at?: string }
export type SkillVote = "useful" | "irrelevant" | "outdated" | "contradicted";
export interface SkillEvent {
  event_id: string; memory_id: string; card_revision: number; actor_id: string;
  task_ref: string; position: number; kind: string;
}
export interface FieldReceipt extends SkillEvent {
  target_kind: string; field: string; target: string; revision: number; current_revision: number;
  edited: boolean; needs_review: boolean; record_id: string;
}
export interface SkillLedger {
  funnel?: {queries:number;candidates:number;first_adopted:number;opened:number;adopted:number;missing_query:number;abandoned:number};
  viewer_id: string; references: FieldReceipt[];
  votes: (SkillEvent & { outcome: SkillVote; reason: string })[];
  counts: { adopted_tasks: number; votes: number; handover: number; pending: number };
}
export interface MemoryApi {
  uses?(token: string): Promise<SkillLedger>;
  reviewUse?(token: string, value: {action: "review" | "verify" | "replace" | "remove";
    event_id: string; prev_event_id: string; expected_revision: number;
    skill_ref?: { memory_id: string; content_digest: string; card_revision: number };
  }): Promise<unknown>;
  readonly requireLease?: boolean;
  readonly projectId?: string;
  list(token: string, space: string, offset?:number): Promise<{ items: MemoryRecord[]; limit: number; next_offset?:number|null }>;
  configuration(token: string, space: string): Promise<MemoryConfig>;
  create(token: string, space: string, value: MemoryCandidate): Promise<MemoryRecord>;
  requestReview(token: string, space: string, memory: string): Promise<CommercialReview>;
  approve(token: string, space: string, memory: string, value: { review_id: string; expected_digest: string; expected_revision: number }): Promise<MemoryRecord>;
  recall(token: string, space: string, value: { query: string; method_mode?: MethodMode; method_choice?:MethodChoice; task_ref?:string; supplement_local?:boolean; clarify_answer?:"acceptance"|"submission"; limit: number; use_providers: boolean }): Promise<RecallResult>;
  revokedProjections(token: string, space: string, offset: number): Promise<{items: MemoryReceipt[]; next_offset: number | null}>;
  reconcileAbsent(token: string, space: string, memory: string, ref: string): Promise<MemoryReceipt>;
  receipt(token: string, space: string, memory: string): Promise<MemoryReceipt>;
  publish(token: string, space: string, memory: string): Promise<MemoryReceipt>;
  revoke(token: string, space: string, memory: string, reason: string): Promise<unknown>;
  deleteProjection(token: string, space: string, memory: string): Promise<MemoryReceipt>;
  feedback(token: string, space: string, memory: string, value: { outcome: SkillVote; task_ref: string;
    event_id?: string; prev_event_id?: string; reason?: string; content_digest?: string;
    card_revision?: number; reference_id?: string; handover_to?: string; stop_reason?: string }): Promise<unknown>;
}
const id = encodeURIComponent;
const base = (space: string) => `/api/commercial/spaces/${id(space)}/memories`;
const body = (value: unknown) => ({ method: "POST", body: JSON.stringify(value) });
export function scopedMemoryApi(project?:string):MemoryApi {
  function request<T>(path:string,token:string,init?:RequestInit):Promise<T> {
    const target=project?path+(path.includes("?")?"&":"?")+"project_id="+encodeURIComponent(project):path;
    return commercialRequest<T>(target,token,init);
  }
  return {
  requireLease: true, projectId: project,
  uses: project ? token => commercialRequest<SkillLedger>(`/api/commercial/opportunities/${id(project)}/skill-uses`, token) : undefined,
  reviewUse: project ? (token, value) => commercialRequest(`/api/commercial/opportunities/${id(project)}/skill-uses`, token, body(value)) : undefined,
  list: (token, space, offset) => request(offset===undefined?base(space):base(space)+"?offset="+offset, token),
  configuration: (token, space) => request(`${base(space)}/configuration`, token),
  create: (token, space, value) => request(`${base(space)}/candidates`, token, body(value)),
  requestReview: (token, space, key) => request(`${base(space)}/${id(key)}/review`, token, { method: "POST" }),
  approve: (token, space, key, value) => request(`${base(space)}/${id(key)}/approve`, token, body(value)),
  recall: (token, space, value) => request(`${base(space)}/recall`, token, body(value)),
  revokedProjections: (token, space, offset) => request(base(space) + "/revoked-projections?offset=" + offset, token),
  reconcileAbsent: (token, space, key, ref) => request(base(space) + "/" + id(key) + "/reconcile", token, body({reconciliation_ref: ref, confirmed_absent: true})),
  receipt: (token, space, key) => request(`${base(space)}/${id(key)}/receipt`, token),
  publish: (token, space, key) => request(`${base(space)}/${id(key)}/publish`, token, { method: "POST" }),
  revoke: (token, space, key, reason) => request(`${base(space)}/${id(key)}/revoke`, token, body({ reason })),
  deleteProjection: (token, space, key) => request(`${base(space)}/${id(key)}/delete-projection`, token, { method: "POST" }),
  feedback: (token, space, key, value) => request(`${base(space)}/${id(key)}/feedback`, token, body(value)),
};
}
export const memoryApi = scopedMemoryApi();
