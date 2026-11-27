"use client";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { commercialRequest } from "@/lib/api/commercial";
import {
  useCommercialAction,
  type AuthBoundary,
} from "./use-commercial-action";

export function Disclosure({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="cu-project-card my-3 p-4"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary className="cursor-pointer font-semibold">{title}</summary>
      {open && <div className="grid gap-3 py-3">{children}</div>}
    </details>
  );
}

export function useAuthorizedRead<T>(
  path: string,
  token: string,
  auth: AuthBoundary,
  draftBasis?: (value: T) => string,
) {
  const { perform, busy, error } = useCommercialAction(auth);
  const serial = useRef<symbol | null>(null);
  const [response, setResponse] = useState<{
    path: string;
    token: string;
    value: T | null;
    basis: string | null;
  } | null>(null);
  // Keep only the basis of the last authorized form while a fresh read is pending.
  // Mounted editors hide all controls until their sources have been checked again.
  const conceal = useCallback(() => {
    setResponse((old) => (old?.value ? { ...old, value: null } : old));
  }, []);
  const reload = useCallback(
    async (discardDraft = false) => {
      const turn = Symbol();
      serial.current = turn;
      if (discardDraft) setResponse(null);
      else conceal();
      if (document.hidden) return;
      const result = await perform(() => commercialRequest<T>(path, token));
      if (turn === serial.current && !document.hidden) {
        setResponse(
          result
            ? {
                path,
                token,
                value: result.value,
                basis: draftBasis?.(result.value) ?? null,
              }
            : null,
        );
      }
    },
    [path, token, perform, conceal, draftBasis],
  );
  useEffect(() => {
    let alive = true;
    const visible = () => {
      if (document.hidden) {
        serial.current = null;
        conceal();
      } else void reload();
    };
    void Promise.resolve().then(() => {
      if (alive) void reload();
    });
    window.addEventListener("focus", visible);
    document.addEventListener("visibilitychange", visible);
    return () => {
      alive = false;
      serial.current = null;
      window.removeEventListener("focus", visible);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [reload, conceal]);
  const current =
    response?.path === path && response.token === token ? response : null;
  return {
    data: current?.value ?? null,
    basis: current?.basis ?? null,
    reload,
    perform,
    busy,
    error,
  };
}
export function post<T>(path: string, token: string, body: object) {
  return commercialRequest<T>(path, token, {
    method: "POST",
    body: JSON.stringify(body),
  });
}
