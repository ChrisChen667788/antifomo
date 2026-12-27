"use client";
import { useEffect, useId, useRef, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { Board } from "./r22-bids-data";
import { failureText, type TeamPanelProps } from "./r21-shared";
import { ReferenceControl } from "./reference-control";
import { ReferenceInventory } from "./reference-inventory";
import styles from "./reference-migration.module.css";

type Reference = {
  book_id: string;
  lot: string;
  line: number;
  location: string;
  reason: string;
  reference_id: string | null;
};
type Preview = {
  revision: number;
  basis: string;
  plan_id: string;
  mapped: number;
  eligible: number;
  blocked: number;
  entries: Reference[];
};
type Props = Pick<TeamPanelProps, "token" | "userId" | "space" | "lang"> & {
  oid: string;
  board: Board;
  dirty: boolean;
  invalidate: (status: number, code?: string) => void;
};

const reasons: Record<string, [string, string]> = {
  missing_document: ["缺少原件或摘要", "Original or digest missing"],
  missing_location: ["缺少定位", "Location missing"],
  missing_text: ["缺少正文", "Source text missing"],
  missing_lot: ["缺少标包编码", "Lot code missing"],
  conflict_document: ["原件或清单不一致", "Original or manifest conflict"],
  conflict_line: ["条款号冲突", "Line number conflict"],
  conflict_location: ["摘录位置冲突", "Excerpt location conflict"],
};

function locationLabel(value: string, english: boolean) {
  const page = /^page:([1-9]\d*)\/line:([1-9]\d*)$/.exec(value);
  if (!page) return value;
  return english
    ? `Page ${page[1]}, line ${page[2]}`
    : `第 ${page[1]} 页 · 第 ${page[2]} 行`;
}

function valid(plan: Preview, board: Board) {
  if (
    plan.revision !== board.revision ||
    plan.basis !== board.basis ||
    !plan.plan_id ||
    typeof plan.plan_id !== "string" ||
    !Array.isArray(plan.entries) ||
    ![plan.eligible, plan.blocked, plan.mapped].every(
      (n) => Number.isSafeInteger(n) && n >= 0,
    ) ||
    plan.mapped > plan.eligible ||
    plan.entries.length !== plan.eligible + plan.blocked ||
    plan.entries.filter((entry) => entry.reason).length !== plan.blocked ||
    plan.entries.filter((entry) => !entry.reason && entry.reference_id)
      .length !== plan.mapped
  )
    return false;
  // Never render locations from a book outside the currently readable board.
  const allowed = new Map(
    board.books.filter((b) => !b.block).map((b) => [b.id, b]),
  );
  return plan.entries.every((entry) => {
    const book = allowed.get(entry.book_id);
    const line = book?.rows.find((r) => r.line === entry.line);
    if (!book || !line || book.lot.trim() !== entry.lot) return false;
    const knownLocation =
      entry.location === line.location?.trim() ||
      entry.location === "page:" + line.page + "/line:" + line.number ||
      (!!entry.reason && entry.location === "");
    return (
      knownLocation &&
      typeof entry.location === "string" &&
      typeof entry.reason === "string" &&
      (entry.reference_id === null || typeof entry.reference_id === "string")
    );
  });
}

const filters = {
  all: ["全部", "All"],
  check: ["待核", "Needs review"],
  next: ["可新增", "Unmapped"],
  mapped: ["已映射", "Mapped"],
} as const;
type Filter = keyof typeof filters;
function state(entry: Reference): Exclude<Filter, "all"> {
  return entry.reason ? "check" : entry.reference_id ? "mapped" : "next";
}

export function ReferenceMigration(props: Props) {
  const { oid, board, userId, space } = props;
  if (space.role !== "owner" || board.reference_rehearsal !== true) return null;
  return (
    <Session
      key={JSON.stringify([
        oid,
        space.space_id,
        userId,
        board.basis,
        board.revision,
        board.as_of,
        board.roles,
        props.token,
      ])}
      {...props}
    />
  );
}

function Session({ oid, board, token, lang, dirty, invalidate }: Props) {
  const i = lang === "en" ? 1 : 0;
  const t = (cn: string, en: string) => (i ? en : cn);
  const [preview, setPreview] = useState<Preview>();
  const [confirmed, setConfirmed] = useState(false);
  const [filter, select] = useState<Filter>("all");
  const [lot, pickLot] = useState("");
  const scope = useId();
  const [phase, setPhase] = useState<
    "idle" | "loading" | "saving" | "saved" | "error"
  >("idle");
  const root = useRef<HTMLDetailsElement>(null);
  const current = useRef<AbortController | null>(null);
  const note = useId();
  const url = projectPath(oid) + "/reference-preview";
  const busy = phase === "loading" || phase === "saving";

  function clear() {
    current.current?.abort();
    current.current = null;
    setPreview(undefined);
    setConfirmed(false);
    select("all");
    pickLot("");
    setPhase("idle");
  }
  useEffect(() => {
    function hide() {
      if (document.hidden) {
        clear();
        if (root.current) root.current.open = false;
      }
    }
    document.addEventListener("visibilitychange", hide);
    return () => {
      current.current?.abort();
      document.removeEventListener("visibilitychange", hide);
    };
  }, []);
  async function load(plan?: Preview) {
    if (current.current || document.hidden || !root.current?.open) return;
    if (plan && (!confirmed || dirty || plan.mapped >= plan.eligible)) return;
    const controller = new AbortController();
    current.current = controller;
    // The submission and retry buttons unmount while checking the plan.
    // Return focus to a stable element inside this disclosure.
    if (plan || phase === "error")
      root.current.querySelector("summary")?.focus();
    setPreview(undefined);
    setConfirmed(false);
    setPhase(plan ? "saving" : "loading");
    const live = () =>
      current.current === controller &&
      !controller.signal.aborted &&
      !document.hidden &&
      root.current?.open;
    try {
      const result = await commercialRequest<Preview>(url, token, {
        signal: controller.signal,
        cache: "no-store",
        ...(plan
          ? sendJSON({
              expected_revision: plan.revision,
              plan_id: plan.plan_id,
            })
          : { method: "GET" }),
      });
      if (!live()) return;
      if (!valid(result, board))
        throw new CommercialApiError(409, { code: "reference_changed" });
      setPreview(result);
      if (!plan) {
        select("all");
        pickLot("");
      } else if (!result.entries.some((entry) => entry.lot === lot)) {
        pickLot("");
      }
      setPhase(plan ? "saved" : "idle");
    } catch (err) {
      if (!live()) return;
      setPhase("error");
      if (
        err instanceof CommercialApiError &&
        [401, 403, 404, 409].includes(err.status)
      ) {
        invalidate(err.status, err.code);
      }
    } finally {
      if (current.current === controller) current.current = null;
    }
  }
  const left = preview ? preview.eligible - preview.mapped : 0;
  const lots = Array.from(
    new Set(preview?.entries.map((entry) => entry.lot).filter(Boolean)),
  );
  const rows =
    preview?.entries.filter(
      (entry) =>
        (!lot || entry.lot === lot) &&
        (filter === "all" || state(entry) === filter),
    ) ?? [];
  return (
    <details
      className={styles.panel}
      ref={root}
      onToggle={(e) => {
        if (e.currentTarget.open) void load();
        else clear();
      }}
    >
      <summary>{t("引用迁移预演", "Reference migration preview")}</summary>
      {(preview || phase !== "idle") && (
        <div className={styles.body} aria-busy={busy}>
          <p id={note}>
            {t(
              "先核对当前可读的标包，再按需检查公告、附件和正式响应。测试只记录引用关系和摘要，原文、回执和正式流程保持不变。",
              "Check visible lots first, then notices, attachments and responses as needed. Test mappings store only links and digests. Originals, receipts and live workflows stay unchanged.",
            )}
          </p>
          {busy && (
            <p role="status">
              {phase === "saving"
                ? t("正在写入测试映射…", "Saving test mappings…")
                : t("正在核对引用…", "Checking references…")}
            </p>
          )}
          {phase === "error" && (
            <div className={styles.toolbar}>
              <p role="alert">{failureText(lang, 500)}</p>
              <button type="button" onClick={() => void load()}>
                {t("重新预演", "Retry preview")}
              </button>
            </div>
          )}
          {preview && (
            <>
              <dl className={styles.totals}>
                {(
                  [
                    [t("已映射", "Mapped"), preview.mapped],
                    [t("可新增", "Unmapped"), left],
                    [t("待核", "Needs review"), preview.blocked],
                  ] as const
                ).map(([name, count]) => (
                  <div key={name}>
                    <dt>{name}</dt>
                    <dd>{count}</dd>
                  </div>
                ))}
              </dl>
              {phase === "saved" && (
                <p role="status">
                  {t(
                    "测试映射已核对。未切换正式读写。",
                    "Test mappings checked. Live paths are unchanged.",
                  )}
                </p>
              )}
              {!!preview.entries.length && (
                <>
                  <div
                    className={styles.toolbar}
                    role="group"
                    aria-label={t("筛选引用状态", "Filter reference status")}
                  >
                    {lots.length > 1 && (
                      <label className={styles.lot}>
                        {t("标包", "Lot")}
                        <select
                          value={lot}
                          onChange={(e) => {
                            pickLot(e.target.value);
                            setConfirmed(false);
                          }}
                        >
                          <option value="">{t("全部标包", "All lots")}</option>
                          {lots.map((value) => (
                            <option key={value} value={value}>
                              {value}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                    {(Object.keys(filters) as Filter[]).map((key) => (
                      <button
                        type="button"
                        key={key}
                        aria-pressed={key === filter}
                        onClick={() => {
                          if (filter !== key) setConfirmed(false);
                          select(key);
                        }}
                      >
                        {filters[key][i]}
                      </button>
                    ))}
                    <span role="status" className={styles.count}>
                      {t("显示 ", "Showing ")}
                      {rows.length} / {preview.entries.length}
                    </span>
                  </div>
                  {!!rows.length ? (
                    <ul
                      key={JSON.stringify([filter, lot])}
                      className={styles.entries}
                      aria-label={t("投标引用清单", "Bid references")}
                      tabIndex={0}
                    >
                      {rows.map((entry, n) => {
                        const reason = Object.hasOwn(reasons, entry.reason)
                          ? reasons[entry.reason]?.[i]
                          : undefined;
                        return (
                          <li key={n} data-state={state(entry)}>
                            <strong>
                              {entry.lot || t("标包待核", "Unknown lot")} · #
                              {entry.line}
                            </strong>
                            <span>
                              {locationLabel(entry.location, i === 1) ||
                                t("定位待核", "Location unknown")}
                            </span>
                            <span>{reason ?? filters[state(entry)][i]}</span>
                          </li>
                        );
                      })}
                    </ul>
                  ) : (
                    <p role="status">
                      {t(
                        "当前清单中没有此类引用。",
                        "No matching references in this list.",
                      )}
                    </p>
                  )}
                </>
              )}
              {!preview.entries.length && (
                <p>{t("当前没有可列出的引用。", "No references to show.")}</p>
              )}
              {!!left && (
                <div className={styles.actions}>
                  <p
                    id={scope}
                    className={styles.scope}
                    data-filtered={!!lot || filter !== "all"}
                  >
                    {dirty
                      ? t(
                          "请先保存当前编辑，再进行测试映射。",
                          "Save the current edits before mapping.",
                        )
                      : t(
                          "写入范围为全部标包的可新增条目，不受筛选影响。每次最多 80 条，跳过已映射和待核项。",
                          "Writes cover all eligible lots regardless of filters. Each batch adds up to 80 mappings and skips mapped or unresolved entries.",
                        )}
                  </p>
                  <label>
                    <input
                      type="checkbox"
                      aria-describedby={scope}
                      checked={confirmed}
                      disabled={dirty}
                      onChange={(e) => setConfirmed(e.currentTarget.checked)}
                    />
                    {t(
                      "我已确认当前连接的是隔离测试库",
                      "I have confirmed this is an isolated test database",
                    )}
                  </label>
                  <button
                    type="button"
                    aria-describedby={note + " " + scope}
                    disabled={!confirmed || dirty}
                    onClick={() => void load(preview)}
                  >
                    {t("新增测试映射，最多 ", "Add test mappings, up to ")}
                    {Math.min(80, left)}
                    {t(" 条", "")}
                  </button>
                </div>
              )}
              {!left && preview.blocked > 0 && (
                <p>
                  {t(
                    "剩余条目需回原标包核实，不能直接映射。",
                    "Resolve the remaining entries in their source lots.",
                  )}
                </p>
              )}
              <ReferenceInventory
                key={dirty ? "dirty" : "clean"}
                {...{ oid, board, token, lang, dirty }}
                invalidate={(status, code) => {
                  clear();
                  setPhase("error");
                  invalidate(status, code);
                }}
              />
              <ReferenceControl
                key={dirty ? "locked" : "current"}
                {...{ oid, token, invalidate }}
                disabled={busy || dirty}
                english={!!i}
              />
            </>
          )}
          <section
            className={styles.checklist}
            aria-label={t("正式切换前检查", "Before a live cutover")}
          >
            <strong>
              {t(
                "正式切换前仍需人工检查",
                "Manual checks before a live cutover",
              )}
            </strong>
            <ol>
              <li>
                {t(
                  "备份旧库和回执，先在隔离库验证恢复。",
                  "Back up the old database and receipts. Test restoration in isolation.",
                )}
              </li>
              <li>
                {t(
                  "冻结旧版写入，核对未映射项、版本和回执摘要。",
                  "Freeze legacy writes. Reconcile outstanding entries, versions and receipt digests.",
                )}
              </li>
              <li>
                {t(
                  "演练回退，保留新增记录并核对旧版可读性。",
                  "Rehearse rollback, retain new records and verify legacy reads.",
                )}
              </li>
            </ol>
          </section>
        </div>
      )}
    </details>
  );
}
