"use client";
import { useRef, type ReactNode } from "react";
import { CommercialApiError } from "@/lib/api/commercial";
import { post } from "./r8-radar-ui";
import type { IntelligenceProps } from "./source-panels";
import { useCommercialAction } from "./use-commercial-action";

export type Translate = (cn: string, en: string) => string;
export type Panel = IntelligenceProps & { t: Translate };
export function useRadar(props: Panel) {
  const { perform, busy, error, setError } = useCommercialAction(props);
  const reason = useRef(0);
  const lock = useRef(false);
  const { t } = props;
  async function run<T>(
    action: string,
    params: object,
    show: (data: T) => void,
    clear: () => void,
  ) {
    if (lock.current) return;
    lock.current = true;
    const path =
      "/api/commercial/spaces/" +
      encodeURIComponent(props.space.space_id) +
      "/review-lab/radar";
    reason.current = 0;
    const result = await perform(async () => {
      try {
        return await post<T>(path, props.token, { action, params });
      } catch (err) {
        if (err instanceof CommercialApiError) reason.current = err.status;
        throw err;
      }
    });
    lock.current = false;
    if (result && !document.hidden) show(result.value);
    else {
      clear();
      if (reason.current === 429)
        setError(
          t(
            "来源限频，请稍候再试。",
            "Source is rate limited. Wait before retrying.",
          ),
        );
      else if (reason.current === 409)
        setError(
          t(
            "当前版本或复核条件已变化，请刷新后核对。",
            "The record or review conditions changed. Refresh and check again.",
          ),
        );
      else if (reason.current === 422)
        setError(
          t(
            "请核对输入范围、来源授权与文件内容。",
            "Check input limits, source scope and file contents.",
          ),
        );
      else
        setError(
          t(
            "操作未完成，请检查权限和网络后重新读取。",
            "Unable to continue. Check access and connection, then reload.",
          ),
        );
    }
  }
  return { run, busy, error, setError };
}
export function Pending({
  busy,
  error,
  t,
  children,
}: {
  busy: boolean;
  error: string;
  t: Translate;
  children: ReactNode;
}) {
  return (
    <>
      <fieldset className="grid min-w-0 gap-3" disabled={busy} aria-busy={busy}>
        {children}
      </fieldset>
      {busy && <p role="status">{t("核对中…", "Checking…")}</p>}
      {error && <p role="alert">{error}</p>}
    </>
  );
}
