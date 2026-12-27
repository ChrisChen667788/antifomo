import { useRef, useState } from "react";
import type { Board, Book, Entry } from "./r22-bids-data";
import type { EvidenceIndex } from "./bid-review-evidence";
import { inQueue, originalNames } from "./bid-review-data";
import css from "./bid-review-tools.module.css";

const followups = {
  noncompliant: [
    "售前与负责人 · 核查硬性条件偏差，暂停承诺",
    "Presales and lead · Resolve mandatory gaps before promising",
  ],
  expired: [
    "响应人 · 更换过期证明并重新送审",
    "Owner · Replace expired proof and resubmit",
  ],
  returned: [
    "响应人 · 核对退回原因并修订响应",
    "Owner · Check return reasons and revise the response",
  ],
  overdue: [
    "负责人 · 追踪逾期响应或重新分工",
    "Lead · Follow up or reassign overdue work",
  ],
  reassign: [
    "负责人 · 核对原分工的授权并重新指派",
    "Lead · Recheck access and reassign",
  ],
  unassigned: [
    "销售与售前 · 判读要求并明确响应人",
    "Sales and presales · Classify and assign an owner",
  ],
  clarify: [
    "销售与负责人 · 取得并登记书面澄清",
    "Sales and lead · Obtain and record written clarification",
  ],
  respond: [
    "响应人 · 补齐响应和证据后送审",
    "Owner · Complete the response and submit evidence",
  ],
  exception: [
    "法务 · 核实偏差是否可接受及适用范围",
    "Legal · Review the proposed variance and its scope",
  ],
  review: [
    "售前或负责人 · 独立复核原件与响应",
    "Presales or lead · Independently compare sources and response",
  ],
  second_review: [
    "另一位售前或负责人 · 完成独立二审",
    "Another presales reviewer or lead · Perform second review",
  ],
  unknown: [
    "负责人 · 刷新并核实条款状态",
    "Lead · Refresh and verify item status",
  ],
} as const;
const checks = {
  differing: [
    "售前 · 同编号响应存在差异，回查有效期、引文与偏差",
    "Presales · Compare expiry, quotes and variance for shared references",
  ],
  missing: [
    "响应人 · 核实缺项与重复证明",
    "Owner · Check missing or duplicate references",
  ],
  expires: [
    "响应人 · 核查截至投标截止时的有效性",
    "Owner · Recheck proof validity at closing",
  ],
  unlocated: ["售前 · 重新定位原件", "Presales · Locate the missing original"],
  deadline: [
    "负责人 · 跟进 24 小时内到期的分工",
    "Lead · Follow up on work due within 24 hours",
  ],
} as const;

// The clipboard is a strict allowlist. No concatenated field that can carry
// a customer, filename, actor, reference, price, free-text reason or query.
export function shiftReport(
  board: Board,
  book: Book,
  visible: Entry[],
  filtered: boolean,
  en: boolean,
  index: EvidenceIndex,
) {
  const t = (cn: string, english: string) => (en ? english : cn);
  if (book.block || board.closed || !board.books.includes(book)) return;
  const showing = new Set(visible);
  const rows = book.rows.filter((r) => !filtered || showing.has(r));
  const selected = new Set(rows);
  const open = (r: Entry) => r.status !== "accepted";
  const allOpen = book.rows.filter(open).length;
  const active = rows.filter(open);
  const statusRows = new Map<keyof typeof followups, Entry[]>();
  for (const row of active) {
    const status = Object.hasOwn(followups, row.status)
      ? (row.status as keyof typeof followups)
      : "unknown";
    const matched = statusRows.get(status);
    if (matched) matched.push(row);
    else statusRows.set(status, [row]);
  }
  const groups = (Object.keys(followups) as (keyof typeof followups)[]).flatMap(
    (k) => {
      const items = statusRows.get(k);
      return items ? [{ label: followups[k][en ? 1 : 0], items }] : [];
    },
  );
  const files = originalNames(book.coverage);
  const warnings = (Object.keys(checks) as (keyof typeof checks)[]).flatMap(
    (k) => {
      const items = rows.filter((r) =>
        inQueue(k, r, book, board, "", files, index),
      );
      return items.length ? [{ label: checks[k][en ? 1 : 0], items }] : [];
    },
  );
  const blockers: string[] = [];
  const scope: string[] = [];
  if (book.coverage?.mode !== "originals")
    scope.push(
      t(
        "仅摘录，售前需另核原件完整性",
        "Excerpts only. Presales must verify the full originals separately.",
      ),
    );
  else if (!book.coverage.complete)
    blockers.push(
      t(
        "原件或提取不全，售前补件并核实未读部分",
        "Incomplete originals or extraction. Presales to obtain and check missing material.",
      ),
    );
  if (book.limits?.some((r) => r.exceeded))
    blockers.push(
      t(
        "全包偏差超限，法务与负责人需复查",
        "Lot variance limit exceeded. Legal and lead to recheck.",
      ),
    );
  if (
    !book.rows.some((r) => r.category === "required" || r.category === "scored")
  )
    blockers.push(
      t(
        "未确认硬性资格或评分项，售前核对分类",
        "No confirmed mandatory or scored requirement. Presales to check classification.",
      ),
    );
  if (allOpen > 0)
    blockers.push(
      t("全包仍有待核条款", "The lot still has outstanding requirements."),
    );
  if (book.decision && !book.decision_live)
    blockers.push(
      t(
        "原决策已失效，负责人核实依据",
        "Decision no longer current. Lead to check the evidence.",
      ),
    );
  if (!book.ready && !blockers.length)
    blockers.push(
      t(
        "标包尚未就绪，请刷新核对状态",
        "Lot not ready. Refresh and verify its status.",
      ),
    );
  if (book.decision_live && book.decision && !book.decision.proceed)
    scope.push(
      t(
        "已有不参与决定，负责人确认后续安排",
        "A no-bid decision exists. Lead to confirm follow-up.",
      ),
    );
  else if (!blockers.length) {
    if (book.packet && book.decision_live)
      scope.push(
        book.receipt
          ? t(
              "已有交接回执，请复查适用范围",
              "Handoff acknowledged. Check its scope.",
            )
          : t(
              "待另一位成员核对交接清单",
              "Another member should verify the handoff manifest.",
            ),
      );
    else
      scope.push(
        t(
          "请负责人核对标包决策与交接状态",
          "Lead to check the lot decision and handoff status.",
        ),
      );
  }
  const counts =
    t("范围内待核", "Open in scope") +
    " " +
    active.length +
    " / " +
    rows.length +
    " · " +
    t("全包待核", "Open in lot") +
    " " +
    allOpen +
    " / " +
    book.rows.length;
  const outside =
    t("范围外待核", "Open outside scope") + " " + (allOpen - active.length);
  const hiddenConflicts = book.rows.filter(
    (r) =>
      !selected.has(r) &&
      inQueue("differing", r, book, board, "", files, index),
  ).length;
  const differences =
    t("范围外同编号差异项", "Reference differences outside scope") +
    " " +
    hiddenConflicts;
  const range = filtered
    ? t("仅当前筛选", "Filtered items only")
    : t("整个标包", "Entire lot");
  const disclaimer = t(
    "内部交班，仅供核对。未审批、未发送。",
    "Internal shift notes. Review only. No approval or sending.",
  );
  const whole = t("全包状态", "Lot status");
  const next = t("分工建议", "Suggested next steps");
  const advisory = t("另行核查，可与待办重复", "Advisory checks, may overlap");
  const bullets = (values: { label: string; items: Entry[] }[]) =>
    values.map(
      ({ label, items }) =>
        label +
        " · " +
        items
          .filter((r) => Number.isSafeInteger(r.line) && r.line > 0)
          .map((r) => "#" + r.line)
          .join(", "),
    );
  const revision = Number.isSafeInteger(board.revision)
    ? "r" + board.revision
    : "";
  const text = [
    disclaimer,
    range + " · " + revision,
    counts,
    ...(filtered ? [outside, differences] : []),
    whole,
    ...blockers,
    ...scope,
    ...(groups.length ? [next, ...bullets(groups)] : []),
    ...(warnings.length ? [advisory, ...bullets(warnings)] : []),
  ].join("\n");
  return {
    range,
    disclaimer,
    counts,
    outside,
    differences,
    groups,
    warnings,
    blockers,
    scope,
    text,
    revision,
    whole,
    next,
    advisory,
    empty: !rows.length,
  };
}

function CopyNotes({ text, en }: { text: string; en: boolean }) {
  const [state, set] = useState<"copying" | "done" | "manual">();
  const field = useRef<HTMLTextAreaElement>(null);
  async function copy() {
    if (document.hidden || !field.current?.isConnected) return;
    set("copying");
    try {
      await navigator.clipboard.writeText(text);
      set("done");
    } catch {
      set("manual");
      if (!document.hidden && field.current?.isConnected) {
        field.current.focus();
        field.current.select();
      }
    }
  }
  return (
    <div className={css.locator}>
      <textarea
        readOnly
        rows={5}
        value={text}
        ref={field}
        onFocus={(e) => e.target.select()}
        aria-label={en ? "Shift note preview" : "交班摘要预览"}
      />
      <div className={css.summary}>
        <button
          type="button"
          disabled={state === "copying"}
          onClick={() => void copy()}
        >
          {en ? "Copy internal notes" : "复制内部摘要"}
        </button>
        <span role="status">
          {state === "done"
            ? en
              ? "Shift notes copied"
              : "已复制交班摘要"
            : state === "manual"
              ? en
                ? "Copy blocked. Copy the selected notes manually."
                : "复制受限，请手动复制已选摘要。"
              : state === "copying"
                ? en
                  ? "Copying"
                  : "复制中"
                : ""}
        </span>
      </div>
    </div>
  );
}

export function BidShift({
  board,
  book,
  rows,
  references,
  en,
  open,
  activeFilter,
}: {
  board: Board;
  book: Book;
  rows: Entry[];
  references: EvidenceIndex;
  en: boolean;
  open: (row: Entry) => void;
  activeFilter: boolean;
}) {
  const [expanded, expand] = useState(false);
  const [visible, choose] = useState(false);
  const t = (cn: string, english: string) => (en ? english : cn);
  if (book.block || board.closed || !book.rows.length) return null;
  const report = expanded
    ? shiftReport(board, book, rows, visible && activeFilter, en, references)
    : null;
  return (
    <>
      <button
        type="button"
        aria-expanded={expanded}
        onClick={() => expand(!expanded)}
      >
        {t("交班摘要", "Shift notes")}
      </button>
      {report && (
        <section
          className={css.shift}
          aria-label={t("内部投标交班", "Internal bid shift")}
        >
          <div className={css.summary}>
            <strong>
              {report.range} · {report.revision}
            </strong>
            {activeFilter && (
              <button
                type="button"
                aria-pressed={visible}
                onClick={() => choose(!visible)}
              >
                {t("仅看当前筛选", "Use filtered items")}
              </button>
            )}
          </div>
          <small>
            {report.disclaimer}{" "}
            {t(
              "岗位按条款状态建议，复制仅含序号、修订号、统计和固定说明。",
              "Roles follow item status. Copied notes contain only item numbers, revision, counts and fixed labels.",
            )}
          </small>
          <div aria-live="polite" aria-atomic="true">
            {report.counts}
            {visible && activeFilter && (
              <>
                {" "}
                · {report.outside} · {report.differences}
              </>
            )}
          </div>
          <strong>{report.whole}</strong>
          {[...report.blockers, ...report.scope].map((reason) => (
            <div key={reason}>{reason}</div>
          ))}
          {report.empty && (
            <p>
              {t(
                "当前筛选没有条款，请切换到整个标包。",
                "No matching items. Switch to the entire lot.",
              )}
            </p>
          )}
          {[
            { title: report.next, groups: report.groups },
            { title: report.advisory, groups: report.warnings },
          ].map(({ title, groups }) => {
            return (
              groups.length > 0 && (
                <div className={css.shiftGroups} key={title}>
                  <strong>{title}</strong>
                  {groups.map(({ label, items }) => (
                    <div key={label} className={css.related}>
                      <span>
                        {label} · {items.length}
                      </span>
                      <div className={css.summary}>
                        {items.length <= 8 ? (
                          items.map((row) => (
                            <button
                              key={row.line}
                              type="button"
                              aria-label={label + " #" + row.line}
                              onClick={() => open(row)}
                            >
                              #{row.line}
                            </button>
                          ))
                        ) : (
                          <>
                            <button
                              type="button"
                              aria-label={label + " #" + items[0].line}
                              onClick={() => open(items[0])}
                            >
                              {t("首项", "First item")} #{items[0].line}
                            </button>
                            <select
                              aria-label={label}
                              value=""
                              onChange={(e) => {
                                const row = items.find(
                                  (r) => String(r.line) === e.target.value,
                                );
                                if (row) open(row);
                              }}
                            >
                              <option value="" disabled>
                                {t("选择条款", "Choose item")}
                              </option>
                              {items.map((row) => (
                                <option key={row.line} value={row.line}>
                                  #{row.line}
                                </option>
                              ))}
                            </select>
                          </>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )
            );
          })}
          {!report.empty && (
            <CopyNotes text={report.text} key={report.text} en={en} />
          )}
        </section>
      )}
    </>
  );
}
