import { afterEach, describe, expect, it, vi } from "vitest";
import { createPreviewApis } from "./preview-fixtures";

afterEach(() => vi.unstubAllGlobals());

describe("isolated commercial preview", () => {
  it("reads every surface and refuses external actions without any network", async () => {
    const network = vi.fn(() => { throw new Error("Preview must never request a real service"); });
    vi.stubGlobal("fetch", network);
    const preview = createPreviewApis();
    const token = preview.initialSession.token;
    const space = preview.initialSession.me.spaces[0].space_id;
    const signals = await preview.intelligenceApi.signals(token, space);
    const opportunities = await preview.businessApi.opportunities(token, space);
    const results = await Promise.all([
      preview.api.profile(token, space), preview.api.drafts(token, space), preview.api.reviews(token, space),
      preview.api.members(token, space), preview.api.runs(token, space),
      preview.intelligenceApi.sources(token, space), preview.intelligenceApi.watchlists(token, space),
      preview.businessApi.accounts(token, space), preview.businessApi.procurement(token, opportunities[2].id),
      preview.memoryApi.list(token, space), preview.memoryApi.configuration(token, space),
    ]);
    expect(results).toHaveLength(11);
    expect(signals.every((signal) => new URL(signal.url).hostname === "example.invalid")).toBe(true);
    await expect(preview.intelligenceApi.fetchSource(token, signals[0].source_id, { idempotency_key: "preview" })).rejects.toMatchObject({ detail: { code: "preview_external_action_disabled" } });
    await expect(preview.memoryApi.publish(token, space, "example-memory-1")).rejects.toMatchObject({ detail: { code: "preview_external_action_disabled" } });
    expect(network).not.toHaveBeenCalled();
  });

  it("uses unique opportunity counts and never treats exploration or stale priorities as new validated opportunities", async () => {
    const preview = createPreviewApis();
    const today = await preview.businessApi.today(preview.initialSession.token, preview.initialSession.me.spaces[0].space_id);
    expect(today.actionable).toHaveLength(2);
    expect(today.evidence_needed).toHaveLength(2);
    expect(today.closed).toHaveLength(1);
    expect(today.exploration.every((item) => today.evidence_needed.some((candidate) => candidate.id === item.id))).toBe(true);
    expect(today.exploration[0].latest_assessment?.stale).toBe(true);
    expect(today.exploration[0].priority).toBeUndefined();
  });

  it("keeps changes local, invalidates old reviews and removes revoked experience from recall", async () => {
    const preview = createPreviewApis();
    const token = preview.initialSession.token;
    const space = preview.initialSession.me.spaces[0].space_id;
    const drafts = await preview.api.drafts(token, space);
    const draft = drafts[0];
    // Returned objects must not mutate adapter-owned state accidentally.
    draft.title = "client-side scratch text";
    expect((await preview.api.draft(token, draft.id)).title).not.toBe(draft.title);
    await preview.api.decideReview(token, "example-review-1", { expected_revision: draft.revision, expected_digest: draft.content_digest, decision: "approved", reason: "Synthetic internal preview acceptance" });
    expect((await preview.api.reviews(token, space))[0].effective).toBe(true);
    await preview.api.updateDraft(token, draft.id, { expected_revision: draft.revision, content: { business_question: "合成的新版本问题" } });
    expect((await preview.api.reviews(token, space))[0]).toMatchObject({ status: "stale", effective: false });
    const before = await preview.memoryApi.recall(token, space, { query: "质量", limit: 8, use_providers: false });
    expect(before.items).toHaveLength(1);
    await preview.memoryApi.revoke(token, space, before.items[0].id, "Synthetic revocation");
    expect((await preview.memoryApi.recall(token, space, { query: "质量", limit: 8, use_providers: false })).items).toHaveLength(0);
    const fresh = createPreviewApis();
    expect((await fresh.api.draft(fresh.initialSession.token, draft.id)).revision).toBe(2);
    expect((await fresh.memoryApi.recall(token, space, { query: "质量", limit: 8, use_providers: false })).items).toHaveLength(1);
  });
});
