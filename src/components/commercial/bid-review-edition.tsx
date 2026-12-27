import { useMemo, useState } from "react";
import type { Book, DocumentPreview } from "./r22-bids-data";
import {
  compareOriginals,
  type Change,
  type SourceLine,
} from "./bid-review-data";
import css from "./bid-review-tools.module.css";

const labels = {
  edited: ["同位置改写", "Edited at source"],
  added: ["新增或未匹配", "New or unmatched"],
  removed: ["移除或未匹配", "Removed or unmatched"],
  moved: ["同文移位", "Moved text"],
};
const kinds = Object.keys(labels) as Change["kind"][];

function Source({ line, label }: { line?: SourceLine; label: string }) {
  if (!line) return null;
  return (
    <div>
      <small>
        {label} #{line.line} · {line.location}
      </small>
      <div>{line.text}</div>
    </div>
  );
}

export function EditionComparison({
  previous,
  preview,
  en,
}: {
  previous: Book;
  preview: DocumentPreview;
  en: boolean;
}) {
  const t = (zh: string, eng: string) => (en ? eng : zh);
  const { changes, equal, changedFiles, addedFiles, removedFiles } = useMemo(
    () => compareOriginals(previous, preview),
    [previous, preview],
  );
  const [kind, filter] = useState<Change["kind"] | "">("");
  const [cursor, pick] = useState(0);
  const matches = kind ? changes.filter((c) => c.kind === kind) : changes;
  const current = matches[cursor];
  if (
    previous.coverage?.mode !== "originals" ||
    previous.block ||
    !previous.rows.length
  ) {
    return (
      <div className={css.caution}>
        {t(
          "旧版原件不可对照。换版前请人工核对新旧材料。",
          "Previous originals unavailable. Compare the editions manually before replacing.",
        )}
      </div>
    );
  }
  return (
    <section
      className={css.edition}
      data-preview-only=""
      aria-label={t("换版前对照", "Edition comparison")}
    >
      <strong>
        {t("换版前对照", "Edition comparison")} · {previous.lot}
      </strong>
      <small>
        {t(
          "仅对照提取结果。重名条款或跨文件变更可能分列为增删，需核对原件。",
          "Extracted items only. Repeated or cross-file text may appear as additions and removals. Check originals.",
        )}
      </small>
      {(!previous.coverage.complete || !preview.coverage.complete) && (
        <div className={css.caution}>
          {t(
            "原件或提取不完整，无法判断全部变动。",
            "Incomplete coverage. Some changes may be missing.",
          )}
        </div>
      )}
      {changedFiles.length > 0 && (
        <div>
          {t("同名原件内容变化", "Changed file digests")} ·{" "}
          {changedFiles.join("、")}
        </div>
      )}
      {addedFiles.length > 0 && (
        <div>
          {t("新增文件名", "New filenames")} · {addedFiles.join("、")}
        </div>
      )}
      {removedFiles.length > 0 && (
        <div>
          {t("未再提供的文件", "Files no longer supplied")} ·{" "}
          {removedFiles.join("、")}
        </div>
      )}
      <div>
        {t("同位置同文", "Same text and location")} {equal} ·{" "}
        {t("差异记录", "Differences")} {changes.length}
      </div>
      <div>
        {t("换版将清空整个标包进度", "All lot progress resets")} ·{" "}
        {t("已响应", "Responses")}{" "}
        {previous.rows.filter((r) => r.response).length} ·{" "}
        {t("有复核记录", "Items with review")}{" "}
        {
          previous.rows.filter(
            (r) => r.review || r.second_review || r.exception,
          ).length
        }{" "}
        · {t("标包决策", "Decision")} {previous.decision ? 1 : 0}
      </div>
      {changes.length > 0 && (
        <>
          <div className={css.summary}>
            <select
              value={kind}
              aria-label={t("差异类型", "Difference type")}
              onChange={(e) => {
                filter(e.target.value as Change["kind"] | "");
                pick(0);
              }}
            >
              <option value="">
                {t("全部差异", "All differences")} · {changes.length}
              </option>
              {kinds.map((key) => {
                const count = changes.filter((c) => c.kind === key).length;
                return (
                  count > 0 && (
                    <option value={key} key={key}>
                      {labels[key][en ? 1 : 0]} · {count}
                    </option>
                  )
                );
              })}
            </select>
            <button
              type="button"
              disabled={!cursor}
              onClick={() => pick(cursor - 1)}
            >
              {t("上个差异", "Previous difference")}
            </button>
            <button
              type="button"
              disabled={cursor + 1 >= matches.length}
              onClick={() => pick(cursor + 1)}
            >
              {t("下个差异", "Next difference")}
            </button>
          </div>
          {current && (
            <>
              <strong aria-live="polite" aria-atomic="true">
                {labels[current.kind][en ? 1 : 0]} · {cursor + 1} /{" "}
                {matches.length}
              </strong>
              <div className={css.pair}>
                <Source line={current.before} label={t("原版", "Before")} />
                <Source line={current.after} label={t("预览", "After")} />
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}
