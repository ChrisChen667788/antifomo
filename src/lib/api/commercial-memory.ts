import { commercialRequest, CommercialReview } from "./commercial";
export interface MemoryRef { resource_type: "evidence"; resource_id: string; revision: number; content_digest: string }
export interface MemoryRecord { id: string; space_id: string; owner_user_id: string; audience: "personal" | "project"; destination: "local" | "memmy" | "memos"; kind: string; content: string; source_refs: MemoryRef[]; content_digest: string; revision: number; status: string; review_ref: string | null; expires_at: string | null }
export interface MemoryReceipt { memory_id?: string; cross_store_absence_verified?: boolean; status: string; provider?: string; remote_id_count: number; last_error_code?: string | null; retrieval_readiness: string }
export interface MemoryConfig { configured_providers: string[]; external_calls_default: boolean; local_source_guard_configured: boolean }
export interface RecallResult { items: { id: string; content: string; kind: string; audience: string; source_refs: MemoryRef[]; retrieval_mode: string; lexical_overlap: number }[]; provider_status: Record<string, string>; evidence_class: string }
export interface MemoryCandidate { idempotency_key: string; audience: MemoryRecord["audience"]; destination: MemoryRecord["destination"]; kind: "preference" | "working_context" | "lesson" | "procedure"; content: string; source_refs: MemoryRef[]; expires_at?: string }
export interface MemoryApi {
  list(token: string, space: string, offset?:number): Promise<{ items: MemoryRecord[]; limit: number; next_offset?:number|null }>;
  configuration(token: string, space: string): Promise<MemoryConfig>;
  create(token: string, space: string, value: MemoryCandidate): Promise<MemoryRecord>;
  requestReview(token: string, space: string, memory: string): Promise<CommercialReview>;
  approve(token: string, space: string, memory: string, value: { review_id: string; expected_digest: string; expected_revision: number }): Promise<MemoryRecord>;
  recall(token: string, space: string, value: { query: string; limit: number; use_providers: boolean }): Promise<RecallResult>;
  revokedProjections(token: string, space: string, offset: number): Promise<{items: MemoryReceipt[]; next_offset: number | null}>;
  reconcileAbsent(token: string, space: string, memory: string, ref: string): Promise<MemoryReceipt>;
  receipt(token: string, space: string, memory: string): Promise<MemoryReceipt>;
  publish(token: string, space: string, memory: string): Promise<MemoryReceipt>;
  revoke(token: string, space: string, memory: string, reason: string): Promise<unknown>;
  deleteProjection(token: string, space: string, memory: string): Promise<MemoryReceipt>;
  feedback(token: string, space: string, memory: string, value: { outcome: "useful" | "irrelevant" | "outdated" | "contradicted"; task_ref: string }): Promise<unknown>;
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
