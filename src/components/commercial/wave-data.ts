"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import type { ReviewProps } from "./wave-lab";

export function useReview<T>(
  { opportunity, token, onExpired, onForbidden, language }: ReviewProps,
  path: string,
  initial = true,
) {
  const [value, setValue] = useState<T>();
  const [failure, setFailure] = useState(0);
  const [busy, setBusy] = useState(initial);
  const current = useRef<AbortController | null>(null);
  const callbacks = useRef({ onExpired, onForbidden });
  useEffect(() => {
    callbacks.current = { onExpired, onForbidden };
  }, [onExpired, onForbidden]);
  const request = useCallback(
    async (body?: unknown) => {
      current.current?.abort();
      const controller = new AbortController();
      current.current = controller;
      setFailure(0);
      setBusy(true);
      try {
        const data = await commercialRequest<T>(
          "/api/commercial/opportunities/" +
            encodeURIComponent(opportunity.id) +
            "/review-lab/" +
            path,
          token,
          {
            method: body === undefined ? "GET" : "POST",
            body: body === undefined ? undefined : JSON.stringify(body),
            signal: controller.signal,
          },
        );
        if (!controller.signal.aborted) {
          setValue(data);
          return data;
        }
      } catch (e) {
        if (controller.signal.aborted) return;
        const status = e instanceof CommercialApiError ? e.status : 500;
        if (status === 401) callbacks.current.onExpired();
        if (
          status === 403 &&
          e instanceof CommercialApiError &&
          e.code === "source_access_denied"
        )
          callbacks.current.onForbidden("source");
        if (![422, 409].includes(status)) setValue(undefined);
        setFailure(status);
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    },
    [opportunity.id, token, path],
  );
  useEffect(() => {
    let ok = true;
    if (initial)
      void Promise.resolve().then(() => {
        if (ok) void request();
      });
    return () => {
      ok = false;
      current.current?.abort();
    };
  }, [request, initial]);
  const msg = language === "en";
  const error =
    failure === 409
      ? msg
        ? "The record or review requirements changed. Reload and check the inputs."
        : "记录版本或办理条件已变化。请刷新后核对，原输入仍保留。"
      : failure === 401 || failure === 403 || failure === 404
        ? msg
          ? "Access changed or this item is unavailable."
          : "当前内容不可用，请核对身份和项目权限。"
        : failure === 422
          ? msg
            ? "Check the input and required evidence."
            : "请核对输入、必填依据与时间范围。"
          : failure
            ? msg
              ? "Request failed. Check the connection before retrying."
              : "请求失败，请检查连接后重试。"
            : "";
  return { value, request, busy, error, failure };
}
export function cents(raw: string) {
  if (!/^(0|[1-9]\d{0,11})(\.\d{1,2})?$/.test(raw)) return null;
  const [a, b = ""] = raw.split(".");
  return Number(a) * 100 + Number(b.padEnd(2, "0"));
}
export function localInstant(value: string) {
  if (!value) return "";
  const dt = new Date(value);
  if (!Number.isFinite(dt.getTime())) return "";
  return dt.toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
