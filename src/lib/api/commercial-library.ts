import { commercialRequest } from "./commercial";
import { projectPath, ProjectRecord, sendJSON } from "./commercial-project";
export type LibraryKind = "knowledge-entries" | "capability-claims";
type Source =
  { migration_item_id: string } | { signal_id: string; revision_id: string; span_id: string; quote: string };
export interface LibraryEntry extends ProjectRecord<{
  title: string;
  body: string;
  scenario: string;
  product_version: string;
  expires_at: string;
  effective_at?: string | null;
  owner_id: string;
  approval: string;
  author_id?: string;
  usage_scope: string;
  subject_name?: string;
  subject_type?: string;
  claim_type?: string;
  limitations?: string;
  verification_step?: string;
  partner_responsibility?: string;
  evidence_type?: string;
  sources: Source[];
}> {
  usable: boolean;
  review_state: string;
}
export type Citation = ProjectRecord<{
  field: string;
  disposition: string;
  entry_id?: string;
  entry_revision?: number;
  reason: string;
  owner_id: string;
  follow_up?: string;
  group?: string;
}> & { source?: LibraryEntry | null };
export interface ProductGap {
  question: string;
  count: number;
  items: {
    citation_id: string;
    revision: number;
    opportunity_id: string;
    owner_id: string;
    follow_up?: string;
  }[];
}
const enc = encodeURIComponent;
const root = (kind: LibraryKind) => "/api/commercial/" + kind;
const query = (space: string, opp: string, keyword = "") =>
  new URLSearchParams({
    space_id: space,
    opportunity_id: opp,
    q: keyword,
    limit: "100",
  }).toString();
export const libraryApi = {
  list: (token: string, kind: LibraryKind, space: string, oid: string, q: string, offset = 0) =>
    commercialRequest<{ items: LibraryEntry[]; total: number }>(
      root(kind) + "?" + query(space, oid, q) + "&offset=" + offset,
      token,
    ),
  reviewQueue: (token: string, space: string, oid: string, offset = 0) =>
    commercialRequest<{ items: LibraryEntry[]; total: number }>(
      "/api/commercial/knowledge-review-queue?" + query(space, oid) + "&offset=" + offset,
      token,
    ),
  read: (token: string, entry: string, revision: number, space: string, oid: string) =>
    commercialRequest<LibraryEntry>(
      root("knowledge-entries") + "/" + enc(entry) + "/revisions/" + revision + "?" + query(space, oid),
      token,
    ),
  versions: (token: string, entry: string, space: string, oid: string) =>
    commercialRequest<{ items: LibraryEntry[] }>(
      "/api/commercial/knowledge-entries/" + enc(entry) + "/revisions?" + query(space, oid),
      token,
    ),
  create: (token: string, kind: LibraryKind, entry: string | undefined, data: unknown) =>
    commercialRequest<LibraryEntry>(
      entry ? "/api/commercial/knowledge-entries/" + enc(entry) + "/revisions" : root(kind),
      token,
      sendJSON(data),
    ),
  review: (token: string, entry: string, data: unknown) =>
    commercialRequest<LibraryEntry>(
      "/api/commercial/knowledge-entries/" + enc(entry) + "/review",
      token,
      sendJSON(data),
    ),
  citations: (token: string, oid: string) =>
    commercialRequest<{ items: Citation[] }>(projectPath(oid) + "/citations", token),
  cite: (token: string, oid: string, data: unknown) =>
    commercialRequest<Citation>(projectPath(oid) + "/citations", token, sendJSON(data)),
  reviseCitation: (token: string, oid: string, id: string, data: unknown) =>
    commercialRequest<Citation>(
      projectPath(oid) + "/citations/" + enc(id) + "/revisions",
      token,
      sendJSON(data),
    ),
  gaps: (token: string, space: string) =>
    commercialRequest<{ items: ProductGap[] }>("/api/commercial/product-gaps?space_id=" + enc(space), token),
  reviewGap: (token: string, oid: string, id: string, data: unknown) =>
    commercialRequest<Citation>(
      projectPath(oid) + "/citations/" + enc(id) + "/review",
      token,
      sendJSON(data),
    ),
};
