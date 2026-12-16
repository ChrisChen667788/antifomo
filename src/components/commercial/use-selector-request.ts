"use client";
import { useCallback, useEffect, useRef } from "react";
import type { useCommercialAction } from "./use-commercial-action";

// Requests are scoped to a mounted project/account. Even a transport that
// ignores abort must not restore an earlier choice or raise its auth boundary.
export function useSelectorRequest(
  perform: ReturnType<typeof useCommercialAction>["perform"],
) {
  const current = useRef<AbortController | null>(null);
  const cancel = useCallback(() => {
    current.current?.abort();
    current.current = null;
  }, []);
  useEffect(() => cancel, [cancel]);

  const request = useCallback(
    async <T>(read: (signal: AbortSignal) => Promise<T>) => {
      cancel();
      const active = new AbortController();
      current.current = active;
      const response = await perform(async () => {
        try {
          return await read(active.signal);
        } catch (error) {
          if (!active.signal.aborted) throw error;
        }
      });
      if (active.signal.aborted) return null;
      return response?.value === undefined
        ? undefined
        : { value: response.value };
    },
    [perform, cancel],
  );
  return { request, cancel };
}
