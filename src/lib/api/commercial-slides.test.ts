import { afterEach, expect, it, vi } from "vitest";

const base =
  "/api/commercial/opportunities/11111111-1111-4111-8111-111111111111/review-lab/slides";
const headers = {
  "X-Slides-Api-Key": "synthetic-example",
  Authorization: "untrusted",
  "X-Unknown": "untrusted",
};
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.resetModules();
});
it.each(["probe", "plan"])(
  "binds the ephemeral key to the authenticated slides %s POST",
  async (action) => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://team.example.org");
    const call = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", call);
    const { commercialResponse } = await import("./commercial");
    await commercialResponse(base + "/" + action, "project-session", {
      method: "POST",
      headers,
    });
    expect(call).toHaveBeenCalledWith(
      "https://team.example.org" + base + "/" + action,
      expect.objectContaining({
        redirect: "error",
        cache: "no-store",
        credentials: "omit",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer project-session",
          "X-Slides-Api-Key": "synthetic-example",
        },
      }),
    );
    await commercialResponse(base, "project-session");
    expect(call.mock.calls[1][1].headers).not.toHaveProperty(
      "X-Slides-Api-Key",
    );
  },
);
it.each([
  ["http://localhost:8000", "/export", "POST", "session"],
  ["http://127.0.0.1:8000", "/plan?draft", "POST", "session"],
  ["http://team.example.org", "/probe", "POST", "session"],
  ["https://team.example.org", "/plan", "GET", "session"],
  ["https://team.example.org", "/probe", "POST", ""],
])(
  "does not forward a provider key over %s to %s (%s)",
  async (origin, suffix, method, token) => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", origin);
    const call = vi.fn();
    vi.stubGlobal("fetch", call);
    const { commercialResponse } = await import("./commercial");
    await expect(
      commercialResponse(base + suffix, token, { method, headers }),
    ).rejects.toMatchObject({ status: 400 });
    expect(call).not.toHaveBeenCalled();
  },
);
