"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { CommercialApiError, commercialErrorMessage } from "@/lib/api/commercial";

export interface AuthBoundary { onExpired: () => void; onForbidden: (scope?: "source") => void }
export function useCommercialAction({ onExpired, onForbidden }: AuthBoundary) {
  const mounted = useRef(true);
  const pending = useRef(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const perform = useCallback(async <T,>(action: () => Promise<T>): Promise<{ value: T } | undefined> => {
    pending.current += 1;
    setBusy(true); setError(""); setMessage("");
    try {
      const value = await action();
      return mounted.current ? { value } : undefined;
    } catch (failure) {
      if (!mounted.current) return;
      setError(commercialErrorMessage(failure));
      if (failure instanceof CommercialApiError && failure.status === 401) onExpired();
      if (failure instanceof CommercialApiError && failure.status === 403) {
        if (failure.code === "source_access_denied") onForbidden("source");
        else if (failure.code !== "commercial_legacy_route_disabled" && failure.code !== "commercial_service_pack_source_revoked") onForbidden();
      }
      return;
    } finally {
      pending.current -= 1;
      if (mounted.current && pending.current === 0) setBusy(false);
    }
  }, [onExpired, onForbidden]);
  return { perform, busy, error, message, setMessage, setError };
}

export function useIdempotency() {
  const previous = useRef<{ signature: string; key: string } | null>(null);
  return (value: unknown) => {
    const signature = JSON.stringify(value);
    if (previous.current?.signature !== signature) previous.current = { signature, key: crypto.randomUUID() };
    return previous.current.key;
  };
}
