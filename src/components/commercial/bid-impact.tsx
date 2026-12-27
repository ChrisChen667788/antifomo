"use client";
import { useState } from "react";
import styles from "./bid-final-check.module.css";
const proofReasons: Record<string, string> = {
  lot_conflict: "证明包号不符或存在多包歧义",
  date_uncertain: "证明有效期不明确",
  expired: "证明已过期",
  source_changed: "证明已修订或撤销",
  absent: "待补证明",
};
import type { Book, Send } from "./r12-bid-editor";
import { Field, fieldClass, secondaryClass } from "./ui";
import {
  useWorkspaceNavigation,
  useWorkspaceUnsaved,
} from "./workspace-navigation";
import type { ProjectProps } from "./project-tools";
import { ProjectForm } from "./project-form";

export type ImpactMatrix = {
  package_key: string;
  bid_id: string;
  manual: boolean;
  terminated: boolean;
  rows: {
    criterion_id: string;
    row_id: string;
    edition: number;
    category?: string;
    reason: string;
    changed: boolean;
    current_quotes: string[];
    sections: string[];
    proof_digest: string | null;
    dependent_ids: string[];
    owner_id?: string;
    reviewed_at?: string;
  }[];
};
const guidance: Record<string, string> = {
  ambiguous: "整包待人工核对，先恢复唯一定位",
  terminated: "标包已终止，不可签发",
  retired: "要求已取消",
  proof_stale: "证明修订已变更，重新补证",
  changed: "要求或口径有变，重新定位原句",
  returned: "复核已退回，补齐依据",
  submitted: "待另一位成员复核",
  gap: "缺少能力证明",
  partial: "部分符合，列出偏差",
  verified: "已核对，可沿用",
  deviation: "已核对偏差",
  unassessed: "等待判断",
};
type Assignees = ProjectProps["assignees"];

function GapHandoff({
  target,
  title,
  lot,
  clock,
  assignees,
  send,
  busy,
}: {
  target: string;
  title: string;
  lot: string;
  clock: string;
  assignees: Assignees;
  send: Send;
  busy: boolean;
}) {
  const [opened, open] = useState(false);
  return (
    <details
      className={styles.handoff}
      onToggle={(event) => {
        if (event.currentTarget.open) open(true);
      }}
    >
      <summary>缺材料，直接派工</summary>
      {opened && (
        <ProjectForm
          beforeFields={
            <p className="sm:col-span-2">
              标包 {lot} · {title}　截标{" "}
              {new Date(clock).toLocaleString("zh-CN")}（本机时间）
              <br />
              保存后登记为「尚无证明」，补齐后仍须独立复核。
            </p>
          }
          fields={[
            {
              key: "owner_id",
              label: "补证负责人",
              required: true,
              options: assignees.map((a) => [a.user_id, a.name]),
            },
            {
              key: "due_at",
              label: "补证期限",
              kind: "datetime-local",
              required: true,
            },
            {
              key: "reason",
              label: "所缺材料及要求",
              kind: "textarea",
              required: true,
              placeholder: "例如，补交本包有效的授权页并标明页码",
            },
          ]}
          busy={busy}
          submit="登记缺口并派工"
          send={(f) =>
            send({
              ...f,
              action: "assign_gap",
              target,
              due_at: new Date(f.due_at).toISOString(),
            })
          }
        />
      )}
    </details>
  );
}

export function BidImpact({
  book,
  editor,
  busy,
  send,
  locate,
  member,
  assignees,
  openProof,
}: {
  book: Book;
  editor: boolean;
  busy: boolean;
  send: Send;
  locate: (row: string, id: string) => void;
  member: (id?: string) => string;
  assignees?: Assignees;
  openProof?: (id: string) => void;
}) {
  const nav = useWorkspaceNavigation();
  const [changesOnly, filter] = useState(false);
  const [pendingOnly, filterPending] = useState(false);
  const [draft, set] = useState({
    revision: book.revision,
    ids: [] as string[],
    reason: "",
  });
  const impact = book.impact;
  useWorkspaceUnsaved(!!draft.reason || draft.ids.length > 0);
  if (!impact?.rows.length) return null;
  const stale = draft.revision !== book.revision;
  const pending = new Set(book.blockers?.map((b) => b.target));
  const pendingRows = impact.rows.filter((r) => pending.has(r.criterion_id));
  const scoped = pendingOnly ? pendingRows : impact.rows;
  const rows = changesOnly ? scoped.filter((r) => r.changed) : scoped;
  const candidates = book.criteria.filter((c) => c.can_batch_review);
  const allowed = editor && !impact.terminated && !impact.manual;
  const chosen = stale
    ? []
    : draft.ids.filter(
        (id) =>
          rows.some((r) => r.criterion_id === id) &&
          candidates.some((c) => c.id === id),
      );
  async function commit(decision: string) {
    if (!allowed || !chosen.length || !draft.reason.trim()) return;
    if (
      await send({
        action: "review_many",
        targets: chosen,
        decision,
        reason: draft.reason.trim(),
      })
    ) {
      set({ revision: book.revision, ids: [], reason: "" });
    }
  }
  return (
    <section className="space-y-2" aria-label="条款变更与复核">
      <h4>
        标包 {impact.package_key} ·{" "}
        {impact.rows.filter((r) => r.changed).length} 项变更
      </h4>
      <label>
        <input
          type="checkbox"
          checked={changesOnly}
          disabled={busy}
          onChange={(e) => {
            if (nav.canLeave()) filter(e.target.checked);
          }}
        />{" "}
        只看变更
      </label>
      <label className="ms-4">
        <input
          type="checkbox"
          checked={pendingOnly}
          disabled={busy}
          onChange={(e) => {
            if (nav.canLeave()) filterPending(e.target.checked);
          }}
        />{" "}
        只看阻碍签发的子项（{pendingRows.length}）
      </label>
      {!rows.length && <p>当前筛选没有匹配的子项。整包待办请查看截标检查。</p>}
      {rows.map((r) => {
        const c = book.criteria.find((x) => x.id === r.criterion_id);
        if (!c) return null;
        const proof = c.assessment?.proof;
        return (
          <article
            className={[
              "space-y-2 border-t border-slate-200 py-3",
              r.changed ? styles.changed : "",
            ].join(" ")}
            key={c.id}
          >
            <h5>
              {r.category === "hard_gate" ? "硬性资格 · " : ""}
              {c.check} · {guidance[r.reason] ?? "待核对"}
            </h5>
            <div className="grid gap-3 text-sm lg:grid-cols-3">
              <div>
                <strong>采购原句</strong>
                <p>{c.pin.quote}</p>
                {r.changed && (
                  <p>当前原句　{r.current_quotes.join(" / ") || "无法定位"}</p>
                )}
                <button
                  type="button"
                  className={secondaryClass}
                  disabled={busy}
                  onClick={() => {
                    if (nav.canLeave()) locate(r.row_id, c.id);
                  }}
                >
                  定位条款
                </button>
              </div>
              <div>
                <strong>应答措辞</strong>
                {r.sections.length ? (
                  book.sections
                    .filter((s) => r.sections.includes(s.id))
                    .map((s) => <p key={s.id}>{s.wording}</p>)
                ) : (
                  <p>尚未编入正文</p>
                )}
              </div>
              <div>
                <strong>能力证明</strong>
                <p>
                  {proof?.entry_id
                    ? "知识证明第 " + proof.entry_revision + " 版"
                    : proof?.evidence?.quote || "尚未补证"}
                </p>
                {c.proof_check && (
                  <>
                    <p>
                      有效截止　
                      {c.proof_check.expires_at
                        ? new Date(c.proof_check.expires_at).toLocaleString(
                            "zh-CN",
                            { timeZone: "Asia/Shanghai" },
                          ) + "（北京时间）"
                        : "原件未列明"}
                    </p>
                    {!c.proof_check.valid ? (
                      <p>
                        {proofReasons[c.proof_check.reason ?? ""] ?? "待核实"}
                        ，不可签发
                      </p>
                    ) : (
                      <p>
                        {c.proof_check.explicit_lot
                          ? "适用包号相符"
                          : "未指定适用包，请人工复核"}
                      </p>
                    )}
                  </>
                )}
                <p>
                  {c.assignment ? "补证人" : "条款负责人"}　{member(r.owner_id)}
                </p>
                {c.assignment && <p>补证要求　{c.assignment.reason}</p>}
                {c.assignment?.due_at && (
                  <p>
                    补证期限　
                    {new Date(c.assignment.due_at).toLocaleString("zh-CN", {
                      timeZone: "Asia/Shanghai",
                    })}
                  </p>
                )}
                {c.review?.by && <p>审阅人　{member(c.review.by)}</p>}
                {r.proof_digest && (
                  <details>
                    <summary>共用证明的 {r.dependent_ids.length} 项</summary>
                    <p>
                      {book.criteria
                        .filter((k) => r.dependent_ids.includes(k.id))
                        .map((k) => k.check)
                        .join("、")}
                    </p>
                    <p className="break-all">证明摘要　{r.proof_digest}</p>
                  </details>
                )}
                {r.reviewed_at && (
                  <p>
                    复核时间　{new Date(r.reviewed_at).toLocaleString("zh-CN")}
                  </p>
                )}
              </div>
            </div>
            {openProof &&
              !impact.terminated &&
              !impact.manual &&
              !["retired", "changed"].includes(c.status) && (
                <div className={styles.actions}>
                  <button
                    type="button"
                    className={secondaryClass}
                    disabled={busy}
                    onClick={() => openProof(c.id)}
                  >
                    查看证明与澄清
                  </button>
                  {allowed &&
                    c.status === "unassessed" &&
                    !c.assignment &&
                    book.clock &&
                    !!assignees?.length && (
                      <GapHandoff
                        target={c.id}
                        title={c.check}
                        clock={book.clock}
                        lot={impact.package_key}
                        assignees={assignees}
                        busy={busy}
                        send={send}
                      />
                    )}
                </div>
              )}
            {allowed && c.can_batch_review && (
              <label>
                <input
                  type="checkbox"
                  checked={chosen.includes(c.id)}
                  disabled={busy}
                  onChange={(e) =>
                    set({
                      ...draft,
                      revision: book.revision,
                      ids: e.target.checked
                        ? [...chosen, c.id]
                        : chosen.filter((x) => x !== c.id),
                    })
                  }
                />{" "}
                复核「{c.check}」
              </label>
            )}
          </article>
        );
      })}
      {allowed && (candidates.length > 0 || draft.reason) && (
        <fieldset disabled={busy} className="space-y-2">
          {stale && draft.ids.length > 0 && (
            <p role="status">
              响应簿已更新。意见已保留，请核对新版后重新选择子项。
            </p>
          )}
          <Field label="本次复核意见">
            <textarea
              className={fieldClass}
              value={draft.reason}
              maxLength={2000}
              onChange={(e) => set({ ...draft, reason: e.target.value })}
            />
          </Field>
          <button
            type="button"
            className={secondaryClass}
            disabled={!chosen.length || !draft.reason.trim()}
            onClick={() => void commit("accept")}
          >
            通过所选 {chosen.length} 项
          </button>
          <button
            type="button"
            className={secondaryClass}
            disabled={!chosen.length || !draft.reason.trim()}
            onClick={() => void commit("return")}
          >
            退回所选项
          </button>
        </fieldset>
      )}
    </section>
  );
}
