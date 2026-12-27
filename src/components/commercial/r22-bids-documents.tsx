import { useState, useRef } from "react";
import { AppIcon } from "@/components/ui/app-icon";
import type { Coverage, DocumentPreview } from "./r22-bids-data";
import { SearchGuide } from "./bid-review-citations";
import { matchesTerms, searchTerms } from "./bid-review-evidence";
import { sourceOf } from "./bid-review-data";
import tools from "./bid-review-tools.module.css";
import styles from "./r22-bids.module.css";

export type Originals = { files: File[]; manifest: string };
export type DocumentPayload = {
  documents: { filename: string; content: string }[];
  expected_files: string[];
};
const expected = (text: string) =>
  text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
function invalidName(name: string) {
  return (
    !name ||
    Array.from(name).length > 180 ||
    /[\\/:\p{C}]/u.test(name.normalize("NFKC")) ||
    name.trim() !== name ||
    name === ".." ||
    name === "."
  );
}
function duplicates(names: string[]) {
  return (
    new Set(names.map((name) => name.normalize("NFKC").toLowerCase())).size !==
    names.length
  );
}
export function validateFiles({ files, manifest }: Originals) {
  if (
    !files.length ||
    files.length > 10 ||
    files.reduce((n, f) => n + f.size, 0) > 5 * 1024 * 1024
  )
    return "bidroom_document_size";
  if (files.some((f) => !/[.](pdf|docx|xlsx)$/i.test(f.name)))
    return "bidroom_document_format";
  const names = expected(manifest);
  if (
    files.some((f) => !f.size || invalidName(f.name)) ||
    !names.length ||
    names.length > 30 ||
    names.some(invalidName)
  )
    return "bidroom_document_invalid";
  if (duplicates(names) || duplicates(files.map((f) => f.name)))
    return "bidroom_document_duplicate";
}
function encode(file: File, signal: AbortSignal) {
  return new Promise<string>((resolve, reject) => {
    signal.throwIfAborted();
    const reader = new FileReader();
    const stop = () => reader.abort();
    signal.addEventListener("abort", stop, { once: true });
    reader.onloadend = () => {
      signal.removeEventListener("abort", stop);
      const body =
        typeof reader.result === "string"
          ? reader.result.split(",")[1]
          : undefined;
      if (body && !signal.aborted) resolve(body);
      else reject(new Error("file read failed"));
    };
    reader.readAsDataURL(file);
  });
}
// Encode only for a live request. The editor never caches the bytes or native paths.
export async function encodeDocuments(
  { files, manifest }: Originals,
  signal: AbortSignal,
): Promise<DocumentPayload> {
  const documents = await Promise.all(
    files.map(async (file) => ({
      filename: file.name,
      content: await encode(file, signal),
    })),
  );
  return { documents, expected_files: expected(manifest) };
}

export function CoveragePanel({
  coverage,
  en,
}: {
  coverage: Coverage;
  en: boolean;
}) {
  const t = (zh: string, eng: string) => (en ? eng : zh);
  if (coverage.mode !== "originals")
    return (
      <small className={styles.context}>
        {t(
          "仅核对录入摘录，未核实整包原件。",
          "Excerpt only. The full document set has not been checked.",
        )}
      </small>
    );
  return (
    <section
      className={styles.coverage}
      aria-label={t("原件覆盖范围", "Original file coverage")}
      data-complete={coverage.complete}
    >
      <strong role="status">
        <AppIcon
          name={coverage.complete ? "source" : "flag"}
          width={17}
          height={17}
          aria-hidden="true"
        />
        {coverage.complete
          ? t("清单内原件已读取", "Listed files read")
          : t("原件覆盖不完整", "Incomplete original files")}{" "}
        · {coverage.files.length} {t("份", "files")} · {coverage.row_count}{" "}
        {t("项", "items")}
      </strong>
      {!!coverage.missing.length && (
        <p>
          {t("缺失文件", "Missing files")} · {coverage.missing.join(" / ")}
        </p>
      )}
      {!coverage.can_import &&
        coverage.warnings.map((warning, n) => <p key={n}>{warning}</p>)}
      {!coverage.can_import ? (
        <p>
          {t(
            "可定版范围为 1–80 项，总计 3 万字以内。请核实原件可读性及解析限制。",
            "Capture requires 1–80 readable items, up to 30,000 characters. Check file and parsing limits.",
          )}
        </p>
      ) : !coverage.complete ? (
        <p>
          {t(
            "可先建清单。补齐待核原件并换版后，才能建议参与。",
            "You can start a checklist. Replace the edition after resolving missing or uncertain content before recommending a bid.",
          )}
        </p>
      ) : (
        <small>
          {t(
            "覆盖范围仅以提供的必需清单为准，仍需人工逐项核实。",
            "Coverage applies to the supplied manifest only. Review each item.",
          )}
        </small>
      )}
      <ul>
        {coverage.files.map((file) => (
          <li key={file.filename}>
            <details>
              <summary>
                <b>{file.filename}</b> · {file.rows} {t("项", "items")} ·{" "}
                <span data-ok={file.complete}>
                  {file.complete
                    ? t("已读取", "Read")
                    : t("待核", "Check manually")}
                </span>
              </summary>
              <small>
                {file.format.toUpperCase()} · {file.version}
              </small>
              <code>SHA-256 · {file.digest}</code>
            </details>
            {file.warnings.map((warning, n) => (
              <p key={n}>{warning}</p>
            ))}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function OriginalInputs({
  draft,
  en,
  change,
  preview,
  run,
  busy,
}: {
  draft: Originals;
  en: boolean;
  change: (draft: Originals) => void;
  preview?: DocumentPreview;
  run: () => void;
  busy: boolean;
}) {
  const t = (zh: string, eng: string) => (en ? eng : zh);
  const { files, manifest } = draft;
  const names = expected(manifest);
  const selected = files.map((f) => f.name);
  const key = (name: string) => name.normalize("NFKC").toLowerCase();
  const wanted = new Set(names.map(key)),
    provided = new Set(selected.map(key));
  const missing = names.filter((n) => !provided.has(key(n)));
  const extra = selected.filter((n) => !wanted.has(key(n)));
  return (
    <section
      className={styles.documents}
      aria-label={t("原件导入", "Original documents")}
    >
      <div className={styles.manifest}>
        <div>
          <label>
            {t(
              "必需文件清单 · 每行一个完整文件名",
              "Required filenames · one per line",
            )}
            <textarea
              value={manifest}
              required
              rows={3}
              maxLength={5500}
              placeholder={t(
                "技术要求.pdf\n报价清单.xlsx",
                "Technical requirements.pdf\nPrice schedule.xlsx",
              )}
              onChange={(e) => change({ files, manifest: e.target.value })}
            />
          </label>
          <small>
            {t(
              "按公告列出 1–30 个必需文件名，含扩展名。未拿到的文件也应列上。",
              "List 1–30 filenames from the notice, including extensions and missing files.",
            )}
          </small>
        </div>
        <div>
          <label className={styles.filePicker}>
            <AppIcon name="source" width={17} height={17} aria-hidden="true" />
            {t(
              "选择原件 · PDF、DOCX、XLSX",
              "Choose originals · PDF, DOCX, XLSX",
            )}
            <input
              multiple
              type="file"
              accept=".pdf,.docx,.xlsx"
              onChange={(e) => {
                const selected = Array.from(e.target.files ?? []);
                e.target.value = "";
                if (selected.length)
                  change({ files: [...files, ...selected], manifest });
              }}
            />
          </label>
          <small>
            {t(
              "最多 10 份，合计 5 MiB。预览和定版均将原件提交至项目服务，仅选择获准共享的材料。",
              "Up to 10 files, 5 MiB total. Preview and capture send originals to the project server. Use authorised documents only.",
            )}
          </small>
        </div>
      </div>
      {files.length > 0 && (
        <ul
          className={styles.attached}
          aria-label={t("已选原件", "Selected files")}
        >
          {files.map((f, i) => (
            <li key={i}>
              <span>
                <b>{f.name.split(".").pop()?.slice(0, 5).toUpperCase()}</b>
                {f.name} · {Math.ceil(f.size / 1024)} KiB
              </span>
              <button
                type="button"
                aria-label={t("移除 ", "Remove ") + f.name}
                onClick={() =>
                  change({ files: files.filter((_, n) => n !== i), manifest })
                }
              >
                {t("移除", "Remove")}
              </button>
            </li>
          ))}
        </ul>
      )}
      {!preview &&
        names.length > 0 &&
        files.length > 0 &&
        (missing.length > 0 ||
          extra.length > 0 ||
          duplicates(names) ||
          duplicates(selected)) && (
          <div className={tools.caution} aria-live="polite">
            <strong>
              {t(
                "文件名预检，最终以原件预览为准",
                "Filename check only. Verify the preview.",
              )}
            </strong>
            {missing.length > 0 && (
              <div>
                {t("尚未选择", "Not selected")} · {missing.join("、")}
              </div>
            )}
            {extra.length > 0 && (
              <div>
                {t("清单外文件", "Not on manifest")} · {extra.join("、")}
              </div>
            )}
            {duplicates(names) && (
              <div>{t("清单有重复文件名", "Duplicate manifest names")}</div>
            )}
            {duplicates(selected) && (
              <div>{t("已选原件重名", "Duplicate selected filenames")}</div>
            )}
          </div>
        )}
      <div className={styles.docBar}>
        <button
          type="button"
          disabled={busy || !files.length || !manifest.trim()}
          className={preview ? undefined : "primary"}
          onClick={run}
        >
          {t("预览原件", "Preview originals")}
        </button>
        {files.length > 0 && (
          <span role="status">
            {files.length} / 10 {t("份", "files")} ·{" "}
            {(
              files.reduce((sum, file) => sum + file.size, 0) /
              (1024 * 1024)
            ).toFixed(2)}{" "}
            / 5 MiB
          </span>
        )}
        {files.length > 0 && (
          <button type="button" onClick={() => change({ files: [], manifest })}>
            {t("清空原件", "Clear files")}
          </button>
        )}
      </div>
      {preview && (
        <div className={styles.proofDesk}>
          <CoveragePanel coverage={preview.coverage} en={en} />
          {preview.rows.length > 0 && (
            <PreviewRows
              key={preview.coverage.checksum}
              rows={preview.rows}
              files={preview.coverage.files}
              en={en}
            />
          )}
        </div>
      )}
    </section>
  );
}

// The filter is view-only. Use all rows for the actual edition.
function PreviewRows({
  rows,
  files,
  en,
}: {
  files: Coverage["files"];
  rows: DocumentPreview["rows"];
  en: boolean;
}) {
  const [query, setQuery] = useState("");
  const [file, pick] = useState("");
  const finder = useRef<HTMLInputElement>(null);
  function clear() {
    pick("");
    setQuery("");
    finder.current?.focus();
  }
  const list = useRef<HTMLOListElement>(null);
  const hint = en ? "Find text, sheet or page" : "查找原文、工作表或页码";
  const terms = searchTerms(query);
  const names = files
    .map((f) => f.filename)
    .sort((a, b) => b.length - a.length);
  const matches = rows.flatMap((row, index) => {
    return (!file || sourceOf(row, names) === file) &&
      matchesTerms(terms, row, index + 1)
      ? [{ ...row, index }]
      : [];
  });
  return (
    <section
      className={styles.previewRows}
      data-preview-only=""
      aria-label={en ? "Review source text" : "核对原文"}
    >
      <div className={styles.previewTools}>
        {files.length > 1 && (
          <select
            aria-label={en ? "Filter preview by file" : "按原件筛选预览"}
            value={file}
            onChange={(e) => {
              pick(e.target.value);
              if (list.current) list.current.scrollTop = 0;
            }}
          >
            <option value="">{en ? "All files" : "全部原件"}</option>
            {files.map((f) => (
              <option key={f.filename} value={f.filename}>
                {f.filename}
              </option>
            ))}
          </select>
        )}
        <div className={styles.search}>
          <AppIcon name="search" aria-hidden="true" width={16} height={16} />
          <input
            ref={finder}
            aria-label={hint}
            placeholder={hint + (en ? " · #item" : " · #序号")}
            value={query}
            type="search"
            onChange={(e) => {
              setQuery(e.target.value);
              if (list.current) list.current.scrollTop = 0;
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                e.preventDefault();
                list.current?.focus();
              }
              if (
                e.key === "Escape" &&
                (query || file) &&
                !e.nativeEvent.isComposing
              ) {
                e.stopPropagation();
                e.preventDefault();
                clear();
              }
            }}
          />
        </div>
        <span role="status">
          {matches.length} / {rows.length}
        </span>
      </div>
      <SearchGuide en={en} preview />
      {(terms.length > 0 || !!file) && (
        <small>
          {en
            ? "Only the preview is filtered. All items will be captured."
            : "筛选仅影响预览，建清单时保留全部条款。"}
        </small>
      )}
      {matches.length ? (
        <ol
          ref={list}
          tabIndex={0}
          aria-label={en ? "Extracted items" : "解析预览"}
          className={styles.docPreview}
        >
          {matches.map((row) => (
            <li key={row.index}>
              <span className={styles.ordinal} aria-hidden="true">
                {String(row.index + 1).padStart(2, "0")}
              </span>
              <div>
                <small>{row.location}</small>
                <p>{row.text}</p>
              </div>
            </li>
          ))}
        </ol>
      ) : (
        <p className={styles.emptyPreview}>
          {en ? "No matching items." : "没有符合条件的条款。"}
          <button type="button" onClick={clear}>
            {en ? "Clear search" : "清除搜索"}
          </button>
        </p>
      )}
    </section>
  );
}
