import { commercialRequest } from "./commercial";

export type SourceKind = "report" | "action_card" | "focus_reference";
export type SourceRef = { source_kind: SourceKind; source_id: string };
export interface MigrationCandidate extends SourceRef {
  title: string;
  owner_id: string;
  source_digest: string;
  authorized: boolean;
  grant_id?: string | null;
}
export interface MigrationSelection {
  space_id: string;
  items: SourceRef[];
  purpose: "team_enablement";
}
export interface MigrationRow extends SourceRef {
  id?: string;
  status: string;
  title?: string | null;
  source_digest?: string | null;
}
export interface MigrationSnapshot extends MigrationRow {
  owner_id: string;
  snapshot: {
    title: string;
    content?: string | null;
    topic_id?: string;
    report_payload?: unknown;
    action_cards_payload?: unknown;
    metadata?: unknown;
  };
}
export interface MigrationPreview {
  snapshot_digest: string;
  items: MigrationRow[];
  counts: Record<string, number>;
}
export interface BatchSummary {
  id: string;
  status: string;
  created_at?: string;
}
export interface MigrationBatch extends BatchSummary {
  items: MigrationRow[];
}
const root = "/api/commercial/migrations";
const id = encodeURIComponent;
const post = (data: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(data) });
export const migrationApi = {
  candidates: (token: string, space: string, offset = 0) =>
    commercialRequest<{ items: MigrationCandidate[]; total: number }>(
      root + "/candidates?space_id=" + id(space) + "&offset=" + offset,
      token,
    ),
  grant: (token: string, space: string, item: SourceRef) =>
    commercialRequest(
      root + "/grants",
      token,
      post({ space_id: space, ...item, purpose: "team_enablement" }),
    ),
  revoke: (token: string, space: string, grant: string) =>
    commercialRequest(root + "/grants/" + id(grant) + "?space_id=" + id(space), token, {
      method: "DELETE",
    }),
  preview: (token: string, data: MigrationSelection) =>
    commercialRequest<MigrationPreview>(root + "/preview", token, post(data)),
  apply: (
    token: string,
    data: MigrationSelection & { snapshot_digest: string; idempotency_key: string },
  ) => commercialRequest<MigrationBatch>(root + "/apply", token, post(data)),
  batches: (token: string, space: string, offset = 0) =>
    commercialRequest<{ items: BatchSummary[] }>(
      root + "/batches?space_id=" + id(space) + "&offset=" + offset,
      token,
    ),
  original: (token: string, space: string, item: SourceRef) =>
    commercialRequest<MigrationSnapshot>(
      root + "/originals/" + id(item.source_kind) + "/" + id(item.source_id) + "?space_id=" + id(space),
      token,
    ),
  item: (token: string, key: string) =>
    commercialRequest<MigrationSnapshot>(root + "/items/" + id(key), token),
  batch: (token: string, key: string) =>
    commercialRequest<MigrationBatch>(root + "/batches/" + id(key), token),
  withdraw: (token: string, key: string) =>
    commercialRequest<MigrationBatch>(root + "/batches/" + id(key) + "/withdraw", token, post({})),
};
export type MigrationApi = typeof migrationApi;
