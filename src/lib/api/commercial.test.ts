import { afterEach, describe, expect, it, vi } from "vitest";
import { commercialApi } from "./commercial";

afterEach(() => { vi.unstubAllGlobals(); });
describe("commercial API boundary", () => {
  it("uses only the configured API origin and never the localStorage override", async () => {
    const storage = { getItem: vi.fn().mockReturnValue("https://untrusted.example"), setItem: vi.fn() };
    vi.stubGlobal("localStorage", storage);
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ user_id: "u", spaces: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    await commercialApi.me("memory-only-token");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).not.toContain("untrusted.example");
    expect(url).toMatch(/\/api\/me$/);
    expect(init.headers.Authorization).toBe("Bearer memory-only-token");
    expect(init.cache).toBe("no-store");
    expect(init.credentials).toBe("omit");
    expect(init.redirect).toBe("error");
    expect(storage.getItem).not.toHaveBeenCalled();
    expect(storage.setItem).not.toHaveBeenCalled();
  });
  it("keeps an HTTP failure distinct from a successful empty response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 403, json: async () => ({ detail: "Space access denied" }) }));
    await expect(commercialApi.drafts("t", "space")).rejects.toMatchObject({ status: 403, name: "CommercialApiError" });
  });
  it("sends revision and digest for review decisions and supports no-content logout", async () => {
    const mock = vi.fn().mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ effective: true }) }).mockResolvedValueOnce({ ok: true, status: 204 });
    vi.stubGlobal("fetch", mock);
    const decision = { expected_revision: 2, expected_digest: "a".repeat(64), decision: "approved" as const, reason: "核对完成" };
    await commercialApi.decideReview("t", "review-id", decision);
    expect(JSON.parse(mock.mock.calls[0][1].body)).toEqual(decision);
    await expect(commercialApi.logout("t")).resolves.toBeUndefined();
  });
});
