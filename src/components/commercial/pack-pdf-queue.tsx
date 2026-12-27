"use client";
import { useEffect, useEffectEvent, useState } from "react";
import { commercialRequest, commercialResponse, CommercialApiError } from "@/lib/api/commercial";
import { sendJSON } from "@/lib/api/commercial-project";
import { secondaryClass } from "./ui";

export const exportDocuments = {
  full: "完整移交包",
  solution: "方案说明",
  poc: "POC 验证报告",
  acceptance: "验收报告",
  operations: "运维移交手册",
};
export type ExportDocument = keyof typeof exportDocuments;
type Seed = { request_id: string; document: ExportDocument; revision: number };
type Ticket = Seed & {
  status: "queued" | "running" | "ready" | "failed" | "expired" | "cancelled" | "revoked";
  position: number;
  attempt: number;
  content_digest: string;
  reason?: string | null;
};
type Context = {
  endpoint: string;
  token: string;
  packId: string;
  busy: boolean;
  revoke: () => void;
  expired: () => void;
  forbidden: () => void;
  word: (revision: number, kind: ExportDocument) => void;
};
type Call = "submit" | "poll" | "cancel" | "file" | "check";
const failures: Record<string, string> = {
  queue_full: "队列已满，请稍后重试。",
  preview_busy: "转换服务繁忙，请稍后重试。",
  converter_timeout: "转换超时，可重新排队。",
  converter_unavailable: "当前缺少可用的转换环境。",
  missing_embedded_cjk_font: "文档未嵌入所需中文字体，暂不提供 PDF。",
  missing_visible_chinese: "中文页面未通过字形核查，暂不提供 PDF。",
  missing_chinese_text: "未能核对中文正文，暂不提供 PDF。",
  lease_expired: "本次转换超过时限，请重新排队。",
  conversion_failed: "转换未通过检查，请稍后重试。",
};
const failure = (reason?: string | null) =>
  reason && Object.hasOwn(failures, reason) ? failures[reason] : failures.conversion_failed;

function status(job: Ticket) {
  switch (job.status) {
    case "queued":
      return "等待转换，队列第 " + job.position + " 位。";
    case "running":
      return "正在生成 PDF · 第 " + job.attempt + " 次转换。";
    case "ready":
      return "PDF 已生成，取件时将再次核对权限。";
    case "failed":
      return failure(job.reason);
    case "expired":
      return "文件已过期，请重新排队。";
    case "cancelled":
      return "已取消本人的生成请求。";
    case "revoked":
      return "此移交包已不可用。";
  }
}
function check(job: Ticket, seed: Seed, previous?: Ticket) {
  return (
    job.request_id === seed.request_id &&
    job.document === seed.document &&
    job.revision === seed.revision &&
    !!job.content_digest &&
    (!previous || job.content_digest === previous.content_digest) &&
    ["queued", "running", "ready", "failed", "cancelled", "expired", "revoked"].includes(job.status)
  );
}

export function PackPdfQueue({
  revision,
  kind,
  ...ctx
}: Context & { revision: number; kind: ExportDocument }) {
  const [requests, set] = useState<Seed[]>([]);
  const chosen = requests.find((r) => r.revision === revision && r.document === kind);
  function submit(revision: number, kind: ExportDocument) {
    const next = { request_id: crypto.randomUUID(), revision, document: kind };
    set((active) => [next, ...active.filter((r) => r.revision !== revision || r.document !== kind)]);
  }
  return (
    <div className="mt-2 space-y-2">
      {!chosen && (
        <button type="button" className={secondaryClass} onClick={() => submit(revision, kind)}>
          排队生成 PDF
        </button>
      )}
      {requests.map((r) => (
        <TicketRow
          {...ctx}
          key={r.request_id}
          request={r}
          retry={() => submit(r.revision, r.document)}
        />
      ))}
    </div>
  );
}

function TicketRow({
  request,
  endpoint,
  token,
  packId,
  word,
  revoke,
  expired,
  forbidden,
  busy,
  retry,
}: Context & { request: Seed; retry: () => void }) {
  const [job, setJob] = useState<Ticket>();
  const [call, setCall] = useState<Call | null>("submit");
  const [error, setError] = useState("");
  const [retryCall, setRetryCall] = useState<Call | null>(null);
  const [downloaded, setDownloaded] = useState(false);
  const [fresh, setFresh] = useState(false);
  const title = exportDocuments[request.document];
  const onDenied = useEffectEvent((code: string) => {
    if (code === "expired") expired();
    else if (code === "source") revoke();
    else forbidden();
  });
  const live = useEffectEvent((result: Ticket) => check(result, request, job));
  const currentDigest = useEffectEvent(() => job?.content_digest);

  useEffect(() => {
    if (call === null) return;
    const controller = new AbortController();
    const signal = controller.signal;
    const path = endpoint + "/" + encodeURIComponent(request.request_id);
    async function run() {
      try {
        if (call === "file") {
          const res = await commercialResponse(path + "/file", token, { signal });
          const digest = res.headers.get("X-Content-Digest");
          const bytes = await res.blob();
          if (signal.aborted) return;
          if (
            !/^application\/pdf(?:;|$)/i.test(bytes.type) ||
            !bytes.size ||
            (digest && digest !== currentDigest())
          ) {
            setError("取件格式或内容摘要与当前版不符，已阻止下载。");
            setRetryCall("check");
            setCall(null);
            return;
          }
          const href = URL.createObjectURL(bytes);
          const anchor = document.createElement("a");
          anchor.href = href;
          anchor.download =
            (request.document === "full" ? "服务移交" : title) +
            "-" +
            packId +
            "-r" +
            request.revision +
            ".pdf";
          try {
            anchor.click();
          } finally {
            setTimeout(() => URL.revokeObjectURL(href), 1000);
          }
          setDownloaded(true);
          setCall(null);
          return;
        }
        const result = await commercialRequest<Ticket>(
          call === "submit" ? endpoint : call === "cancel" ? path + "/cancel" : path,
          token,
          {
            ...(call === "submit" ? sendJSON(request) : call === "cancel" ? { method: "POST" } : {}),
            signal,
          },
        );
        if (signal.aborted) return;
        if (!live(result)) throw Error("unexpected ticket");
        if (result.status === "revoked") {
          onDenied("source");
          return;
        }
        setJob(result);
        if (result.status === "queued" || result.status === "running") {
          // Only one pending status request. Unmount and cancellation invalidate
          // both a scheduled poll and its network reply.
          if (call === "poll") timer = window.setTimeout(run, 1500);
          else setCall("poll");
        } else setCall(null);
      } catch (error) {
        if (signal.aborted) return;
        setCall(null);
        if (error instanceof CommercialApiError) {
          if (error.status === 401) {
            onDenied("expired");
            return;
          }
          if (error.status === 403) {
            onDenied(error.code === "commercial_service_pack_source_revoked" ? "source" : "forbidden");
            return;
          }
          if (error.status === 404 || error.status === 410) {
            setError("本次请求已失效，请重新排队。");
            setFresh(true);
            return;
          }
          if (error.code === "commercial_pdf_unavailable") {
            const detail = error.detail;
            const reason =
              typeof detail === "object" && detail && "reason" in detail ? String(detail.reason) : "";
            setError(failure(reason));
            setFresh(true);
            return;
          }
        }
        // An interrupted submission may already be in the queue. Replay with
        // its original request ID until a terminal result is known.
        setError("尚未确认本次请求的状态，请稍后重新核对。");
        setRetryCall(call === "submit" ? "submit" : "check");
      }
    }
    let timer: number | undefined;
    if (call === "poll") timer = window.setTimeout(run, 1500);
    else void run();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [call, endpoint, token, request, title, packId]);
  function invoke(next: Call) {
    setError("");
    setRetryCall(null);
    setDownloaded(false);
    setCall(next);
  }
  const canRetry =
    fresh || job?.status === "failed" || job?.status === "cancelled" || job?.status === "expired";
  const progress =
    call === "submit"
      ? "正在提交排队申请…"
      : call === "cancel"
        ? "正在取消本人的请求…"
        : call === "check"
          ? "正在重新核对…"
          : call === "file"
            ? "正在核对取件权限…"
            : downloaded
              ? "已发起 PDF 下载。"
              : job
                ? status(job)
                : "";
  return (
    <section
      aria-label={title + " · 第 " + request.revision + " 版 PDF"}
      className="space-y-2 rounded-md border border-slate-200 p-3"
    >
      <h4 className="font-semibold">
        {title} · 第 {request.revision} 版
      </h4>
      <p role="status">{error || progress}</p>
      <div className="flex flex-wrap gap-2">
        {call === "poll" && (
          <button type="button" className={secondaryClass} onClick={() => invoke("cancel")}>
            取消排队请求
          </button>
        )}
        {!call && !error && job?.status === "ready" && (
          <button type="button" className={secondaryClass} onClick={() => invoke("file")}>
            下载已生成 PDF
          </button>
        )}
        {retryCall && (
          <button type="button" className={secondaryClass} onClick={() => invoke(retryCall)}>
            重新核对请求
          </button>
        )}
        {canRetry && (
          <button type="button" className={secondaryClass} onClick={retry}>
            重新排队
          </button>
        )}
        <button
          type="button"
          disabled={busy}
          className={secondaryClass}
          onClick={() => word(request.revision, request.document)}
        >
          下载同版 Word
        </button>
      </div>
    </section>
  );
}
