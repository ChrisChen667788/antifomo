import { commercialRequest, CommercialRun, readCommercialPages } from "./commercial";

export type SourceKind = "industry" | "company" | "policy" | "procurement";
export type SourceParser = "html" | "rss" | "ccgp" | "ggzy" | "gov_policy" | "hebut" | "tibet_nr" | "shenzhen_hsa";
export type SourceStatus = "draft" | "active" | "paused";
export interface SourceConfig {
  column_name?: string; path_prefixes?: string[]; operator_id?: string | null;
  entry_url: string; kind: SourceKind; parser_key: SourceParser; approved_domains: string[];
  origin_mode?: "registered_column" | "known_link" | "member_submission" | "authorized_push";
  readable_scope?: "body_only" | "body_and_attachments"; collection_method?: "both" | "registered_http" | "authorized_import";
  authorization_ref: string; audience: "space" | "owner"; max_pages: number; max_items: number;
  max_bytes: number; interval_minutes: number;
}
export interface SourceHealth { attempts?: { run_id: string; status: string; error_code: string | null; captured: number; created_at: string }[]; last_status?: string | null; error_code?: string | null; last_success_at?: string | null; next_due_at?: string | null }
export interface IntelligenceSource { id: string; space_id: string; name: string; config: SourceConfig; revision: number; status: SourceStatus; health: SourceHealth; owner_id: string; access_revoked: boolean }
export interface SourceCreate extends SourceConfig { space_id: string; name: string; status: SourceStatus; idempotency_key: string }
export interface Watchlist { id: string; space_id: string; name: string; source_ids: string[]; keywords: string[]; enabled: boolean; revision: number }
export interface WatchlistCreate { space_id: string; name: string; source_ids: string[]; keywords: string[]; enabled: boolean; idempotency_key: string }
export interface SignalEntity { id: string; name: string; identifier_scheme: string | null; identifier_value: string | null; resolution: string }
export interface SignalFact { value: unknown; status: string; span_ids: string[]; raw_text?: string }
export interface IntelligenceSignal { cluster_key?: string; duplicate_signal_ids?: string[]; id: string; space_id: string; source_id: string; canonical_key: string; kind: SourceKind; state: string; revision_id: string; signal_revision_id: string; version: number; title: string; url: string; publisher: string; published_at: string | null; fetched_at: string; notice_kind: string; entity: SignalEntity | null; buyer: SignalEntity | null; project: { number: string | null; package_number: string | null; project_key: string | null }; facts: Record<string, SignalFact>; changed_fields: string[]; unknowns: string[]; source_health: string; verification_status: string; content_sha256: string; parser_version: string; spans: { id: string; revision_id: string; text: string; char_start: number; char_end: number; page_no: number | null }[]; attachments: { url: string; state: string }[] }
export type SignalOutcome = "useful" | "duplicate" | "not_relevant" | "expired" | "research_only" | "handoff" | "needs_evidence";
export interface IntelligenceApi {
  assignees(token: string, space: string): Promise<{ user_id: string; name: string; role: string }[]>;
  signals(token: string, space: string): Promise<IntelligenceSignal[]>;
  signal(token: string, signal: string): Promise<IntelligenceSignal>;
  signalRevisions(token: string, signal: string): Promise<IntelligenceSignal[]>;
  feedback(token: string, signal: string, value: { revision_id: string; outcome: SignalOutcome; reason: string; target_user_id?: string }): Promise<unknown>;
  sources(token: string, space: string): Promise<IntelligenceSource[]>;
  createSource(token: string, value: SourceCreate): Promise<IntelligenceSource>;
  updateSource(token: string, source: string, value: SourceConfig & { expected_revision: number; name: string; status: SourceStatus; access_revoked: boolean }): Promise<IntelligenceSource>;
  health(token: string, source: string): Promise<SourceHealth>;
  fetchSource(token: string, source: string, value: { idempotency_key: string }): Promise<CommercialRun>;
  importSource(token: string, source: string, value: { idempotency_key: string; url: string; title: string; body: string; published_at?: string; native_id?: string; authorization_ref: string }): Promise<{ signals: unknown[]; captured: number }>;
  watchlists(token: string, space: string): Promise<Watchlist[]>;
  createWatchlist(token: string, value: WatchlistCreate): Promise<Watchlist>;
  updateWatchlist(token: string, watchlist: string, value: { expected_revision: number; name: string; source_ids: string[]; keywords: string[]; enabled: boolean }): Promise<Watchlist>;
}
const id = encodeURIComponent;
const body = (method: string, value: unknown) => ({ method, body: JSON.stringify(value) });
export const intelligenceApi: IntelligenceApi = {
  assignees: (token, space) => commercialRequest(`/api/commercial/spaces/${id(space)}/assignees`, token),
  signals: (token, space) => commercialRequest(`/api/intelligence/signals?space_id=${id(space)}`, token),
  signal: (token, key) => commercialRequest(`/api/intelligence/signals/${id(key)}`, token),
  signalRevisions: (token, key) => commercialRequest(`/api/intelligence/signals/${id(key)}/revisions`, token),
  feedback: (token, key, value) => commercialRequest(`/api/intelligence/signals/${id(key)}/feedback`, token, body("POST", value)),
  sources: (token, space) => readCommercialPages<IntelligenceSource>("/api/intelligence/sources", token, space, 100),
  createSource: (token, value) => commercialRequest("/api/intelligence/sources", token, body("POST", value)),
  updateSource: (token, key, value) => commercialRequest(`/api/intelligence/sources/${id(key)}`, token, body("PATCH", value)),
  health: (token, key) => commercialRequest(`/api/intelligence/sources/${id(key)}/health`, token),
  fetchSource: (token, key, value) => commercialRequest(`/api/intelligence/sources/${id(key)}/fetch`, token, body("POST", value)),
  importSource: (token, key, value) => commercialRequest(`/api/intelligence/sources/${id(key)}/imports`, token, body("POST", value)),
  watchlists: (token, space) => commercialRequest(`/api/intelligence/watchlists?space_id=${id(space)}`, token),
  createWatchlist: (token, value) => commercialRequest("/api/intelligence/watchlists", token, body("POST", value)),
  updateWatchlist: (token, key, value) => commercialRequest(`/api/intelligence/watchlists/${id(key)}`, token, body("PATCH", value)),
};
