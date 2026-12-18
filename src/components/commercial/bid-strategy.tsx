"use client";
import { useEffect, useState, type FormEvent } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { sendJSON } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { ProjectForm } from "./project-form";
import { type Book, type Send, Picker } from "./r12-bid-editor";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { useCommercialAction } from "./use-commercial-action";
import {
  Field,
  fieldClass,
  secondaryClass,
  buttonClass,
  canEdit,
  canReview,
} from "./ui";
import { beijing } from "./bid-meeting-logic";
import { CompetitivePractice } from "./bid-strategy-compete";
import styles from "./bid-meeting.module.css";
import layout from "./bid-strategy.module.css";

type Props = {
  project: ProjectProps;
  book: Book;
  bidId: string;
  url: string;
  send: Send;
  busy: boolean;
  open: (page: string, criterion?: string) => void;
};
type Task = {
  id: string;
  target: string | null;
  section?: string | null;
  label: string;
  quote: string;
  hard: boolean;
  kind: string;
  ready: boolean;
  blocking: boolean;
  waiting: boolean;
  estimate: number;
  points: number | null;
  stage: string;
};
type Snapshot = {
  bid_id: string;
  revision: number;
  bid_revision: number;
  sha256: string;
  package_key: string;
  plan: {
    tasks: Task[];
    holds: string[];
    verdict: string;
    budget: number;
    reserve: number;
    capacity: number;
    required: number;
    left: number;
    deficit: number;
    picks: string[];
    extra: number;
    covered: number;
    ceiling: number;
    projected: number | null;
  };
  audit: {
    findings: {
      section: string;
      criterion: string;
      metric: string;
      rule: string;
      actual: string[];
      reason: string;
    }[];
    disagreements: {
      criterion: string;
      metric: string;
      items: { section: string; actual: string }[];
    }[];
  };
};
function belongs(data: Snapshot, { book, bidId }: Props) {
  return (
    data.bid_id === bidId &&
    data.revision === book.revision &&
    data.bid_revision === book.bid_revision &&
    data.sha256 === book.sha256 &&
    data.package_key === book.package_key
  );
}
const points = (n: number | null) => (n === null ? "待核" : n / 100 + " 分");
const minutes = (n: number) => n + " 分钟";

function Planning({
  snapshot,
  ctx,
  update,
  revise,
}: {
  revise: (id: string) => void;
  snapshot: Snapshot;
  ctx: Props;
  update: (s: Snapshot) => void;
}) {
  const { book, project, url, open } = ctx;
  const { perform, busy, error, setError } = useCommercialAction(project);
  const { plan } = snapshot;
  const [changed, mark] = useState(false);
  const [only, setOnly] = useState(false);
  const [sent, setSent] = useState(false);
  async function evaluate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = new FormData(e.currentTarget);
    const effort = plan.tasks
      .filter((t) => !t.ready)
      .map((t) => ({ row_id: t.id, minutes: Number(form.get(t.id)) }));
    const data = {
      action: "simulate_bid",
      idempotency_key: crypto.randomUUID(),
      expected_revision: book.revision,
      bid_revision: book.bid_revision,
      budget: Number(form.get("budget")),
      reserve: Number(form.get("reserve")),
      effort,
    };
    const result = await perform(() =>
      commercialRequest<Snapshot>(url, project.token, sendJSON(data)),
    );
    if (!result) return;
    if (!belongs(result.value, ctx)) {
      setError("标包或正文有变化，请刷新编审。");
      return;
    }
    update(result.value);
    mark(false);
    setSent(true);
  }
  const suggested = plan.tasks.filter((t) => plan.picks.includes(t.id));
  const deferred = plan.tasks.filter(
    (t) => !t.ready && !t.blocking && !plan.picks.includes(t.id),
  );
  const unknown = plan.tasks.filter(
    (t) => t.kind === "scoring" && t.points === null,
  );
  return (
    <form
      className={styles.stack}
      onSubmit={evaluate}
      onChange={(e) => {
        if (e.target instanceof HTMLInputElement && e.target.type === "number")
          mark(true);
      }}
    >
      <h4>先判断能不能投，再安排补件</h4>
      <div className={layout.budget}>
        <Field label="可投入工时（分钟）">
          <input
            type="number"
            min={1}
            max={2880}
            required
            name="budget"
            className={fieldClass}
            defaultValue={plan.budget}
            disabled={busy}
          />
        </Field>
        <Field label="截标前预留（分钟）">
          <input
            name="reserve"
            type="number"
            min={0}
            max={2880}
            required
            defaultValue={plan.reserve}
            className={fieldClass}
            disabled={busy}
          />
        </Field>
        <button
          type="submit"
          disabled={busy || ctx.busy}
          className={buttonClass}
        >
          {busy ? "正在核对…" : "重新试算"}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {changed || error ? (
        <p role="status" className={styles.warning}>
          条件已变化，重新试算后显示结果。
        </p>
      ) : (
        <>
          <div className={styles.notice} role="status">
            <strong>{plan.verdict}</strong>　可用 {minutes(plan.capacity)} ·
            必备项 {minutes(plan.required)}
            {plan.deficit > 0 ? " · 尚缺 " + minutes(plan.deficit) : ""}
            {sent ? " · 已按本次输入重算" : ""}
            {plan.holds.map((h, i) => (
              <p key={i}>{h}</p>
            ))}
          </div>
          <div className={layout.summary}>
            <div>
              有证明及正文<strong>{points(plan.covered)}</strong>
            </div>
            <div>
              按本次工时可覆盖<strong>{points(plan.projected)}</strong>
            </div>
            <div>
              原文明示分值合计<strong>{points(plan.ceiling)}</strong>
            </div>
          </div>
          {!!suggested.length && (
            <p>
              <strong>剩余时间优先补</strong>　
              {suggested.map((t) => t.label).join("、")}　共{" "}
              {minutes(plan.extra)}
            </p>
          )}
          {!!deferred.length && (
            <p className={styles.hint}>
              暂未排入　{deferred.map((t) => t.label).join("、")}
              。仍须逐项处理偏差或补证明。
            </p>
          )}
        </>
      )}
      <p className={styles.hint}>
        只计算可核实的分值覆盖，不预测得分或中标。按单人串行试算，复核和编写默认每项
        15 分钟，其他工作默认每项 45 分钟。可直接改下表，离页清空。
      </p>
      {!!unknown.length && (
        <p className={styles.warning}>
          分值未计入，逐条核实　{unknown.map((t) => t.label).join("、")}
        </p>
      )}
      <div className={styles.line}>
        <label>
          <input
            type="checkbox"
            checked={only}
            onChange={(e) => setOnly(e.target.checked)}
          />{" "}
          只显示必备缺口
        </label>
        <span className={styles.hint}>
          截标 {beijing(book.clock)}（北京时间）
        </span>
      </div>
      {plan.tasks.map((t) => (
        <div
          className={layout.requirement}
          key={t.id}
          hidden={only && !t.blocking}
        >
          <div>
            <strong>{t.label}</strong>　
            <span className={t.blocking ? styles.warning : styles.hint}>
              {t.hard ? "必备" : t.kind === "scoring" ? "评分项" : "文件"} ·{" "}
              {t.stage}
            </span>
            <p className={styles.hint}>{t.quote}</p>
          </div>
          <span>{t.kind === "scoring" ? points(t.points) : "—"}</span>
          {!t.ready ? (
            <label className={styles.hint}>
              <input
                aria-label={t.label + "工时"}
                type="number"
                required
                min={1}
                max={480}
                defaultValue={t.estimate}
                name={t.id}
                className={fieldClass}
                disabled={busy}
              />{" "}
              分钟
            </label>
          ) : (
            <span>已覆盖</span>
          )}
          <button
            type="button"
            className={styles.link}
            onClick={() =>
              t.section && t.stage === "复核修订"
                ? revise(t.section)
                : open(
                    !t.target || t.stage === "重定原句"
                      ? "clauses"
                      : t.stage === "编入正文"
                        ? "draft"
                        : "evidence",
                    t.target ?? "",
                  )
            }
          >
            {t.stage === "复核修订"
              ? "去复核"
              : t.stage === "编入正文"
                ? "去编写"
                : "核对依据"}
          </button>
        </div>
      ))}
      {!plan.tasks.length && <p>请先登记标包要求。</p>}
    </form>
  );
}

function Auditing({
  audit,
  book,
  revise,
}: {
  audit: Snapshot["audit"];
  book: Book;
  revise: (id: string) => void;
}) {
  const demand = (cid: string) => book.criteria.find((c) => c.id === cid);
  const section = (sid: string) => book.sections.find((s) => s.id === sid);
  return (
    <>
      <h4>把技术承诺对回采购原句</h4>
      <p className={styles.hint}>
        只比较能识别的指标、单位和上下限。先核实样本、环境与适用范围，语义一致再修订。
      </p>
      <div className={styles.notice}>
        {audit.findings.length} 处数值待查 · {audit.disagreements.length}{" "}
        组跨段口径差异
      </div>
      {audit.disagreements.map((d, i) => (
        <article className={styles.record} key={i}>
          <strong>
            {demand(d.criterion)?.check} · {d.metric.toUpperCase()} 多段表述不同
          </strong>
          <div className={styles.line}>
            {d.items.map((x, k) => (
              <button
                key={k}
                className={secondaryClass}
                type="button"
                onClick={() => revise(x.section)}
              >
                {section(x.section)?.heading} · {x.actual}
              </button>
            ))}
          </div>
        </article>
      ))}
      {audit.findings.map((f, i) => (
        <article className={styles.record} key={i}>
          <div className={styles.line}>
            <strong>
              {section(f.section)?.heading} · {f.metric.toUpperCase()}
            </strong>
            <span className={styles.warning}>{f.reason}</span>
          </div>
          <blockquote className={styles.quote}>
            采购原句　{demand(f.criterion)?.pin.quote}
          </blockquote>
          <p>正文　{section(f.section)?.wording}</p>
          <div className={styles.line}>
            <span>
              要求 {f.rule}　应答 {f.actual.join("、") || "未找到"}
            </span>
            <button
              type="button"
              className={styles.link}
              onClick={() => revise(f.section)}
            >
              核对这段
            </button>
          </div>
        </article>
      ))}
      {!book.sections.length && <p>尚无响应段落可核对。</p>}
    </>
  );
}
const states: Record<string, string> = {
  pending: "待其他编辑复核",
  accept: "已复核通过",
  return: "退回修订",
  stale: "依据或段落已变化",
};
function Revision({
  ctx,
  selected,
  select,
}: {
  ctx: Props;
  selected: string;
  select: (s: string) => void;
}) {
  const { book, project, busy, send } = ctx;
  const s = book.sections.find((s) => s.id === selected) ?? book.sections[0];
  if (!s) return <p>请先在「响应正文」编写段落。</p>;
  const redline = s.redlines?.at(-1);
  const stage = s.redline_state;
  const waiting = stage === "pending";
  const author = project.userId === s.author;
  const locked =
    book.receipts.some((r) => r.valid) ||
    book.impact?.manual ||
    book.impact?.terminated ||
    book.blockers.some((b) => ["closed", "lot_inactive"].includes(b.code));
  return (
    <>
      <h4>修订正文并交叉复核</h4>
      <Picker
        label="核查段落"
        disabled={busy}
        value={s.id}
        onChange={select}
        options={book.sections.map((item) => [item.id, item.heading])}
      />
      {s.criteria.map((id) => (
        <blockquote key={id} className={styles.quote}>
          采购原句　
          {book.criteria.find((c) => c.id === id)?.pin.quote ?? "需重新定位"}
        </blockquote>
      ))}
      <p>当前正文　{s.wording}</p>
      {redline && (
        <div className={styles.notice} role="status">
          <strong>{states[stage ?? ""]}</strong>　{beijing(redline.at)}
          （北京时间） · {redline.reason}
          {redline.review_reason && <p>复核意见　{redline.review_reason}</p>}
          {(s.redlines?.length ?? 0) > 1 && (
            <details>
              <summary>之前的修订说明</summary>
              {s.redlines?.slice(0, -1).map((r, i) => (
                <p key={i}>
                  {beijing(r.at)}　{r.reason} · {r.review_reason ?? "未复核"}
                </p>
              ))}
            </details>
          )}
        </div>
      )}
      {locked ? (
        <p>已签发或标包不可编辑，请先核对本包状态。</p>
      ) : waiting && !author && canEdit(project.space.role) ? (
        <ProjectForm
          key={s.id + book.revision}
          busy={busy}
          fields={[
            {
              key: "decision",
              label: "复核结论",
              options: [
                ["", "请选择"],
                ["accept", "通过"],
                ["return", "退回修订"],
              ],
              required: true,
            },
            {
              key: "reason",
              label: "复核依据",
              kind: "textarea",
              required: true,
            },
          ]}
          submit="保存复核结论"
          send={(f) => send({ ...f, target: s.id, action: "review_section" })}
        />
      ) : canReview(project.space.role) && (!waiting || author) ? (
        <>
          <p className={styles.hint}>
            提交后将更新本段正文，须由其他编辑复核。修订说明仅供团队核查，不进入对外文件。
          </p>
          <ProjectForm
            key={s.id + book.revision}
            busy={busy}
            fields={[
              {
                key: "wording",
                label: "修订正文",
                kind: "textarea",
                initial: s.wording,
                required: true,
              },
              {
                key: "reason",
                label: "修订说明",
                kind: "textarea",
                required: true,
              },
            ]}
            submit="提交修订并送审"
            send={(f) => send({ ...f, target: s.id, action: "revise_section" })}
          />
        </>
      ) : (
        <p>当前只读，需另一位编辑复核。</p>
      )}
    </>
  );
}
export function BidStrategy(ctx: Props) {
  const { book, bidId, url, project } = ctx;
  const [page, select] = useState("plan");
  const [target, focus] = useState("");
  const [snapshot, save] = useState<Snapshot>();
  const { perform, busy, error } = useCommercialAction(project);
  const nav = useWorkspaceNavigation();
  const [cycle, reload] = useState(0);
  useEffect(() => {
    let alive = true;
    void perform(() =>
      commercialRequest<Snapshot>(url + "?brief=strategy", project.token),
    ).then((r) => {
      if (alive) save(r?.value);
    });
    return () => {
      alive = false;
    };
  }, [perform, url, project.token, book.revision, book.bid_revision, cycle]);
  const active = snapshot && belongs(snapshot, ctx) ? snapshot : null;
  function revise(id: string) {
    focus(id);
    select("revise");
  }
  return (
    <section className={styles.panel} aria-label="投标推演与核查">
      <nav aria-label="推演任务" className={layout.tabs}>
        {[
          ["plan", "投标推演"],
          ["audit", "应答核对"],
          ["revise", "段落修订"],
          ["compete", "竞品应对"],
        ].map(([key, label]) => (
          <button
            key={key}
            type="button"
            aria-current={key === page ? "page" : undefined}
            disabled={ctx.busy}
            onClick={() => {
              if (page !== key && nav.canLeave()) select(key);
            }}
          >
            {label}
          </button>
        ))}
      </nav>
      <div className={styles.content}>
        {busy ? (
          <p role="status">正在核对当前标包…</p>
        ) : !active ? (
          <div className={styles.stack}>
            <p role="alert">{error || "标包或正文已变化，请刷新标包编审。"}</p>
            <button
              type="button"
              className={secondaryClass}
              onClick={() => reload(cycle + 1)}
            >
              重新核对
            </button>
          </div>
        ) : (
          <>
            {page === "plan" && (
              <Planning
                key={book.revision}
                ctx={ctx}
                snapshot={active}
                update={save}
                revise={revise}
              />
            )}
            {page === "audit" && (
              <Auditing book={book} audit={active.audit} revise={revise} />
            )}
            {page === "revise" && (
              <Revision ctx={ctx} selected={target} select={focus} />
            )}
            {page === "compete" && (
              <CompetitivePractice
                url={url}
                book={book}
                project={project}
                bidId={bidId}
              />
            )}
          </>
        )}
      </div>
    </section>
  );
}
