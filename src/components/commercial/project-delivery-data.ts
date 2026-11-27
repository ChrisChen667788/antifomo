import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, ProjectRecord } from "@/lib/api/commercial-project";
import { radarApi, AttachmentRevision } from "@/lib/api/commercial-radar";
import { intelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { libraryApi } from "@/lib/api/commercial-library";
import { CommercialApiError } from "@/lib/api/commercial";
export interface Handoff {
  id: string;
  title: string;
  owner_id: string;
  deliverable: string;
  prerequisites: string;
  exclusions: string;
  acceptance_criteria: string;
  audience: string;
  status: string;
  source: Record<string, unknown>;
  source_quote?: string;
  milestone?: string;
  due_at?: string;
}
export interface DeliveryData {
  title: string;
  delivery_owner_id: string;
  status: string;
  items: Handoff[];
  changes: {
    id: string;
    item_id: string;
    field: string;
    old_value: string;
    new_value: string;
    impact: string;
    requester_id?: string;
    reviewer_id?: string;
    reviewed_at?: string;
    review_reason?: string;
    status: string;
  }[];
  freezes: Record<string, { revision: number; status?: string }>;
  acceptance: unknown;
  open_issues: unknown[];
}
export type Delivery = ProjectRecord<DeliveryData>;
export type Poc = ProjectRecord<{
  title: string;
  scope: string;
  status: string;
  author_id?: string;
  owner_id?: string;
  approval?: string;
  sample: string;
  environment: string;
  acceptance: string;
  rollback: string;
  routes: { route: string; decision: string; reason: string }[];
  measurements: {
    metric: string;
    threshold: number | string;
    comparison?: string | null;
    unit: string;
    observed?: number | null;
  }[];
}>;
export type Pack = ProjectRecord<{
  purpose: string;
  delivery_id: string;
  delivery_revision: number;
  open_issues: {
    title: string;
    owner_id: string;
    claimed?: boolean;
    claimed_by?: string;
    status?: string;
  }[];
  rollback: string;
}>;
export interface CommitmentSource {
  value: string;
  title: string;
  ref: Record<string, unknown>;
}
export function makeEvidence(
  source: IntelligenceSignal | undefined,
  span: string,
) {
  const found = source?.spans.find((s) => s.id === span);
  return source && found
    ? {
        signal_id: source.id,
        revision_id: source.revision_id,
        span_id: found.id,
        quote: found.text.slice(0, 2000),
      }
    : undefined;
}
export function allowedAttachments(token: string, id: string) {
  return radarApi.attachments(token, id).catch((e: unknown) => {
    if (
      e instanceof CommercialApiError &&
      e.status === 403 &&
      typeof e.detail === "object" &&
      e.detail !== null &&
      "code" in e.detail &&
      e.detail.code === "source_attachments_not_authorized"
    )
      return { items: [] as AttachmentRevision[] };
    throw e;
  });
}
export async function deliveryContext(
  token: string,
  space: string,
  oid: string,
) {
  const base = projectPath(oid);
  type Bid = ProjectRecord<{
    title: string;
    rows: { id: string; label: string; status: string }[];
    approvals: Record<string, { status: string; revision: number }>;
  }>;
  const [projects, pocs, packs, answers, bids, signals] = await Promise.all([
    commercialRequest<{ items: Delivery[] }>(
      base + "/delivery-projects",
      token,
    ),
    commercialRequest<{ items: Poc[] }>(base + "/pocs", token),
    commercialRequest<{ items: Pack[] }>(base + "/service-packs", token),
    libraryApi.list(token, "knowledge-entries", space, oid, ""),
    commercialRequest<{ items: Bid[] }>(base + "/bids", token),
    intelligenceApi.signals(token, space),
  ]);
  const sources: CommitmentSource[] = answers.items
    .filter((v) => v.usable)
    .map((v) => ({
      value: v.id,
      title: v.data.title + " · 第 " + v.revision + " 版",
      ref: { entry_id: v.id, entry_revision: v.revision },
    }));
  for (const b of bids.items) {
    const revision = b.data.approvals.bid_response;
    if (revision?.status === "frozen")
      for (const row of b.data.rows.filter((r) => r.status === "approved"))
        sources.push({
          value: b.id + "/" + row.id,
          title:
            b.data.title +
            " · " +
            row.label +
            " · 第 " +
            revision.revision +
            " 版",
          ref: {
            bid_id: b.id,
            bid_revision: revision.revision,
            row_id: row.id,
          },
        });
  }
  return {
    projects: projects.items,
    pocs: pocs.items,
    packs: packs.items,
    sources,
    signals,
  };
}
export type DeliveryContext = Awaited<ReturnType<typeof deliveryContext>>;
