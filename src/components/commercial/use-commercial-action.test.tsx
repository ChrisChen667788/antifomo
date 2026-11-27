import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { CommercialApiError } from "@/lib/api/commercial";
import { useCommercialAction } from "./use-commercial-action";

it("keeps controls busy until both the initial read and the overlapping refresh finish", async () => {
  const boundary = { onExpired: vi.fn(), onForbidden: vi.fn() };
  const { result, unmount } = renderHook(() => useCommercialAction(boundary));
  let finishRead!: () => void;
  let finishRefresh!: () => void;
  const initialRead = new Promise<void>((resolve) => { finishRead = resolve; });
  const refresh = new Promise<void>((resolve) => { finishRefresh = resolve; });
  act(() => {
    void result.current.perform(() => initialRead);
    void result.current.perform(() => refresh);
  });
  expect(result.current.busy).toBe(true);
  await act(async () => { finishRead(); });
  expect(result.current.busy).toBe(true);
  await act(async () => { finishRefresh(); });
  expect(result.current.busy).toBe(false);
  unmount();
});

it("keeps an attachment refusal inside the affected panel and blocks the workspace for an unknown refusal", async () => {
  const boundary = { onExpired: vi.fn(), onForbidden: vi.fn() };
  const { result, unmount } = renderHook(() => useCommercialAction(boundary));
  await act(() => result.current.perform(() => Promise.reject(
    new CommercialApiError(403, { code: "commercial_service_pack_source_revoked" }),
  )).then(() => {}));
  expect(result.current.error).toContain("附件阅读权限");
  expect(boundary.onForbidden).not.toHaveBeenCalled();
  await act(() => result.current.perform(() => Promise.reject(new CommercialApiError(403, {code:"source_access_denied"}))).then(() => {}));
  expect(boundary.onForbidden).toHaveBeenCalledWith("source");
  boundary.onForbidden.mockClear();
  await act(() => result.current.perform(() => Promise.reject(new CommercialApiError(403, "denied"))).then(() => {}));
  expect(boundary.onForbidden).toHaveBeenCalledOnce();
  unmount();
});
