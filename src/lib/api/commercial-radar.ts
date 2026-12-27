import { commercialRequest } from "./commercial";

export type InboxView = "all" | "mine" | "due" | "stopped";
export type Disposition = "assigned" | "research_only" | "needs_evidence" | "linked" | "stopped";
export interface InboxRow {
  signal_id: string;
  title: string;
  source_id: string;
  revision_id: string;
  status: string;
  owner_id: string | null;
  opportunity_id: string | null;
  due_at: string | null;
  notice_submission_at?: string | null;
  notice_closed?: boolean;
  revision: number;
  reason: string | null;
}
export interface Triage {
  expected_revision: number;
  idempotency_key: string;
  status: Disposition;
  owner_id?: string;
  opportunity_id?: string;
  due_at?: string;
  reason: string;
}
export interface AttachmentRevision {
  id: string;
  version: number;
  sha256: string;
  text?: string;
  url: string;
  filename: string;
  page_no: number | null;
  parse_status: string;
  review_reason?: string | null;
  table_rows?: {table: string; row: number; lot: string; quote: string}[];
  revision_id: string;
  changed_fields: string[];
}
export interface AttachmentUpload {
  revision_id: string;
  url: string;
  filename: string;
  content_base64: string;
  page_no?: number;
  expected_version: number;
  changed_fields: string[];
}
export interface DuplicateCandidate {
  other_signal_id: string;
  title: string;
  score: number;
  reason: string;
  status: "candidate" | "merged" | "separate";
  version: number;
}
const id = encodeURIComponent;
const post = (value: unknown) => ({ method: "POST", body: JSON.stringify(value) });
const signal = (key: string) => "/api/intelligence/signals/" + id(key);
export const radarApi = {
  inbox: (token: string, space: string, view: InboxView) =>
    commercialRequest<{ items: InboxRow[] }>(
      "/api/commercial/signal-inbox?space_id=" + id(space) + "&view=" + view,
      token,
    ),
  triage: (token: string, key: string, data: Triage) =>
    commercialRequest<InboxRow>(
      "/api/commercial/signal-inbox/" + id(key) + "/triage",
      token,
      post(data),
    ),
  attachments: (token: string, key: string) =>
    commercialRequest<{ items: AttachmentRevision[]; attachments_authorized?: boolean }>(signal(key) + "/attachments", token),
  upload: (token: string, key: string, data: AttachmentUpload) =>
    commercialRequest<AttachmentRevision>(signal(key) + "/attachments", token, post(data)),
  content: (token: string, key: string) =>
    commercialRequest<AttachmentRevision & { content_base64: string }>(
      "/api/intelligence/attachments/" + id(key),
      token,
    ),
  duplicates: (token: string, key: string) =>
    commercialRequest<{ items: DuplicateCandidate[] }>(signal(key) + "/duplicates", token),
  decide: (
    token: string,
    key: string,
    data: {
      other_signal_id: string;
      decision: "merged" | "separate";
      reason: string;
      expected_version: number;
    },
  ) => commercialRequest(signal(key) + "/duplicates", token, post(data)),
};
export type RadarApi = typeof radarApi;
