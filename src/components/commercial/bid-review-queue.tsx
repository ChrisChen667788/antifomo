import { BidShift } from "./bid-review-shift";
import type { EvidenceIndex } from "./bid-review-evidence";
import { useState } from "react";
import {
  type Board,
  type Book,
  type Entry,
  proofName,
  localTime,
} from "./r22-bids-data";
import {
  type Queue,
  inQueue,
  queues,
  queueLabels,
  nextOpen,
  originalNames,
  sourceOf,
  proofGap,
  proofRisk,
} from "./bid-review-data";
import css from "./bid-review-tools.module.css";

type Scope = {
  en: boolean;
  book: Book;
  open: (row: Entry) => void;
};
export function ReviewQueue({
  en,
  book,
  board,
  userId,
  rows,
  shown,
  open,
  queue,
  choose,
  back,
  resume,
  references,
  activeFilter,
}: Scope & {
  board: Board;
  userId: string;
  rows: Entry[];
  shown?: Entry;
  queue: Queue | "";
  choose: (queue: Queue | "") => void;
  back?: () => void;
  resume?: Entry;
  references: EvidenceIndex;
  activeFilter: boolean;
}) {
  const t = (zh: string, english: string) => (en ? english : zh);
  const files = originalNames(book.coverage);
  const openRows = rows.filter((r) => r.status !== "accepted");
  const visible = new Set(rows);
  const hidden = book.rows.filter(
    (r) => !visible.has(r) && r.status !== "accepted",
  );
  const next = nextOpen(rows, shown);
  const first = openRows[0];
  const wraps = next && shown && rows.indexOf(next) < rows.indexOf(shown);
  const position = (r: Entry) =>
    "#" + r.line + " · " + (r.location ?? r.page + "." + r.number);
  return (
    <section
      className={css.queue}
      aria-label={t("待核条款导航", "Outstanding requirements")}
    >
      <div className={css.summary}>
        <select
          aria-label={t("全包核对队列", "Lot review queue")}
          value={queue}
          data-active={!!queue}
          onChange={(e) => choose(e.target.value as Queue | "")}
        >
          <option value="">{t("全部核对项", "All review queues")}</option>
          {queues.map((k) => {
            const total = book.rows.filter((r) =>
              inQueue(k, r, book, board, userId, files, references),
            ).length;
            return (
              <option key={k} value={k}>
                {queueLabels[k][en ? 1 : 0]} · {total}
              </option>
            );
          })}
        </select>
        <span aria-live="polite" aria-atomic="true">
          {t("当前待核", "Open in view")} <b>{openRows.length}</b>
          {" · "}
          {t("全包待核", "Open in lot")}{" "}
          <b>{openRows.length + hidden.length}</b>
        </span>
        {first && (
          <button
            type="button"
            title={position(first)}
            onClick={() => open(first)}
          >
            {t("首个待核", "First open")} #{first.line}
          </button>
        )}
        {next && next !== first && (
          <button
            type="button"
            title={position(next)}
            onClick={() => open(next)}
          >
            {wraps ? t("回到待核", "Wrap to open") : t("下个待核", "Next open")}{" "}
            #{next.line}
          </button>
        )}
        {hidden.length > 0 && (
          <button
            type="button"
            title={position(hidden[0])}
            onClick={() => open(hidden[0])}
          >
            {t("查看筛选外待核", "Open outside filters")} · {hidden.length}
          </button>
        )}
        {back && (
          <button type="button" onClick={back}>
            {t("返回原筛选", "Restore previous view")}
          </button>
        )}
        <BidShift
          key={JSON.stringify([
            board.revision,
            board.as_of,
            book.id,
            book.sha256,
            book.block,
            board.closed,
          ])}
          {...{ board, book, en, references, rows, open, activeFilter }}
        />
        {resume && (
          <button
            type="button"
            onClick={() => open(resume)}
            title={position(resume)}
          >
            {t("继续核对", "Resume item")} #{resume.line}
          </button>
        )}
      </div>
      {queue && (
        <small>
          {t(
            "队列数字按全包统计，当前列表同时应用其他筛选。",
            "Queue counts cover the lot. Other filters also apply to the list.",
          )}
        </small>
      )}
    </section>
  );
}
export function ReadingContext({
  en,
  book,
  entry,
  open,
}: Scope & { entry: Entry }) {
  const [expanded, expand] = useState(false);
  const t = (zh: string, english: string) => (en ? english : zh);
  const files = originalNames(book.coverage);
  const source = sourceOf(entry, files);
  const file = book.coverage?.files.find((f) => f.filename === source);
  const gaps = proofGap(entry);
  const missing =
    entry.interpretation?.mode === "any"
      ? t("至少核对一种", "Check one alternative")
      : t("待补或需区分的证明", "Missing or duplicate references");
  const index = book.rows.indexOf(entry);
  // Do not bridge an unknown or different original, even inside a filtered list.
  const neighbors = [book.rows[index - 1], book.rows[index + 1]].filter(
    (r) => r && (!files.length || (!!source && sourceOf(r, files) === source)),
  );
  return (
    <>
      {(gaps.length > 0 || proofRisk(entry, book)) && (
        <div className={css.caution}>
          {gaps.length > 0 && (
            <div>
              {missing} ·{" "}
              {gaps.map((k) => proofName(k, en)).join(en ? ", " : "、")}
            </div>
          )}
          {proofRisk(entry, book) && (
            <div>
              {t(
                "证明有效期未覆盖投标截止，请核对续期材料",
                "Proof expires by closing. Check renewal evidence.",
              )}{" "}
              · {localTime(entry.response?.valid_to, en)}
            </div>
          )}
        </div>
      )}
      {book.coverage?.mode === "originals" && !file ? (
        <div className={css.caution}>
          {t(
            "无法定位原件，请在原件清单中复核。",
            "Source unmatched. Check the manifest.",
          )}
        </div>
      ) : (
        !!neighbors.length && (
          <div className={css.context}>
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => expand(!expanded)}
            >
              {expanded
                ? t("收起上下文", "Hide context")
                : file
                  ? t("查看同一原件上下文", "Show source context")
                  : t("查看相邻摘录", "Show nearby excerpts")}
            </button>
            {expanded && (
              <>
                {file && (
                  <small>
                    {file.filename} · {file.version} ·{" "}
                    {t("仅显示提取的相邻条款", "Adjacent extracted items only")}
                  </small>
                )}
                {neighbors.map((r) => (
                  <button type="button" key={r.line} onClick={() => open(r)}>
                    <strong>
                      {r === book.rows[index - 1]
                        ? t("前一项", "Prior item")
                        : t("后一项", "Following item")}{" "}
                      #{r.line}
                    </strong>
                    <small>{r.location ?? r.page + "." + r.number}</small>
                    <span>{r.text}</span>
                  </button>
                ))}
              </>
            )}
          </div>
        )
      )}
    </>
  );
}
