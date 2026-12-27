"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath } from "@/lib/api/commercial-project";
import { encodeDocuments } from "./r22-bids-documents";
import { type Context, type Copy, get, fingerprint } from "./v3-volumes-data";
import { failureText, type Language } from "./r21-shared";
import styles from "./v3-volumes.module.css";
import { SearchPanel, type Retrieval } from "./v4-retrieval";
import { TargetPicker } from "./v4-target-picker";
import { RiskNotice, ProofFields, type OcrInspection } from "./v4-ocr-review";
import viewer from "./v4-documents.module.css";

type Row = {
  ref: string;
  page: number | null;
  location: string;
  mode: string;
  text: string;
  effective: string;
  usable: boolean;
  verified: boolean;
  bbox?: number[];
  confidence?: number;
  inspection?: OcrInspection;
  engine?: string;
  words?: { text: string; bbox: number[] }[];
  correction?: {
    author: { actor: string };
    id: string;
    value: string;
    reason: string;
  };
  impact?: {
    ref: string;
    response: boolean;
    review: boolean;
    handoff?: string;
  };
  edge?: { action: string; target: string; reason: string };
  chain: string[];
  candidates: string[];
  cached?: boolean;
  number_format?: string;
  merge?: string;
  manual?: boolean;
};
type Doc = {
  id: string;
  volume: string;
  name: string;
  version: string;
  digest: string;
  warnings: string[];
  pages: {
    physical: number;
    status: string;
    label?: string;
    rotation: number | null;
  }[];
  rows: Row[];
};
type Locator = {
  ref: string;
  document?: string;
  issue?: string;
  mode?: string;
  physical?: number;
  usable?: boolean;
};
type State = Omit<Retrieval, "documents"> & {
  basis: string;
  revision: number;
  renderer: boolean;
  documents: Doc[];
  preview?: { document: string; page: number; png: string; seconds: number };
  check?: {
    ref: string;
    size: number;
    status: string;
    manual: boolean;
    segments: { ref: string; start: number; end: number }[];
  };
  locators?: Locator[];
};
type Props = Context & {
  oid: string;
  token: string;
  lang: Language;
  leave: () => boolean;
  clear: () => void;
  invalidate: (status: number, code?: string) => void;
};
const terms: Record<string, [string, string]> = {
  text: ["正文", "Text"],
  inserted: ["插入", "Inserted"],
  deleted: ["删除痕迹", "Deleted"],
  comment: ["批注", "Comment"],
  footnote: ["脚注", "Footnote"],
  hidden: ["隐藏行或列", "Hidden row or column"],
  formula: ["公式缓存", "Formula cache"],
  ocr: ["本地识别", "Local OCR"],
  image: ["图像页", "Image"],
  blank: ["无文本", "Blank"],
  mixed: ["混合页", "Mixed"],
  limit: ["超限", "Limit"],
  pending: ["未处理", "Pending"],
  read: ["已提取", "Extracted"],
  error: ["读取失败", "Failed"],
  uncertain: ["待复核", "Uncertain"],
  link: ["引用", "Reference"],
  supersede: ["指定替代", "Supersede"],
  join: ["连接重复表头", "Join matching headers"],
  split: ["拆回", "Split"],
  unlink: ["解除关联", "Remove link"],
};
const tr = (t: Copy, k: string) => (terms[k] ? t(...terms[k]) : k);
function Page({
  preview,
  row,
  t,
}: {
  preview: NonNullable<State["preview"]>;
  row?: Row;
  t: Copy;
}) {
  const [zoom, scale] = useState(1);
  const box = row?.page === preview.page ? row.bbox : undefined;
  const viewport = useRef<HTMLDivElement>(null);
  const marker = useRef<HTMLSpanElement>(null);
  function centerLine() {
    const frame = viewport.current;
    const line = marker.current;
    if (!frame || !line) return;
    frame.scrollTop =
      line.offsetTop + (line.offsetHeight - frame.clientHeight) / 2;
    frame.scrollLeft =
      line.offsetLeft + (line.offsetWidth - frame.clientWidth) / 2;
  }
  useEffect(centerLine, [box, zoom]);
  return (
    <div className={styles.stack}>
      <div className={styles.toolbar}>
        <label>
          {t("缩放", "Zoom")} {zoom * 100}%
          <input
            type="range"
            min={1}
            max={3}
            step={0.25}
            value={zoom}
            onChange={(e) => scale(Number(e.target.value))}
          />
        </label>
        <button type="button" disabled={zoom === 1} onClick={() => scale(1)}>
          {t("适应宽度", "Fit width")}
        </button>
        {box?.length === 4 && (
          <button type="button" onClick={centerLine}>
            {t("回到高亮行", "Center highlight")}
          </button>
        )}
      </div>
      <div
        ref={viewport}
        className={viewer.viewport}
        tabIndex={0}
        role="region"
        aria-label={t("只读原页", "Read-only page")}
      >
        <div className={viewer.sheet} style={{ width: zoom * 100 + "%" }}>
          {/* The PNG comes from the current authenticated request only. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            alt={t("核读原页 ", "Original page ") + preview.page}
            onLoad={centerLine}
            src={"data:image/png;base64," + preview.png}
          />
          {box?.length === 4 && (
            <span
              ref={marker}
              className={viewer.marker}
              style={{
                left: box[0] * 100 + "%",
                top: box[1] * 100 + "%",
                width: box[2] * 100 + "%",
                height: box[3] * 100 + "%",
              }}
            />
          )}
        </div>
      </div>
      <small>
        {box?.length === 4
          ? t("已定位选中行", "Selected line highlighted")
          : t(
              "仅定位到页，句框不可靠或未选择本页行",
              "Page only. No reliable selected line on this page.",
            )}{" "}
        · {t("图像保留 ", "Image retained for ")}
        {preview.seconds}
        {t(" 秒", " seconds")}
      </small>
    </div>
  );
}
export function DocumentInspection({
  volume,
  desk,
  oid,
  token,
  t,
  lang,
  writer,
  manager,
  userId,
  leave,
  clear,
  invalidate,
  name,
}: Props) {
  const [state, show] = useState<State>(),
    [docId, select] = useState(""),
    [ref, focus] = useState(""),
    [error, fail] = useState(""),
    [busy, wait] = useState(false),
    [mode, filter] = useState(""),
    [term, search] = useState("");
  const active = useRef<AbortController | null>(null);
  const path = projectPath(oid) + "/bidroom/inspection";
  const { basis } = desk;
  const docs = state?.documents.filter((d) => d.volume === volume.id) ?? [];
  const doc = docs.find((d) => d.id === docId) ?? docs[0];
  const needle = term.trim().toLowerCase();
  const sourceField = useRef<HTMLInputElement>(null);
  const searchField = useRef<HTMLInputElement>(null);
  const pending =
    doc?.rows.filter((r) => r.mode === "ocr" && r.manual && !r.verified)
      .length ?? 0;
  function openSource() {
    const input = sourceField.current;
    const panel = input?.closest("details");
    if (panel) panel.open = true;
    const pageField = input?.form?.elements.namedItem("page");
    if (pageField instanceof HTMLInputElement && row?.page)
      pageField.value = String(row.page);
    const modeField = input?.form?.elements.namedItem("mode");
    if (modeField instanceof HTMLSelectElement) modeField.value = "page";
    input?.focus();
  }
  const rows =
    doc?.rows.filter(
      (r) =>
        (mode === "ocr_pending"
          ? r.mode === "ocr" && r.manual && !r.verified
          : !mode || r.mode === mode) &&
        (!needle ||
          r.text.toLowerCase().includes(needle) ||
          r.effective.toLowerCase().includes(needle) ||
          r.location.toLowerCase().includes(needle) ||
          (r.page !== null && String(r.page) === needle)),
    ) ?? [];
  const i = Math.max(
      0,
      rows.findIndex((row) => row.ref === ref),
    ),
    row = rows[i];
  const preview = state?.preview;
  useEffect(() => {
    if (!preview) return;
    const timer = setTimeout(
      () => show((prev) => prev && { ...prev, preview: undefined }),
      preview.seconds * 1000,
    );
    return () => clearTimeout(timer);
  }, [preview]);
  useEffect(() => () => active.current?.abort(), []);
  const open = (key: string, target = "") => {
    select(key);
    focus(target);
    filter("");
    search("");
  };
  async function request(fields?: Record<string, unknown>, file?: File) {
    if (active.current || document.hidden) return;
    const controller = new AbortController();
    active.current = controller;
    wait(true);
    fail("");
    try {
      let attachment;
      if (file) {
        const digest = await fingerprint(file);
        const data = await encodeDocuments(
          { manifest: file.name, files: [file] },
          controller.signal,
        );
        attachment = {
          name: file.name,
          digest,
          content: data.documents[0].content,
          volume: volume.id,
        };
      }
      if (controller.signal.aborted || document.hidden) return;
      const next = await commercialRequest<State>(path, token, {
        signal: controller.signal,
        cache: "no-store",
        ...(fields
          ? {
              method: "POST",
              body: JSON.stringify({
                ...fields,
                ...attachment,
                basis,
                expected_revision: state?.revision,
                idempotency_key: crypto.randomUUID(),
              }),
            }
          : {}),
      });
      if (controller.signal.aborted) return;
      if (next.basis !== basis) {
        show(undefined);
        fail(failureText(lang, 409));
        return;
      }
      if (fields?.action === "index")
        open(
          next.documents.filter((d) => d.volume === volume.id).at(-1)?.id ?? "",
        );
      if (next.preview) {
        const p = next.preview;
        const item = next.documents
          .find((d) => d.id === p.document)
          ?.rows.find(
            (r) =>
              r.page === p.page &&
              (fields?.action !== "ocr" || r.mode === "ocr"),
          );
        // A read-only preview of this line must not jump to the page's
        // first line or erase the current search.
        const sameLine =
          fields?.action === "page" &&
          doc?.id === p.document &&
          row?.page === p.page &&
          next.documents.some(
            (d) =>
              d.id === p.document &&
              d.rows.some((r) => r.ref === row.ref && r.page === p.page),
          );
        if (!sameLine) open(p.document, item?.ref);
      }
      show(next);
      clear();
    } catch (err) {
      if (controller.signal.aborted) return;
      const status = err instanceof CommercialApiError ? err.status : 0;
      if ([401, 403, 404].includes(status)) {
        show(undefined);
        invalidate(
          status,
          err instanceof CommercialApiError ? err.code : undefined,
        );
        return;
      }
      if (status === 409) {
        show(undefined);
        clear();
      }
      fail(
        status === 503
          ? t(
              "未启用本机查看器或本次处理受限。未向外部服务发送。",
              "Local viewer disabled or unavailable. No external request.",
            )
          : failureText(lang, status),
      );
    } finally {
      if (!controller.signal.aborted) {
        active.current = null;
        wait(false);
      }
    }
  }
  const send =
    (build: (d: FormData) => Record<string, unknown>) =>
    (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      const d = new FormData(event.currentTarget);
      const file = d.get("file");
      void request(build(d), file instanceof File ? file : undefined);
    };
  const destinations = docs.flatMap((d) =>
    d.rows.map((r) => ({ doc: d.id, row: r, name: d.name })),
  );
  const jump = (key: string) => {
    const found = destinations.find((r) => r.row.ref === key);
    if (found && leave()) open(found.doc, key);
  };
  return (
    <fieldset
      className={styles.stack}
      disabled={busy || !!volume.block}
      aria-busy={busy}
    >
      <div className={styles.toolbar}>
        <button
          type="button"
          onClick={() => {
            if (leave()) void request();
          }}
        >
          {state
            ? t("重新读取附件", "Refresh attachments")
            : t("读取本包附件", "Load lot attachments")}
        </button>
        <span role="status">
          {busy
            ? t("核对中…", "Checking…")
            : state && !state.renderer
              ? t("本机图像查看与 OCR 未启用", "Page images and OCR disabled")
              : ""}
        </span>
      </div>
      {error && <p role="alert">{error}</p>}
      {state && (
        <SearchPanel
          {...{ t, desk, userId, manager, send, request, jump }}
          volumeId={volume.id}
          data={state}
        />
      )}
      {state && writer && (
        <details open={!docs.length}>
          <summary>{t("建立本包原件索引", "Index an original")}</summary>
          <p>
            {t(
              "PDF 须与本卷已登记分册的文件名和摘要一致。另可选择本包授权的 Word 或 Excel 附件。提取文本将保存在项目中，原件不保留。",
              "Use the registered PDF name and digest, or approved Word and Excel attachments for this lot. Extracted text stays in the project. Original files are discarded.",
            )}
          </p>
          <form
            className={styles.toolbar}
            onSubmit={send((d) => ({
              action: "index",
              replaces: get(d, "replaces") || null,
            }))}
          >
            <label>
              {t("授权原件", "Authorised original")}
              <input
                type="file"
                name="file"
                required
                accept=".pdf,.docx,.xlsx"
              />
            </label>
            <label>
              {t("版本", "Edition")}
              <select name="replaces">
                <option value="">{t("独立附件", "New attachment")}</option>
                {docs.map((d) => (
                  <option key={d.id} value={d.id}>
                    {t("替代", "Replace")} {d.name} · {d.digest.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
            <button>{t("建立索引", "Index file")}</button>
          </form>
        </details>
      )}
      {doc && state && (
        <>
          <label>
            {t("本包附件", "Lot attachment")}
            <select
              value={doc.id}
              onChange={(e) => {
                if (leave()) open(e.target.value);
              }}
            >
              {docs.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} · {d.digest.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <code>
            {doc.version} · {doc.digest}
          </code>
          {doc.warnings.length > 0 && (
            <details>
              <summary>
                {t("提取提示", "Extraction notes")} · {doc.warnings.length}
              </summary>
              {doc.warnings.map((w, n) => (
                <p key={n}>{w}</p>
              ))}
            </details>
          )}
          {!!doc.pages.length && (
            <details
              key={doc.id}
              open={doc.pages.some((p) => p.status !== "read")}
            >
              <summary>
                {t("物理页与页标", "Physical pages and labels")} ·{" "}
                {doc.pages.filter((p) => p.status !== "read").length}{" "}
                {t("页待人工核对", "pages to check")}
              </summary>
              <div
                className={styles.scroller}
                role="region"
                tabIndex={0}
                aria-label={t("原件页码清单", "Original page list")}
              >
                {doc.pages.map((p) => (
                  <p
                    key={p.physical}
                    className={viewer.page}
                    aria-current={p.physical === row?.page ? "page" : undefined}
                    data-pending={p.status !== "read" || undefined}
                  >
                    #{p.physical} · {t("印刷页标", "Printed label")}{" "}
                    {p.label ?? t("未知", "Unknown")} · {p.rotation ?? "—"}° ·{" "}
                    {tr(t, p.status)}
                  </p>
                ))}
              </div>
              {state.renderer && (
                <form
                  key={JSON.stringify([
                    doc.id,
                    doc.digest,
                    state.revision,
                    row?.page,
                  ])}
                  className={styles.toolbar}
                  onSubmit={send((d) => ({
                    action: get(d, "mode"),
                    document: doc.id,
                    page: Number(get(d, "page")),
                  }))}
                >
                  <label>
                    {t("重选匹配 PDF", "Matching PDF")}
                    <input
                      ref={sourceField}
                      name="file"
                      type="file"
                      accept=".pdf"
                      required
                    />
                  </label>
                  <label>
                    {t("物理页", "Physical page")}
                    <input
                      type="number"
                      name="page"
                      min={1}
                      max={doc.pages.length}
                      defaultValue={row?.page ?? undefined}
                      required
                    />
                  </label>
                  <label>
                    {t("只处理本页", "This page only")}
                    <select name="mode">
                      <option value="page">
                        {t("临时回看", "View temporarily")}
                      </option>
                      {writer && (
                        <option value="ocr">
                          {t(
                            "本机 OCR，保留识别结果",
                            "Local OCR, save extraction",
                          )}
                        </option>
                      )}
                    </select>
                  </label>
                  <button>{t("核读本页", "Inspect page")}</button>
                </form>
              )}
            </details>
          )}
          {preview?.document === doc.id && (
            <Page t={t} preview={preview} row={row} />
          )}
          <div className={styles.toolbar}>
            <label>
              {t("位置或关键词", "Location or keyword")}
              <input
                type="search"
                ref={searchField}
                value={term}
                onChange={(e) => {
                  if (leave()) search(e.target.value);
                }}
              />
            </label>
            <label>
              {t("文本类型", "Text type")}
              <select
                value={mode}
                onChange={(e) => {
                  if (leave()) filter(e.target.value);
                }}
              >
                <option value="">{t("全部", "All")}</option>
                {(pending > 0 || mode === "ocr_pending") && (
                  <option value="ocr_pending">
                    {t("OCR 重点待核", "Priority OCR review")} · {pending}
                  </option>
                )}
                {[...new Set(doc.rows.map((r) => r.mode))].map((m) => (
                  <option key={m} value={m}>
                    {tr(t, m)}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              disabled={!i}
              onClick={() => {
                if (leave()) focus(rows[i - 1].ref);
              }}
            >
              {t("上一句", "Previous line")}
            </button>
            <span role="status">
              {row ? i + 1 : 0} / {rows.length}
            </span>
            <button
              type="button"
              disabled={i + 1 >= rows.length}
              onClick={() => {
                if (leave()) focus(rows[i + 1].ref);
              }}
            >
              {t("下一句", "Next line")}
            </button>
          </div>
          {!row && (
            <div className={styles.toolbar}>
              <p role="status">
                {doc.rows.length
                  ? t(
                      "当前筛选没有匹配的句子。",
                      "No lines match these filters.",
                    )
                  : t(
                      "本附件还没有可核读的文本。",
                      "This attachment has no extracted lines.",
                    )}
              </p>
              {(mode || term) && (
                <button
                  type="button"
                  onClick={() => {
                    if (!leave()) return;
                    filter("");
                    search("");
                    searchField.current?.focus();
                  }}
                >
                  {t("清除核读筛选", "Clear inspection filters")}
                </button>
              )}
            </div>
          )}
          {row && (
            <div className={styles.stack} key={row.ref}>
              <strong aria-live="polite">
                {row.location} · {tr(t, row.mode)} ·{" "}
                {row.usable
                  ? t("可核读", "Reviewable")
                  : t("不作现行依据", "Not current evidence")}
              </strong>
              <blockquote className={styles.excerpt}>{row.text}</blockquote>
              {row.engine && <small>{row.engine}</small>}
              {row.number_format && (
                <p>
                  {row.number_format} · {row.merge}{" "}
                  {row.mode === "formula" &&
                    (row.cached
                      ? t("仅缓存值，时间未知", "Cached only, time unknown")
                      : t("缓存缺失，不按零计算", "Missing cache, not zero"))}
                </p>
              )}
              {row.mode === "ocr" && (
                <>
                  <p>
                    {t("行置信度", "Line confidence")}{" "}
                    {Math.round((row.confidence ?? 0) * 100)}% ·{" "}
                    {row.verified
                      ? t("已复核", "Verified")
                      : row.manual
                        ? t("重点人工核对", "Manual priority")
                        : t("待核对", "Review pending")}
                  </p>
                  {row.inspection && !!row.inspection.flags.length && (
                    <RiskNotice
                      t={t}
                      inspection={row.inspection}
                      page={row.page}
                      open={
                        state.renderer && doc.pages.length
                          ? openSource
                          : undefined
                      }
                    />
                  )}
                  <details>
                    <summary>{t("词级坐标", "Word positions")}</summary>
                    {row.words?.map((w, n) => (
                      <p key={n}>
                        {w.text} · {w.bbox.map((x) => x.toFixed(3)).join(", ")}
                      </p>
                    ))}
                  </details>
                  {row.correction && (
                    <p>
                      {name(row.correction.author.actor)} ·{" "}
                      {row.correction.reason} · {row.correction.value} ·{" "}
                      {row.verified
                        ? t("已复核", "Verified")
                        : t("待第二人复核", "Needs second reviewer")}
                    </p>
                  )}
                  {row.correction &&
                    !row.verified &&
                    !row.inspection?.blocked.length &&
                    !row.inspection?.needs_resubmit &&
                    row.correction.author.actor !== userId && (
                      <form
                        className={styles.toolbar}
                        onSubmit={send((d) => ({
                          action: "verify",
                          ref: row.ref,
                          proposal: row.correction!.id,
                          ...(row.inspection?.required
                            ? {
                                source_check: get(d, "source_check"),
                                checked_facts: get(d, "checked_facts"),
                              }
                            : {}),
                          reason: get(d, "reason"),
                        }))}
                      >
                        {row.inspection && (
                          <ProofFields
                            key={row.correction.id}
                            t={t}
                            inspection={row.inspection}
                          />
                        )}
                        <label>
                          {t("复核依据", "Review basis")}
                          <input name="reason" required minLength={3} />
                        </label>
                        <button>{t("确认修订", "Verify correction")}</button>
                      </form>
                    )}
                  <form
                    className={styles.toolbar}
                    onSubmit={send((d) => ({
                      action: "correct",
                      ref: row.ref,
                      value: get(d, "value"),
                      reason: get(d, "reason"),
                    }))}
                  >
                    <label>
                      {t("建议修订", "Proposed value")}
                      <input
                        name="value"
                        key={row.correction?.id ?? row.ref}
                        defaultValue={row.correction?.value ?? row.effective}
                        required
                      />
                    </label>
                    <label>
                      {t("依据", "Reason")}
                      <input name="reason" required minLength={3} />
                    </label>
                    <button>
                      {t("提交二人复核", "Request second review")}
                    </button>
                  </form>
                </>
              )}
              <details>
                <summary>
                  {t("引用、替代与影响", "References, replacement and impact")}
                </summary>
                <p>
                  {row.impact
                    ? [
                        row.impact.response
                          ? t("关联回复", "Linked response")
                          : "",
                        row.impact.review ? t("关联审批", "Linked review") : "",
                        row.impact.handoff || "",
                        row.impact.ref,
                      ]
                        .filter(Boolean)
                        .join(" · ")
                    : t("暂无可确认的下游关联", "No confirmed downstream link")}
                </p>
                {row.candidates.length > 0 && (
                  <p>
                    {t("候选附件", "Candidates")} ·{" "}
                    {row.candidates
                      .map((key) => docs.find((d) => d.id === key)?.name)
                      .join(", ")}
                  </p>
                )}
                {row.chain.slice(1).map((key) => (
                  <button type="button" key={key} onClick={() => jump(key)}>
                    {destinations.find((d) => d.row.ref === key)?.row.location}
                  </button>
                ))}
                {row.edge && (
                  <p>
                    {tr(t, row.edge.action)} · {row.edge.reason}
                  </p>
                )}
                <form
                  className={styles.stack}
                  onSubmit={send((d) => ({
                    action: get(d, "action"),
                    ref: row.ref,
                    target: row.edge?.target ?? get(d, "target"),
                    reason: get(d, "reason"),
                    published: get(d, "date")
                      ? new Date(get(d, "date")).toISOString()
                      : null,
                  }))}
                >
                  <label>
                    {t("关系", "Relation")}
                    <select name="action">
                      {(row.edge
                        ? [row.edge.action === "join" ? "split" : "unlink"]
                        : manager
                          ? ["link", "join", "supersede"]
                          : ["link", "join"]
                      ).map((a) => (
                        <option key={a} value={a}>
                          {tr(t, a)}
                        </option>
                      ))}
                    </select>
                  </label>
                  {!row.edge && (
                    <TargetPicker
                      t={t}
                      destinations={destinations.filter(
                        (item) => item.row.ref !== row.ref,
                      )}
                    />
                  )}
                  {manager && (
                    <label>
                      {t(
                        "发布日期（替代必填）",
                        "Published (required to supersede)",
                      )}
                      <input type="datetime-local" name="date" />
                    </label>
                  )}
                  <label>
                    {t("关系依据", "Basis")}
                    <input name="reason" required minLength={3} />
                  </label>
                  <button>{t("确认关系", "Record relationship")}</button>
                </form>
              </details>
              <details>
                <summary>
                  {t("验证引文与上下文预算", "Verify quote and context size")}
                </summary>
                <form
                  className={styles.stack}
                  onSubmit={send((d) => ({
                    action: "quote",
                    ref: row.ref,
                    value: get(d, "value"),
                    start: Number(get(d, "start")),
                    end: Number(get(d, "end")),
                    budget: Number(get(d, "budget")),
                  }))}
                >
                  <label>
                    {t("待核引文", "Claimed quotation")}
                    <textarea
                      name="value"
                      defaultValue={row.effective}
                      required
                    />
                  </label>
                  <div className={styles.grid}>
                    {[
                      ["start", t("起始（从 0 计）", "Start (0-based)"), 0],
                      [
                        "end",
                        t("结束（不含）", "End (exclusive)"),
                        Array.from(row.effective).length,
                      ],
                      ["budget", t("字符预算", "Character budget"), 800],
                    ].map(([k, title, value]) => (
                      <label key={k}>
                        {title}
                        <input
                          name={String(k)}
                          type="number"
                          defaultValue={value}
                          required
                        />
                      </label>
                    ))}
                  </div>
                  <button>{t("逐字核查", "Check exact text")}</button>
                </form>
                {state.check?.ref === row.ref && (
                  <p role="status">
                    {state.check.size} ·{" "}
                    {state.check.status === "review"
                      ? t(
                          "原文一致，仍需人工判断",
                          "Exact text. Review still required.",
                        )
                      : t(
                          "支持不足或整组超限，转人工",
                          "Insufficient support or group too long. Check manually.",
                        )}
                  </p>
                )}
              </details>
            </div>
          )}
          <details>
            <summary>{t("内部定位清单", "Internal locator list")}</summary>
            <form
              className={styles.stack}
              onSubmit={send((d) => ({
                action: "locate",
                refs: get(d, "refs").split(/\s+/),
              }))}
            >
              <label>
                {t(
                  "引用编号（每行一个，最多 500 个）",
                  "Reference IDs, one per line, up to 500",
                )}
                <textarea
                  name="refs"
                  key={doc.id}
                  defaultValue={doc.rows
                    .slice(0, 500)
                    .map((r) => r.ref)
                    .join("\n")}
                />
              </label>
              <button>{t("复验可达性", "Recheck access")}</button>
            </form>
            {state.locators && (
              <>
                <a
                  download="locators.json"
                  href={
                    "data:application/json;charset=utf-8," +
                    encodeURIComponent(JSON.stringify(state.locators, null, 2))
                  }
                >
                  {t("下载仅含定位的 JSON", "Download locator-only JSON")}
                </a>
                <div className={styles.scroller}>
                  {state.locators.map((r, n) => (
                    <button
                      key={n}
                      type="button"
                      disabled={!!r.issue}
                      onClick={() => jump(r.ref)}
                    >
                      {r.ref.slice(0, 12)} ·{" "}
                      {r.issue
                        ? t("不可达", "Unavailable")
                        : r.usable
                          ? t("可定位", "Reachable")
                          : t("待人工核对", "Manual review")}
                    </button>
                  ))}
                </div>
              </>
            )}
          </details>
        </>
      )}
    </fieldset>
  );
}
