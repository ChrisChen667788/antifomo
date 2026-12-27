"use client";
import { useEffect, useRef, useState } from "react";
import { commercialRequest, commercialResponse } from "@/lib/api/commercial";
import { sendJSON } from "@/lib/api/commercial-project";
import { secondaryClass, fieldClass, Field } from "./ui";
import { useIdempotency } from "./use-commercial-action";

type Input = { url: string; token: string; receipt: string; revision: number };
type Edition = {
  stage: "draft" | "prepared" | "issued";
  may_review?: boolean;
  reviewed_at?: string;
  manifest_sha256: string;
  docx_sha256: string;
  pdf_sha256: string;
  zip_sha256?: string;
  manifest: {
    book_revision: number;
    bid_revision?:number;
    receipt_id: string;
    template: string;
    template_revision: number;
    package_key: string;
    business_sha256: string;
    rows: {
      section_id: string;
      criterion_id: string;
      heading: string;
      wording: string;
      locator: string;
      pin: { quote: string };
    }[];
  };
};

export function BidPublication(input: Input) {
  const [kind, change] = useState("bid_summary");
  const [open, toggle] = useState(false);
  return (
    <div className="my-2 space-y-2">
      <button
        type="button"
        aria-expanded={open}
        className={secondaryClass}
        onClick={() => toggle(!open)}
      >
        {open ? "收起核读" : "核读 Word 与 PDF"}
      </button>
      {open && (
        <>
          <Field label="签发文件模板">
            <select className={fieldClass} value={kind} onChange={(e) => change(e.target.value)}>
              <option value="bid_summary">业务响应摘要</option>
              <option value="bid_technical">逐条技术应答</option>
              <option value="bid_sources">采购依据与答疑索引</option>
            </select>
          </Field>
          <Template
            key={JSON.stringify([input.url, input.token, input.receipt, input.revision, kind])}
            {...input}
            kind={kind}
          />
        </>
      )}
    </div>
  );
}

function Template({ url, token, receipt, revision, kind }: Input & { kind: string }) {
  const [edition, set] = useState<Edition>();
  const [read, mark] = useState<string[]>([]);
  const [message, say] = useState("");
  const [busy, wait] = useState(false);
  const sequence = useRef(0);
  const idem = useIdempotency();
  const root = url + "/formats";
  const input = { revision, receipt_id: receipt, document: kind };
  useEffect(() => {
    let live = true;
    function clear() {
      sequence.current++;
      set(undefined);
      mark([]);
      wait(false);
      say("请重新核对原件授权。");
    }
    function visibility() {
      if (document.hidden) clear();
    }
    const query = { revision, receipt_id: receipt, document: kind };
    const ticket = ++sequence.current;
    void commercialRequest<Edition>(root + "/inspect", token, sendJSON(query))
      .then((result) => {
        if (
          live &&
          sequence.current === ticket &&
          result.manifest?.receipt_id === receipt &&
          result.manifest.book_revision === revision &&
          result.manifest.template === kind
        )
          set(result);
      })
      .catch(() => {
        if (live) clear();
      });
    window.addEventListener("offline", clear);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      live = false;
      window.removeEventListener("offline", clear);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [root, token, receipt, revision, kind]);

  useEffect(() => {
    const cancel = sequence;
    return () => {
      cancel.current++;
    };
  }, []);
  async function run(action: "prepare" | "approve" | "inspect" | "docx" | "pdf" | "zip") {
    if (busy || (!edition && action !== "inspect")) return;
    const op = ++sequence.current;
    wait(true);
    say("");
    try {
      if (action === "pdf" || action === "docx" || action === "zip") {
        const approved = edition!.stage === "issued";
        const result = await commercialResponse(
          root + "/" + (approved ? "issued" : "proof") + "/" + action,
          token,
          sendJSON(input),
        );
        const blob = await result.blob();
        const sum = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
        if (sequence.current !== op) return;
        const hex = Array.from(new Uint8Array(sum), (b) => b.toString(16).padStart(2, "0")).join("");
        if (hex !== edition![`${action}_sha256`]) throw Error();
        const href = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = href;
        a.download =
          (approved ? "已核读" : "内部核读") +
          "-" +
          edition!.manifest.package_key +
          "-" +
          kind +
          "-r" +
          revision +
          "." +
          action;
        try {
          a.click();
        } finally {
          setTimeout(() => URL.revokeObjectURL(href), 1000);
        }
        if (action !== "zip") mark((values) => [...new Set([...values, action])]);
        return;
      }
      let body: Record<string, unknown> = { ...input };
      if (action !== "inspect")
        body = { ...body, action, template_revision: edition!.manifest.template_revision };
      if (action === "prepare") {
        const request_id = crypto.randomUUID();
        body.request_id = request_id;
        let job = await commercialRequest<{ status: string; request_id: string; position: number }>(
          root + "/jobs",
          token,
          sendJSON({ ...input, request_id }),
        );
        const until = performance.now() + 240000;
        while (job.status === "queued" || job.status === "running") {
          if (sequence.current !== op) return;
          if (job.request_id !== request_id || performance.now() > until) throw Error();
          say(
            job.status === "queued"
              ? "已排队，第 " + job.position + " 位。"
              : "正在核对中文字体和正文…",
          );
          await new Promise((resolve) => window.setTimeout(resolve, 1600));
          if (sequence.current !== op) return;
          job = await commercialRequest(root + "/jobs/" + request_id, token);
        }
        if (job.status !== "ready" || job.request_id !== request_id) throw Error();
      } else if (action === "approve") {
        const { docx_sha256, pdf_sha256, manifest_sha256 } = edition!;
        body = { ...body, docx_sha256, pdf_sha256, manifest_sha256 };
      }
      if (sequence.current !== op) return;
      const result = await commercialRequest<Edition>(
        root + (action === "inspect" ? "/inspect" : ""),
        token,
        sendJSON(action === "inspect" ? input : { ...body, idempotency_key: idem(body) }),
      );
      if (sequence.current !== op) return;
      if (
        result.manifest.receipt_id !== receipt ||
        result.manifest.book_revision !== revision ||
        result.manifest.template !== kind
      )
        throw Error();
      set(result);
      mark([]);
      say("");
    } catch {
      if (sequence.current === op) {
        set(undefined);
        mark([]);
        say("无法确认当前签发、材料授权或文件摘要，请重新核对。");
      }
    } finally {
      if (sequence.current === op) wait(false);
    }
  }
  return (
    <section aria-label="双格式核读" className="space-y-2 text-sm">
      {message && <p role="status">{message}</p>}
      {edition && (
        <>
          <p>
            标包 {edition.manifest.package_key} · 响应簿第 {revision} 版 · 模板第{" "}
            {edition.manifest.template_revision} 版
          </p>
          <p className="break-all">业务签发编号　{edition.manifest.receipt_id} · 标包版次 {edition.manifest.bid_revision??"待核"}</p>
          <p className="break-all">业务摘要　{edition.manifest.business_sha256}</p>
          {edition.manifest.rows.map((row, i) => (
            <details key={row.section_id + row.criterion_id}>
              <summary>
                第 {i + 1} 条 · {row.heading}
              </summary>
              <p>采购要求　{row.pin.quote}</p>
              <p>应答　{row.wording}</p>
              <p>来源　{row.locator}</p>
            </details>
          ))}
          {edition.stage === "draft" ? (
            <button
              className={secondaryClass}
              disabled={busy}
              type="button"
              onClick={() => void run("prepare")}
            >
              生成同版核读样张
            </button>
          ) : (
            <>
              <p>
                {edition.stage === "issued"
                  ? "已独立核读 · " + new Date(edition.reviewed_at!).toLocaleString("zh-CN")
                  : "仅供内部核读。请核对两份成品的条款、原页和版次。"}
              </p>
              {edition.stage === "issued" && edition.zip_sha256 && (
                <button type="button" className={secondaryClass} disabled={busy} onClick={() => void run("zip")}>
                  打包下载已核读 Word 和 PDF
                </button>
              )}
              {(["docx", "pdf"] as const).map((format) => (
                <p className="break-all" key={format}>
                  <button
                    className={secondaryClass}
                    type="button"
                    disabled={busy}
                    onClick={() => void run(format)}
                  >
                    {edition.stage === "issued" ? "下载已核读" : "取内部样张"}{" "}
                    {format === "docx" ? "Word" : "PDF"}
                  </button>
                  　{format === "docx" ? edition.docx_sha256 : edition.pdf_sha256}
                </p>
              ))}
              {edition.stage === "prepared" &&
                (edition.may_review ? (
                  <button
                    type="button"
                    className={secondaryClass}
                    disabled={busy || read.length !== 2}
                    onClick={() => void run("approve")}
                  >
                    已逐条核读两份文件，确认签发
                  </button>
                ) : (
                  <p>请另一位有权限的成员独立核读。</p>
                ))}
            </>
          )}
        </>
      )}
      <button
        className={secondaryClass}
        type="button"
        disabled={busy}
        onClick={() => void run("inspect")}
      >
        重新核对文件状态
      </button>
    </section>
  );
}
