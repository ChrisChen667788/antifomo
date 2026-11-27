import { afterEach, expect, it, vi } from "vitest";
import { businessApi } from "./commercial-business";

afterEach(() => vi.unstubAllGlobals());

it.each(["accounts", "opportunities"] as const)("reads all visible %s across a full page", async (resource) => {
  const first = Array.from({ length: 200 }, (_, i) => ({ id: String(i) }));
  const last = [{ id: "oldest" }];
  const response = (data: { id: string }[]) => ({ ok: true, status: 200, json: async () => data });
  const fetchMock = vi.fn().mockResolvedValueOnce(response(first)).mockResolvedValueOnce(response(last));
  vi.stubGlobal("fetch", fetchMock);
  expect(await businessApi[resource]("token", "space")).toEqual([...first, ...last]);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(fetchMock.mock.calls[1][0]).toMatch(new RegExp(`/${resource}\\?space_id=space&limit=200&after=199$`));
});
