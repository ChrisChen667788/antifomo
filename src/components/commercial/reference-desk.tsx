"use client";

import { useState, useRef, useEffect } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import styles from "./reference-migration.module.css";

type Row = {
  kind: string;
  ref: string;
  document: string;
  text: string;
  line: number | null;
  page?: number;
  location: string;
  lot: string;
  text_digest: string;
  assigned: boolean;
  actions?: { kind: string; id: string }[];
  event: {
    action: string;
    sequence: number;
    processed: number;
    total: number;
  } | null;
};
type Dispute = {
  key: string;
  lot: string;
  line: number;
  text: string;
  decision: { state?: string; by?: string; choice?: string };
  options: {
    file: string;
    digest: string;
    matches: boolean;
    from: number;
    to: number;
    location: string;
  }[];
};
type Plan = {
  revision: number;
  snapshot: string;
  entries: Row[];
  disputes: Dispute[];
  can_rebuild: boolean;
  index_verified: boolean;
};
type Selection = {
  text: string;
  start: number;
  end: number;
  selection: string;
  ref: string;
};

export function ReferenceDesk({
  token,
  oid,
  en,
  admin,
  userId,
  dirty,
  invalidate,
}: {
  token: string;
  oid: string;
  en: boolean;
  admin: boolean;
  userId: string;
  dirty: boolean;
  invalidate: (status: number, code?: string) => void;
}) {
  const t = (zh: string, eng: string) => (en ? eng : zh);
  const [plan, setPlan] = useState<Plan>();
  const [choice, setChoice] = useState("");
  const [selection, pick] = useState<Selection>();
  const [filter, setFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [note, setNote] = useState("");
  const [range, setRange] = useState(["1", ""]);
  const [seq, setSeq] = useState("");
  const [command, stage] = useState<{
    action: string;
    target: string;
    choice?: string;
    sequence?: number;
  }>();
  const request = useRef<AbortController | null>(null);
  const labels: Record<string, string> = {
    propose: t("提交候选", "Propose"),
    uncertain: t("无法确认", "Unresolved"),
    approve: t("独立确认", "Approve"),
    retract: t("撤回裁决", "Retract"),
    correct: t("记录更正", "Correction"),
    withdraw: t("撤回材料", "Withdraw"),
    resume: t("继续处理", "Resume"),
    rebuild: t("重建项目索引", "Rebuild index"),
    pending: t("待复核", "Pending"),
    approved: t("已确认", "Approved"),
    bid: t("标包条款", "Lot clause"),
    formal_clause: t("正式要求", "Requirement"),
    formal_proof: t("响应证明", "Proof"),
    notice_span: t("公告", "Notice"),
    notice_attachment: t("附件", "Attachment"),
  };
  useEffect(() => () => request.current?.abort(), []);
  function clear() {
    request.current?.abort();
    request.current = null;
    setBusy(false);
    setFailed(false);
    setPlan(undefined);
    pick(undefined);
    setChoice("");
    setFilter("");
    stage(undefined);
    setNote("");
    setSeq("");
    setRange(["1", ""]);
  }
  async function load(action: "read" | "apply" | "refresh", row?: Row) {
    if (request.current || dirty) return;
    const current = new AbortController();
    request.current = current;
    setBusy(true);
    setFailed(false);
    pick(undefined);
    try {
      const cfg = { cache: "no-store" as const, signal: current.signal };
      if (action === "read" && row) {
        const opened = await commercialRequest<Selection>(
          projectPath(oid) + "/reference-read",
          token,
          {
            ...cfg,
            ...sendJSON({
              ref: row.ref,
              start: Number(range[0]) - 1,
              end: Number(range[1]) || Array.from(row.text).length,
              expected_text: row.text_digest,
              ...(row.page ? { page: row.page } : {}),
            }),
          },
        );
        if (!current.signal.aborted) pick(opened);
      } else {
        const result = await commercialRequest<Plan>(
          projectPath(oid) + "/reference-ledger",
          token,
          {
            ...cfg,
            ...(action === "apply" && plan && command
              ? sendJSON({
                  ...command,
                  expected_revision: plan.revision,
                  snapshot: plan.snapshot,
                  reason: note.trim(),
                  idempotency_key: crypto.randomUUID(),
                })
              : {}),
          },
        );
        if (!current.signal.aborted) {
          setPlan(result);
          setNote("");
          stage(undefined);
          setSeq("");
        }
      }
    } catch (e) {
      if (current.signal.aborted) return;
      clear();
      setFailed(true);
      if (e instanceof CommercialApiError && [401, 403].includes(e.status))
        invalidate(e.status, e.code);
    } finally {
      if (request.current === current) {
        request.current = null;
        setBusy(false);
      }
    }
  }
  const visible =
    plan?.entries.filter((r) =>
      [r.lot, r.location, r.text, labels[r.kind]]
        .join(" ")
        .toLowerCase()
        .includes(filter.trim().toLowerCase()),
    ) ?? [];
  const row = visible.find((r) => r.ref === choice) ?? visible[0];
  const others =
    plan?.entries.filter((r) => r.document === row?.document) ?? [];
  const chars = Array.from(row?.text ?? "");
  const valid =
    Number.isInteger(+range[0]) &&
    +range[0] > 0 &&
    (!range[1] ||
      (Number.isInteger(+range[1]) &&
        +range[1] >= +range[0] &&
        +range[1] <= chars.length)) &&
    +range[0] <= chars.length;
  function selectText(node: HTMLElement) {
    const selection = window.getSelection();
    if (!row || !selection?.rangeCount || selection.isCollapsed) return;
    const range = selection.getRangeAt(0);
    if (!node.contains(range.commonAncestorContainer)) return;
    const prefix = range.cloneRange();
    prefix.selectNodeContents(node);
    prefix.setEnd(range.startContainer, range.startOffset);
    const start = Array.from(prefix.toString()).length;
    const end = start + Array.from(range.toString()).length;
    if (end > start && end <= chars.length)
      setRange([String(start + 1), String(end)]);
  }
  const title = (r: Row) =>
    [
      labels[r.kind],
      r.lot,
      r.page ? t("第 " + r.page + " 页", "Page " + r.page) : "",
      r.line
        ? "#" + r.line
        : r.location === "0"
          ? t("首段", "Opening")
          : r.location,
    ]
      .filter(Boolean)
      .join(" · ");
  return (
    <details
      className={styles.panel}
      onToggle={(e) => {
        if (e.currentTarget.open) void load("refresh");
        else clear();
      }}
    >
      <summary>{t("原文定位与影响范围", "Source reader and impact")}</summary>
      <fieldset
        className={styles.body}
        disabled={busy || dirty}
        aria-busy={busy}
      >
        <div className={styles.actions}>
          <button type="button" onClick={() => void load("refresh")}>
            {t("更新清单", "Refresh")}
          </button>
          <span role="status">
            {dirty
              ? t("先保存标包修改", "Save the lot first")
              : busy
                ? t("正在复核来源…", "Rechecking sources…")
                : plan?.index_verified
                  ? t("索引已核实", "Verified index")
                  : plan
                    ? t(
                        "按当前可读材料展示，索引待核",
                        "Live sources only · index unverified",
                      )
                    : ""}
          </span>
          {admin && plan?.can_rebuild && !plan.index_verified && (
            <button
              type="button"
              onClick={() =>
                stage({ target: plan.snapshot, action: "rebuild" })
              }
            >
              {labels.rebuild}
            </button>
          )}
        </div>
        {failed && (
          <p role="alert">
            {t(
              "来源、版本或权限已变化，请重新读取清单。",
              "Check the version and permissions, then refresh.",
            )}
          </p>
        )}
        {plan?.disputes.map((d) => (
          <div key={d.key} className={styles.control}>
            <strong>
              {d.lot} · #{d.line} ·{" "}
              {labels[d.decision.state ?? ""] ??
                t("同名附件", "Duplicate name")}
            </strong>
            <p>{d.text}</p>
            <div className={styles.files}>
              {d.options.map((f) => (
                <div key={f.digest}>
                  <p>
                    {f.file} · {f.location}
                  </p>
                  <p>
                    #{f.from}–{f.to} · <code>{f.digest.slice(0, 12)}</code>
                  </p>
                  {f.matches ? (
                    <button
                      type="button"
                      onClick={() =>
                        stage({
                          action: "propose",
                          choice: f.digest,
                          target: d.key,
                        })
                      }
                    >
                      {labels.propose}
                    </button>
                  ) : (
                    t("与清单行号不符", "Line mismatch")
                  )}
                </div>
              ))}
            </div>
            <div className={styles.actions}>
              {admin &&
                d.decision.state === "pending" &&
                d.decision.by !== userId && (
                  <button
                    type="button"
                    onClick={() => stage({ action: "approve", target: d.key })}
                  >
                    {labels.approve} · {d.decision.choice?.slice(0, 12)}
                  </button>
                )}
              {["uncertain", "retract"].map((a) => (
                <button
                  key={a}
                  type="button"
                  onClick={() => stage({ action: a, target: d.key })}
                >
                  {labels[a]}
                </button>
              ))}
            </div>
          </div>
        ))}
        {plan && !plan.entries.length && (
          <p>
            {t(
              "暂无可读映射。请先在引用迁移预演中核对来源。",
              "No readable mappings. Check the migration preview first.",
            )}
          </p>
        )}
        {plan && plan.entries.length > 0 && (
          <>
            <label>
              {t("查找标包或原文", "Search lots and text")}
              <input
                type="search"
                value={filter}
                onChange={(e) => {
                  setFilter(e.target.value);
                  pick(undefined);
                  stage(undefined);
                  setRange(["1", ""]);
                }}
              />
            </label>
            {row ? (
              <div className={styles.reader}>
                <div className={styles.results}>
                  {visible.map((r) => (
                    <button
                      type="button"
                      aria-pressed={r.ref === row.ref}
                      key={r.ref}
                      onClick={() => {
                        setChoice(r.ref);
                        setRange(["1", ""]);
                        pick(undefined);
                        stage(undefined);
                        setSeq("");
                      }}
                    >
                      <strong>{title(r)}</strong>
                      <span>
                        {r.event
                          ? labels[r.event.action]
                          : Array.from(r.text).slice(0, 55).join("")}
                      </span>
                    </button>
                  ))}
                </div>
                <div className={styles.control}>
                  <strong>{title(row)}</strong>
                  {row.event ? (
                    <p role="status">
                      {labels[row.event.action]} · {row.event.processed} /{" "}
                      {row.event.total}
                    </p>
                  ) : (
                    <>
                      <p
                        className={styles.extract}
                        onPointerUp={(e) => selectText(e.currentTarget)}
                        onKeyUp={(e) => selectText(e.currentTarget)}
                      >
                        {selection?.ref === row.ref ? (
                          <>
                            {chars.slice(0, selection.start).join("")}
                            <mark>{selection.selection}</mark>
                            {chars.slice(selection.end).join("")}
                          </>
                        ) : (
                          row.text
                        )}
                      </p>
                      <div className={styles.actions}>
                        {[t("首字", "From"), t("末字", "To")].map(
                          (label, i) => (
                            <label key={label}>
                              {label}
                              <input
                                type="number"
                                min="1"
                                max={chars.length}
                                placeholder={String(chars.length)}
                                value={range[i]}
                                onChange={(e) => {
                                  setRange(
                                    range.map((s, k) =>
                                      k === i ? e.target.value : s,
                                    ),
                                  );
                                  pick(undefined);
                                }}
                              />
                            </label>
                          ),
                        )}
                        <button
                          type="button"
                          disabled={!valid}
                          onClick={() => void load("read", row)}
                        >
                          {t("复核选段", "Check selection")}
                        </button>
                      </div>
                    </>
                  )}
                  <strong>
                    {t("同一原件的关联项", "Same source")} · {others.length}
                  </strong>
                  <ul className={styles.related}>
                    {others.map((o) => (
                      <li key={o.ref}>
                        <button
                          type="button"
                          aria-current={
                            o.ref === row.ref ? "location" : undefined
                          }
                          onClick={() => {
                            setFilter("");
                            setChoice(o.ref);
                            setRange(["1", ""]);
                            pick(undefined);
                            stage(undefined);
                            setSeq("");
                          }}
                        >
                          {title(o)}
                        </button>{" "}
                        {o.assigned ? t(" · 已分派", " · Assigned") : ""}{" "}
                        {o.actions?.length
                          ? t(" · 客户行动 ", " · Deal actions ") +
                            o.actions.length
                          : ""}
                      </li>
                    ))}
                  </ul>
                  {admin && (
                    <div className={styles.actions}>
                      {row.event && row.event.processed < row.event.total ? (
                        <button
                          type="button"
                          onClick={() =>
                            stage({
                              target: row.ref,
                              action: "resume",
                              sequence: row.event!.sequence,
                            })
                          }
                        >
                          {labels.resume}
                        </button>
                      ) : (
                        <>
                          <label>
                            {t("来源修订序号", "Source sequence")}
                            <input
                              type="number"
                              min={(row.event?.sequence ?? 0) + 1}
                              value={seq}
                              onChange={(e) => {
                                setSeq(e.target.value);
                                stage(undefined);
                              }}
                            />
                          </label>
                          {["correct", "withdraw"].map((a) => (
                            <button
                              type="button"
                              key={a}
                              disabled={
                                !Number.isSafeInteger(+seq) ||
                                +seq <= (row.event?.sequence ?? 0)
                              }
                              onClick={() =>
                                stage({
                                  action: a,
                                  target: row.ref,
                                  sequence: +seq,
                                })
                              }
                            >
                              {labels[a]}
                            </button>
                          ))}
                        </>
                      )}
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <p>{t("没有匹配的引用", "No matches")}</p>
            )}
          </>
        )}
        {command && (
          <div className={styles.control}>
            <strong>
              {labels[command.action]} · {command.target.slice(0, 12)}
            </strong>
            {["withdraw", "correct"].includes(command.action) && (
              <p role="alert">
                {t(
                  "该原件的所有关联引用将停用。恢复须重新核对新版原件。",
                  "All references to this file will be disabled. A new checked version is required.",
                )}
              </p>
            )}
            <label>
              {t("处理依据", "Reason")}
              <input
                value={note}
                maxLength={500}
                onChange={(e) => setNote(e.target.value)}
              />
            </label>
            <div className={styles.actions}>
              <button type="button" onClick={() => stage(undefined)}>
                {t("取消", "Cancel")}
              </button>
              <button
                type="button"
                disabled={!note.trim()}
                onClick={() => void load("apply")}
              >
                {t("确认", "Confirm ") + labels[command.action]}
              </button>
            </div>
          </div>
        )}
      </fieldset>
    </details>
  );
}
