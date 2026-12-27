import { useEffect, useRef, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { sendJSON, projectPath } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";

export type Props = ProjectProps & { language?: "zh" | "en" };
export type Copy = (zh: string, en: string) => string;
export type Response<T> = {
  lot: string | null;
  stamp: string;
  action: string;
  result: T;
  write_allowed: false;
  manual_review: true;
};
export type Request = <T>(
  data: Record<string, unknown>,
  accept: (response: Response<T>) => void,
) => void;

export function usePreview(
  props: Props,
  route: "bid" | "scan",
  forget: () => void,
) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState<number>();
  const controller = useRef<AbortController | null>(null);
  const t: Copy = (zh, en) => (props.language === "en" ? en : zh);
  useEffect(() => () => controller.current?.abort(), []);
  const request: Request = async <T>(
    data: Record<string, unknown>,
    accept: (response: Response<T>) => void,
  ) => {
    if (controller.current) return;
    const call = new AbortController();
    controller.current = call;
    setBusy(true);
    setError(undefined);
    try {
      const out = await commercialRequest<Response<T>>(
        projectPath(props.opportunity.id) + "/review-lab/" + route,
        props.token,
        { ...sendJSON(data), signal: call.signal },
      );
      if (call.signal.aborted) return;
      if (
        out.action !== (data.action ?? "scan") ||
        out.lot !== (data.lot ?? null) ||
        out.write_allowed !== false ||
        !out.manual_review ||
        !out.stamp ||
        (data.stamp && out.stamp !== data.stamp)
      )
        throw new CommercialApiError(409, null);
      accept(out);
    } catch (ex) {
      if (call.signal.aborted) return;
      const code = ex instanceof CommercialApiError ? ex.status : 0;
      if ([401, 403, 404, 409].includes(code)) forget();
      if (code === 401) props.onExpired();
      setError(code);
    } finally {
      controller.current = null;
      if (!call.signal.aborted) setBusy(false);
    }
  };
  return {
    request,
    t,
    busy,
    clear: () => setError(undefined),
    message:
      error === undefined
        ? ""
        : error === 403 || error === 404
          ? t(
              "请核对标包、岗位和项目权限后重新读取。",
              "Check your project role and lot access, then reload.",
            )
          : error === 409
            ? t(
                "资料已变化或授权已失效。请重新读取并核对。",
                "The source changed or access expired. Reload and review again.",
              )
            : error === 422
              ? t(
                  "请检查日期、金额、文件版本与所选范围。",
                  "Check dates, amounts, file versions and selected scope.",
                )
              : error === 413
                ? t(
                    "文件超限，请减小文件后重试。",
                    "Files are too large. Reduce the size and retry.",
                  )
                : t(
                    "未能读取，请稍后重试。",
                    "Could not load. Please try again.",
                  ),
  };
}
