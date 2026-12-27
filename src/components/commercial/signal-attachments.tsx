"use client";
import { FormEvent, useEffect, useState } from "react";
import { AttachmentRevision, DuplicateCandidate, RadarApi } from "@/lib/api/commercial-radar";
import { IntelligenceSignal } from "@/lib/api/intelligence";
import { commercialRequest, CommercialApiError, CommercialSpace } from "@/lib/api/commercial";
import { fieldName } from "./radar-navigation";
import { factLabels } from "./intelligence-panel";
import { AuthBoundary, useCommercialAction } from "./use-commercial-action";
import { buttonClass, canEdit, Field, fieldClass, Notice, Panel, secondaryClass } from "./ui";

function fileBase64(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("文件读取失败"));
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.readAsDataURL(file);
  });
}
const parseLabels: Record<string, string> = {
  manual_review: "待人工核读",
  needs_manual_review: "待人工核读",
  parsed: "已解析",
  captured: "已收录",
  text: "已读取正文",
};
export function SignalAttachments({
  token,
  space,
  signal,
  radar,
  ...boundary
}: AuthBoundary & {
  token: string;
  space: CommercialSpace;
  signal: IntelligenceSignal;
  radar: RadarApi;
}) {
  const { perform, busy, error, message, setMessage, setError } = useCommercialAction(boundary);
  const [attachments, setAttachments] = useState<AttachmentRevision[]>([]);
  const [duplicates, setDuplicates] = useState<DuplicateCandidate[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [url, setUrl] = useState(signal.attachments[0]?.url ?? "");
  const [scopeAllowed, setScopeAllowed] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [page, setPage] = useState("");
  const [changes, setChanges] = useState("");
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const editable = canEdit(space.role);
  useEffect(() => {
    void perform(() =>
      Promise.all([
        radar.attachments(token, signal.id).catch((failure: unknown) => {
          if (
            failure instanceof CommercialApiError &&
            failure.status === 403 &&
            typeof failure.detail === "object" &&
            failure.detail !== null &&
            "code" in failure.detail &&
            failure.detail.code === "source_attachments_not_authorized"
          )
            return null;
          throw failure;
        }),
        radar.duplicates(token, signal.id),
      ]),
    ).then((res) => {
      if (res) {
        setScopeAllowed(res.value[0] !== null && res.value[0].attachments_authorized !== false);
        setAttachments(res.value[0]?.items ?? []);
        setDuplicates(res.value[1].items);
        setLoaded(true);
      }
    });
  }, [perform, radar, token, signal.id]);
  async function upload(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    if (!file.size || file.size > 5 * 1024 * 1024) {
      setError("请选择非空、5 MiB 以内的附件。");
      return;
    }
    const res = await perform(async () => {
      const latest = Math.max(
        0,
        ...attachments.filter((x) => x.url === url.trim()).map((x) => x.version),
      );
      await radar.upload(token, signal.id, {
        url: url.trim(),
        filename: file.name,
        content_base64: await fileBase64(file),
        expected_version: latest,
        revision_id: signal.revision_id,
        changed_fields: changes
          .split(/[,，、]/)
          .map((x) => x.trim())
          .filter(Boolean),
        ...(page ? { page_no: Number(page) } : {}),
      });
      return radar.attachments(token, signal.id);
    });
    if (res) {
      setAttachments(res.value.items);
      setMessage("附件版本已保存。");
    }
  }
  async function capture(link: string) {
    const version = Math.max(0, ...attachments.filter(row => row.url === link).map(row => row.version));
    const result = await perform(async () => {
      await commercialRequest("/api/intelligence/signals/" + encodeURIComponent(signal.id) + "/attachments/capture", token, {
        method: "POST", body: JSON.stringify({url: link, revision_id: signal.revision_id, expected_version: version})});
      return radar.attachments(token, signal.id);
    });
    if (result) { setAttachments(result.value.items); setMessage("已读取公告所列附件。"); }
  }
  async function download(record: AttachmentRevision) {
    const res = await perform(() => radar.content(token, record.id));
    if (!res) return;
    const bytes = Uint8Array.from(atob(res.value.content_base64), (x) => x.charCodeAt(0));
    const href = URL.createObjectURL(new Blob([bytes], { type: "application/octet-stream" }));
    const link = document.createElement("a");
    link.download = res.value.filename;
    link.href = href;
    link.click();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  }
  async function resolve(item: DuplicateCandidate, decision: "merged" | "separate") {
    const res = await perform(async () => {
      await radar.decide(token, signal.id, {
        other_signal_id: item.other_signal_id,
        expected_version: item.version,
        decision,
        reason: reasons[item.other_signal_id].trim(),
      });
      return radar.duplicates(token, signal.id);
    });
    if (res) {
      setDuplicates(res.value.items);
      setReasons((prev) => ({ ...prev, [item.other_signal_id]: "" }));
    }
  }
  return (
    <div className="space-y-4">
      <Notice error={error} message={message} />
      <Panel title="附件版本">
        {loaded && !scopeAllowed && <p>当前来源仅授权正文。收录附件需要来源负责人更新授权范围。</p>}
        {loaded && scopeAllowed && !attachments.length && <p>尚未收录附件。</p>}
        {editable && scopeAllowed && [...new Set(signal.attachments.map(a => a.url))].map(link =>
          <button key={link} className={secondaryClass} disabled={busy} onClick={() => void capture(link)}>读取公告附件 · {link.split("/").at(-1)}</button>)}
        <ul className="divide-y divide-slate-200">
          {attachments.map((item) => (
            <li className="py-3" key={item.id}>
              <button
                className={secondaryClass}
                disabled={busy}
                onClick={() => void download(item)}
              >
                下载 {item.filename} · 第 {item.version} 版
              </button>
              <p>
                {item.page_no ? "第 " + item.page_no + " 页 · " : ""}
                {parseLabels[item.parse_status] ?? item.parse_status}
                {item.changed_fields.length ? " · " + item.changed_fields.map(key => fieldName(factLabels,key)).join("、") : ""}
              </p>
              <details>
                <summary>核对文件原文、摘要与来源</summary>
                {item.review_reason && <p>需要补证，请取得清晰原件并重新收录。</p>}
                {!!item.table_rows?.length && <table aria-label="附件标包定位"><thead><tr><th>标包</th><th>原表位置</th><th>条款</th></tr></thead><tbody>
                  {item.table_rows.map(r => <tr key={r.table + ":" + r.row}><td>{r.lot}</td><td>{r.table} 第 {r.row} 行</td><td>{r.quote}</td></tr>)}
                </tbody></table>}
                {item.text && <blockquote className="my-2 whitespace-pre-wrap">{item.text}</blockquote>}
                <p className="break-all">{item.sha256}</p>
                <p className="break-all">{item.url}</p>
              </details>
            </li>
          ))}
        </ul>
        {editable && scopeAllowed && (
          <details className="mt-3">
            <summary>收录已获准的附件</summary>
            <form className="mt-3 space-y-3" onSubmit={upload}>
              <p className="text-sm">替换同一网址的文件时沿用上一版的可读范围。</p>
              <Field label="附件原网址">
                <input
                  type="url"
                  className={fieldClass}
                  required
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                />
              </Field>
              <Field label="附件原文件">
                <input
                  type="file"
                  required
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                />
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="证据页码">
                  <input
                    className={fieldClass}
                    type="number"
                    min={1}
                    value={page}
                    onChange={(e) => setPage(e.target.value)}
                  />
                </Field>
                <Field label="人工标出的变更字段">
                  <select
                    className={fieldClass}
                    value={changes}
                    onChange={(e) => setChanges(e.target.value)}
                  >
                    <option value="">按原文自动比对</option>
                    {Object.entries(factLabels).map(([key, label]) => (
                      <option key={key} value={key}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
              <button className={buttonClass} disabled={busy || !loaded || !file}>
                保存附件版本
              </button>
            </form>
          </details>
        )}
      </Panel>
      <Panel title="近似公告核对">
        {loaded && !duplicates.length && <p>没有需要核对的相似公告。</p>}
        {duplicates.map((item) => (
          <article className="mb-3 border-b border-slate-200 py-3" key={item.other_signal_id}>
            <h3 className="font-semibold">{item.title}</h3>
            <p>
              {
                { candidate: "待核对", merged: "已归为同一事件", separate: "已确认为独立事件" }[
                  item.status
                ]
              }{" "}
              · {item.reason}
            </p>
            {editable && (
              <div className="space-y-2">
                <Field label="核对理由">
                  <input
                    className={fieldClass}
                    value={reasons[item.other_signal_id] ?? ""}
                    onChange={(e) =>
                      setReasons({ ...reasons, [item.other_signal_id]: e.target.value })
                    }
                  />
                </Field>
                <div className="flex flex-wrap gap-2">
                  {item.status !== "merged" && (
                    <button
                      disabled={busy || !reasons[item.other_signal_id]?.trim()}
                      className={secondaryClass}
                      onClick={() => void resolve(item, "merged")}
                    >
                      归为同一事件
                    </button>
                  )}
                  {item.status !== "separate" && (
                    <button
                      disabled={busy || !reasons[item.other_signal_id]?.trim()}
                      className={secondaryClass}
                      onClick={() => void resolve(item, "separate")}
                    >
                      保留为独立事件
                    </button>
                  )}
                </div>
              </div>
            )}
          </article>
        ))}
      </Panel>
    </div>
  );
}
