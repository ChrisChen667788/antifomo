"use client";
import { createContext, useContext, useState, useEffect, useRef } from "react";
import { EvidenceReader } from "./evidence-reader";
import { BidClarificationPicker } from "./bid-clarification-picker";
import { useCommercialAction } from "./use-commercial-action";
import { libraryApi, type LibraryEntry } from "@/lib/api/commercial-library";
import { BidImpact, type ImpactMatrix } from "./bid-impact";
import { ProjectForm } from "./project-form";
import { Field, fieldClass, secondaryClass } from "./ui";
import type { ProjectProps } from "./project-tools";
import { useWorkspaceNavigation } from "./workspace-navigation";

type Pin = {
  quote: string;
  signal_id?: string;
  revision_id?: string;
  span_id?: string;
  attachment_id?: string;
  version?: number;
  page_no?: number;
};
type Row = {
  id: string;
  label: string;
  source_keys: string[];
  proof_available: boolean;
};
type Criterion = {
  can_batch_review?: boolean;
  id: string;
  row_id: string;
  check: string;
  obligation: string;
  pin: Pin;
  ready: boolean;
  status: string;
  assessment?: {
    note: string;
    result: string;
    by: string;
    proof?: {
      evidence?: Pin;
      entry_id?: string;
      entry_revision?: number;
    } | null;
  } | null;
  proof_check?: {
    valid: boolean;
    reason?: string | null;
    expires_at?: string | null;
    explicit_lot?: boolean;
  };
  review?: { by?: string; reason?: string; decision?: string };
  assignment?: { owner_id: string; due_at: string; reason: string };
};
type Paragraph = {
  id: string;
  heading: string;
  wording: string;
  criteria: string[];
  author: string;
  redline_state?: "pending" | "accept" | "return" | "stale";
  redlines?: {
    at: string;
    by: string;
    reason: string;
    review_reason?: string;
    reviewer?: string;
  }[];
};
export type Book = {
  reference_mode?: "bound" | "legacy" | "frozen";
  reference_epoch?: number;
  reference_recheck_required?: boolean;
  package_key?: string;
  order_by?: string;
  impact?: ImpactMatrix;
  restart?: {
    by: string;
    at: string;
    reason: string;
    sealed_through: number;
  } | null;
  revision: number;
  bid_revision: number;
  rows: Row[];
  criteria: Criterion[];
  sources: Record<string, Pin>;
  reply_keys: string[];
  coverage: { key: string; rows: string[] }[];
  queue: {
    target: string;
    owner_id: string;
    due_at: string;
    overdue: boolean;
  }[];
  questions: {
    id: string;
    target: string;
    question: string;
    reply: Pin | null;
    superseded?: boolean;
  }[];
  sections: Paragraph[];
  receipts: { id: string; valid: boolean; sha256: string; at: string }[];
  blockers: { code: string; label: string; target: string | null }[];
  clock: string | null;
  document: string;
  citation_count: number;
  sha256: string;
};
export type Send = (data: Record<string, unknown>) => Promise<boolean>;
type Options = readonly (readonly [string, string])[];
export const states: Record<string, string> = {
  changed: "原条款已变更",
  retired: "已取消",
  unassessed: "待判断",
  proof_stale: "证明已变更",
  verified: "复核满足",
  deviation: "已复核偏差",
  returned: "退回补证",
  submitted: "待复核",
  partial: "部分满足",
  gap: "尚无证明",
};
export function Picker({
  label,
  value,
  options,
  onChange,
  disabled = false,
}: {
  label: string;
  value: string;
  options: Options;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  const nav = useWorkspaceNavigation();
  return (
    <Field label={label}>
      <select
        aria-label={label}
        className={fieldClass}
        value={value}
        disabled={disabled}
        onChange={(e) => {
          if (nav.canLeave()) onChange(e.target.value);
        }}
      >
        {options.map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </select>
    </Field>
  );
}
export const BookReader = createContext<ProjectProps | null>(null);
function Locator({ pin }: { pin: Pin }) {
  const project = useContext(BookReader);
  if (project && pin.signal_id)
    return (
      <EvidenceReader
        token={project.token}
        spaceId={project.space.space_id}
        onExpired={project.onExpired}
        onForbidden={project.onForbidden}
        context={project.opportunity.title}
        label="核对原文位置"
        signalId={pin.signal_id}
        revisionId={pin.revision_id}
        spanId={pin.span_id}
        attachmentId={pin.attachment_id}
      />
    );
  return (
    <details>
      <summary>核对原文位置</summary>
      <blockquote>{pin.quote}</blockquote>
      <small>
        {pin.attachment_id
          ? "附件 " +
            pin.attachment_id +
            " · 第 " +
            pin.version +
            " 版" +
            (pin.page_no ? " · 第 " + pin.page_no + " 页" : "")
          : "来源 " +
            pin.signal_id +
            " · 版本 " +
            pin.revision_id +
            " · 段落 " +
            pin.span_id}
      </small>
    </details>
  );
}
function LibraryProof({
  project,
  id,
  revision,
}: {
  project: ProjectProps;
  id: string;
  revision: number;
}) {
  const [entry, setEntry] = useState<LibraryEntry | null>(null);
  const { perform, error, busy } = useCommercialAction(project);
  async function inspect() {
    const result = await perform(() =>
      libraryApi.read(
        project.token,
        id,
        revision,
        project.space.space_id,
        project.opportunity.id,
      ),
    );
    setEntry(result?.value ?? null);
  }
  return (
    <div>
      <button
        type="button"
        className={secondaryClass}
        disabled={busy}
        onClick={() => void inspect()}
      >
        核对知识证明 · 第 {revision} 版
      </button>
      {error && <p role="alert">{error}</p>}
      {entry && (
        <div>
          <strong>{entry.data.title}</strong>
          <p>{entry.data.body}</p>
          {entry.data.limitations && <p>适用边界 · {entry.data.limitations}</p>}
          {!entry.usable && <p>该版本需要重新复核。</p>}
        </div>
      )}
    </div>
  );
}
function ProofBasis({ check }: { check: Criterion }) {
  const project = useContext(BookReader);
  const proof = check.assessment?.proof;
  if (proof?.evidence)
    return (
      <div>
        <p>能力证明原句</p>
        <blockquote>{proof.evidence.quote}</blockquote>
        <Locator pin={proof.evidence} />
      </div>
    );
  if (project && proof?.entry_id && proof.entry_revision)
    return (
      <LibraryProof
        key={proof.entry_id + proof.entry_revision}
        project={project}
        id={proof.entry_id}
        revision={proof.entry_revision}
      />
    );
  return null;
}
export function Clauses({
  book,
  edit,
  canRebase,
  initialCriterion,
  openProof,
  busy,
  send,
  openBid,
}: {
  book: Book;
  edit: boolean;
  canRebase: boolean;
  initialCriterion?: string;
  openProof?: (id: string) => void;
  busy: boolean;
  send: Send;
  openBid?: () => void;
}) {
  const project = useContext(BookReader);
  const [rid, chooseRow] = useState(
      book.criteria.find((c) => c.id === initialCriterion)?.row_id ?? "",
    ),
    [source, chooseSource] = useState(""),
    [mode, setMode] = useState(canRebase ? (initialCriterion ?? "") : "");
  const editTarget = useRef<HTMLDivElement>(null);
  const moveToEditor = () => {
    editTarget.current?.focus({ preventScroll: true });
    editTarget.current?.scrollIntoView?.({ block: "center" });
  };
  useEffect(() => {
    if (initialCriterion) moveToEditor();
  }, [initialCriterion]);
  const row = book.rows.find((r) => r.id === rid) ?? book.rows[0];
  const keys = row?.source_keys ?? [];
  const key = keys.includes(source) ? source : (keys[0] ?? "");
  const selected = book.criteria.filter((c) => c.row_id === row?.id);
  const change = selected.find((c) => c.id === mode);
  const uncovered = book.coverage.filter((item) => !item.rows.length);
  return (
    <div className="space-y-3">
      <p>
        {book.coverage.length} 段候选要求，{uncovered.length}{" "}
        段尚未登记为标包条款。
      </p>
      <BidImpact
        book={book}
        editor={canRebase}
        busy={busy}
        send={send}
        openProof={openProof}
        assignees={project?.assignees}
        member={(id) =>
          project?.assignees.find((m) => m.user_id === id)?.name ?? "待核实"
        }
        locate={(row, id) => {
          chooseRow(row);
          chooseSource("");
          setMode(canRebase ? id : "");
          moveToEditor();
        }}
      />
      {book.coverage.length > 0 && (
        <details>
          <summary>原文覆盖明细</summary>
          <ul>
            {book.coverage.map((i) => (
              <li key={i.key}>
                {i.rows.length ? "已登记" : "待登记"} ·{" "}
                {book.sources[i.key].quote}
              </li>
            ))}
          </ul>
        </details>
      )}
      {openBid && (
        <button type="button" className={secondaryClass} onClick={openBid}>
          打开标包条款与证明
        </button>
      )}
      {row ? (
        <>
          <div ref={editTarget} tabIndex={-1}>
            <Picker
              label="标包条款"
              value={row.id}
              options={book.rows.map((r) => [r.id, r.label])}
              onChange={(v) => {
                chooseRow(v);
                chooseSource("");
                setMode("");
              }}
              disabled={busy}
            />
          </div>
          <ul>
            {selected.map((c) => (
              <li key={c.id}>
                <strong>{c.check}</strong> ·{" "}
                {c.obligation === "required" ? "必选" : "可选"} ·{" "}
                {states[c.status]}
                <Locator pin={c.pin} />
              </li>
            ))}
          </ul>
          {edit && keys.length > 0 && (
            <>
              {canRebase && selected.length > 0 && (
                <Picker
                  label="处理子项"
                  value={change?.id ?? ""}
                  options={[
                    ["", "新增验收子项"],
                    ...selected.map(
                      (c) => [c.id, "重新定位 · " + c.check] as const,
                    ),
                  ]}
                  onChange={setMode}
                  disabled={busy}
                />
              )}
              <Picker
                label="条款原文"
                value={key}
                options={keys.map((k) => [k, book.sources[k].quote])}
                onChange={chooseSource}
                disabled={busy}
              />
              <ProjectForm
                key={[row.id, key, mode].join("/")}
                busy={busy}
                submit={change ? "重新定位并送审" : "登记验收子项"}
                fields={[
                  {
                    key: "quote",
                    label: "验收原句",
                    kind: "textarea",
                    required: true,
                    initial: book.sources[key].quote.slice(0, 2000),
                  },
                  {
                    key: "check",
                    label: "验收检查项",
                    required: true,
                    initial: change?.check,
                  },
                  {
                    key: "obligation",
                    label: "义务属性",
                    options: [
                      ["required", "必选"],
                      ["optional", "可选"],
                    ],
                    initial: change?.obligation ?? "required",
                    required: true,
                  },
                ]}
                send={(f) =>
                  send({
                    ...f,
                    action: change ? "rebase" : "split",
                    row_id: row.id,
                    source_key: key,
                    target: change?.id,
                  })
                }
              />
              {change && (
                <ProjectForm
                  key={"retire:" + key + mode}
                  busy={busy}
                  submit="确认条款已取消"
                  disclosure="采购方明确取消此项"
                  fields={[
                    {
                      key: "quote",
                      label: "明确取消的更正原句",
                      required: true,
                    },
                    {
                      key: "removed_term",
                      label: "同时出现在原条款和取消说明中的事项",
                      required: true,
                    },
                  ]}
                  send={(f) =>
                    send({
                      ...f,
                      action: "retire",
                      target: change.id,
                      source_key: key,
                    })
                  }
                />
              )}
            </>
          )}
          {edit && !keys.length && (
            <p>这项条款的原句已无法定位。请在标包条款中关联当前更正原文。</p>
          )}
        </>
      ) : (
        <p>请先在标包中登记带原文的条款。</p>
      )}
    </div>
  );
}
export function Evidence({
  book,
  edit,
  editor,
  busy,
  send,
  assignees,
  userId,
  initialCriterion,
  entries,
  getEntries,
  clarificationUrl,
}: {
  book: Book;
  edit: boolean;
  editor: boolean;
  busy: boolean;
  send: Send;
  assignees: ProjectProps["assignees"];
  userId?: string;
  initialCriterion?: string;
  entries: LibraryEntry[];
  getEntries: () => void;
  clarificationUrl: string;
}) {
  const project = useContext(BookReader);
  const nav = useWorkspaceNavigation();
  const [selected, select] = useState(initialCriterion ?? "");
  const proofTarget = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (initialCriterion || selected) {
      proofTarget.current?.focus({ preventScroll: true });
      proofTarget.current?.scrollIntoView?.({ block: "center" });
    }
  }, [initialCriterion, selected]);
  const c = selected
    ? book.criteria.find((c) => c.id === selected)
    : book.criteria[0];
  if (selected && !c)
    return <p role="status">该子项已变化，请返回条款核对当前标包。</p>;
  if (!c) return <p>请先登记至少一个可验收子项。</p>;
  const row = book.rows.find((r) => r.id === c.row_id);
  const questions = book.questions.filter(
    (q) => q.target === c.id && !q.superseded,
  );
  const disabled = ["changed", "retired"].includes(c.status);
  return (
    <div className="space-y-3">
      {book.queue.length > 0 && (
        <details open>
          <summary>补证队列 · {book.queue.length} 项</summary>
          <ul>
            {book.queue.map((g) => (
              <li key={g.target}>
                <button
                  type="button"
                  className={secondaryClass}
                  disabled={busy}
                  onClick={() => {
                    if (nav.canLeave()) select(g.target);
                  }}
                >
                  {book.criteria.find((c) => c.id === g.target)?.check ??
                    "待核对"}
                </button>{" "}
                ·{" "}
                {assignees.find((x) => x.user_id === g.owner_id)?.name ??
                  "待确认成员"}{" "}
                · {g.overdue ? "已逾期 · " : ""}
                {new Date(g.due_at).toLocaleString("zh-CN")}
              </li>
            ))}
          </ul>
        </details>
      )}
      <div ref={proofTarget} tabIndex={-1}>
        <Picker
          label="核验子项"
          value={c.id}
          options={book.criteria.map((c) => [
            c.id,
            c.check + " · " + states[c.status],
          ])}
          onChange={select}
          disabled={busy}
        />
        <blockquote className="border-s-2 ps-3">
          标包 {book.package_key} · 采购原句　{c.pin.quote}
          {c.assignment && <p>补证要求　{c.assignment.reason}</p>}
        </blockquote>
      </div>
      <Locator pin={c.pin} />
      {c.assessment && (
        <>
          <p>内部判断 · {c.assessment.note}</p>
          <ProofBasis check={c} />
        </>
      )}
      {c.review?.reason && <p>复核意见 · {c.review.reason}</p>}
      {edit &&
        !disabled &&
        (!c.assignment || c.assignment.owner_id === userId) && (
          <>
            <button
              type="button"
              className={secondaryClass}
              onClick={getEntries}
              disabled={busy}
            >
              载入已审核的知识证明
            </button>
            <ProjectForm
              key={"assessment" + c.id}
              skill={
                project
                  ? {
                      project,
                      opportunity: project.opportunity.id,
                      target: [c.id, book.revision, book.bid_revision].join(
                        "/",
                      ),
                      field: "note",
                      label: "内部判断依据",
                    }
                  : undefined
              }
              busy={busy}
              submit={c.assignment ? "提交补证" : "提交满足度判断"}
              fields={[
                {
                  key: "result",
                  label: "满足度",
                  options: [
                    ["full", "完全满足"],
                    ["partial", "部分满足"],
                    ["gap", "尚无证明"],
                  ],
                  required: true,
                },
                {
                  key: "proof",
                  label: "支持材料",
                  recovery: { label: "载入已审核的证明", run: getEntries },
                  options: [
                    ...(row?.proof_available
                      ? [["row", "沿用标包条款的能力证明"] as const]
                      : []),
                    ...entries.map(
                      (e) =>
                        [e.id, e.data.title + " · v" + e.revision] as const,
                    ),
                  ],
                },
                {
                  key: "note",
                  label: "判断依据（内部）",
                  kind: "textarea",
                  required: true,
                },
              ]}
              send={(f, skill_ref) => {
                const entry = entries.find((e) => e.id === f.proof);
                return send({
                  action: c.assignment ? "remedy" : "assess",
                  ...(skill_ref ? { skill_ref } : {}),
                  target: c.id,
                  note: f.note,
                  result: f.result,
                  use_row_proof: f.proof === "row",
                  entry_id: entry?.id,
                  entry_revision: entry?.revision,
                });
              }}
            />
          </>
        )}
      {editor && !disabled && !c.ready && (
        <ProjectForm
          key={"assign" + c.id}
          disclosure="指派或改派补证"
          busy={busy}
          submit="保存补证责任人"
          fields={[
            {
              key: "owner_id",
              label: "补证负责人",
              options: assignees.map((a) => [a.user_id, a.name]),
              required: true,
            },
            {
              key: "due_at",
              label: "补证期限",
              kind: "datetime-local",
              required: true,
            },
            { key: "reason", label: "责任说明", required: true },
          ]}
          send={(f) =>
            send({
              ...f,
              action: "assign",
              target: c.id,
              due_at: new Date(f.due_at).toISOString(),
            })
          }
        />
      )}
      {editor &&
        !disabled &&
        c.assessment &&
        c.assessment.by !== userId &&
        c.review?.decision !== "accept" && (
          <ProjectForm
            key={"review" + c.id}
            busy={busy}
            submit="完成独立复核"
            fields={[
              {
                key: "decision",
                label: "复核结论",
                options: [
                  ["accept", "接受当前判断"],
                  ["return", "退回补证"],
                ],
                required: true,
              },
              { key: "reason", label: "复核意见", required: true },
            ]}
            send={(f) => send({ ...f, action: "review", target: c.id })}
          />
        )}
      {edit && !disabled && (
        <ProjectForm
          key={"ask" + c.id}
          disclosure="登记待采购方澄清的问题"
          busy={busy}
          submit="登记澄清问题"
          fields={[
            { key: "question", label: "需要采购方确认什么", required: true },
          ]}
          send={(f) => send({ ...f, action: "ask", target: c.id })}
        />
      )}
      {questions.map((q) => (
        <div key={q.id}>
          <p>
            {q.question} · {q.reply ? "已有正式答复" : "待采购方澄清"}
          </p>
          {q.reply && <Locator pin={q.reply} />}
          {edit && book.reply_keys.length > 0 && (
            <ProjectForm
              busy={busy}
              submit="关联正式答复"
              fields={[
                {
                  key: "source_key",
                  label: "采购方答复段落",
                  options: book.reply_keys.map((k) => [
                    k,
                    book.sources[k].quote,
                  ]),
                  required: true,
                },
                { key: "quote", label: "答复原句", required: true },
              ]}
              send={(f) => send({ ...f, action: "reply", target: q.id })}
            />
          )}
          {edit && project && (
            <BidClarificationPicker
              key={JSON.stringify([
                project.space.space_id,
                project.space.role,
                project.userId,
                project.opportunity.revision,
              ])}
              url={clarificationUrl}
              token={project.token}
              boundary={project}
              target={q.id}
              send={send}
              saving={busy}
            />
          )}
        </div>
      ))}
    </div>
  );
}
