import { commercialRequest } from "./commercial";

export const dimensions = {industries: "行业", regions: "地区", capabilities: "能力", qualifications: "硬资格"} as const;
export type Dimension = keyof typeof dimensions;
export type Criteria = Record<Dimension, string[]>;
interface Quote {term: string; quote: string; span_id: string; revision_id: string}
interface Clock {raw_text: string; at: string | null}
export interface RadarInterest extends Criteria {
  id: string; revision: number; name: string; source_ids: string[]; enabled: boolean; unavailable_source_count: number;
  last_refresh: Partial<{new: number; repeated: number; at: string; suppressed_copies: number; matches: number; needs_evidence: number}>;
  matches: {group: string; title: string; state: string; delivered: boolean; suppressed_copies:number; reasons: Record<string, Quote>;
    qualifications: Quote[]; gaps: string[]; url: string; submission: Clock | null }[];
}
interface Metrics {
  late_documents: number; measured_publications: number; unknown_publication_lag: number; median_publication_lag_seconds: number | null;
  runs: number; finished: number; success: number; empty: number; failed: number; pending: number; latency_n: number;
  median_queue_to_finish_seconds: number | null; documents: number; duplicates: number; unknown_document_runs: number;
  manual_requests: number; manual_repeated_revisions: number; last_http_success: string | null;
}
export interface NoticeObligation {
  kind: string; package: string | null; scope?: string; span_id: string; paragraph: number;
  old: string | null; new: string | null; excerpt: string;
}
export interface RadarEvent {
  signal_id?: string; obligations?: NoticeObligation[]; current_lot_requires_review?: boolean;
  revision_id: string; is_current: boolean; title: string; version: number; kind: string; url: string; published_at: string | null;
  project_number: string | null; package_number: string | null; deadlines: Record<string, Clock>;
  missing_attachments: string[]; attachments_authorized: boolean; eligibility: string | null;
  attachment_files: {id:string; filename: string; version:number; sha256:string; changed_fields:string[]; fields:Record<string,string>; page_no:number|null}[];
}
export interface RadarDashboard {
  sources: {id: string; name: string; operator_name: string | null; column_name: string; metrics: Metrics}[];
  groups: {key: string; events: RadarEvent[]}[];
  my_updates: {opportunity_id:string; title:string; group:string; latest_revision_id:string}[];
  subscriptions: RadarInterest[];
}
const path = (space:string) => "/api/commercial/spaces/" + encodeURIComponent(space) + "/radar-operations";
type Write = Criteria & {source_ids: string[]; name: string; enabled: boolean; idempotency_key: string; expected_revision?: number};
const body = (method:string, value:unknown) => ({method, body:JSON.stringify(value)});
export const radarOperations = {
  read: (token:string, space:string) => commercialRequest<RadarDashboard>(path(space), token),
  save: (token:string, space:string, payload:Write, id?:string) => commercialRequest<{id:string;revision:number}>(
    path(space) + "/subscriptions" + (id ? "/" + encodeURIComponent(id) : ""), token, body(id ? "PATCH" : "POST", payload)),
  refresh: (token:string, space:string, id:string, revision:number, key:string) => commercialRequest<{new:number;repeated:number}>(
    path(space) + "/subscriptions/" + encodeURIComponent(id) + "/refresh", token,
    body("POST", {expected_revision:revision, idempotency_key:key})),
};
