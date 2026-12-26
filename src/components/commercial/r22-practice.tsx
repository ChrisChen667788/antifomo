"use client";
import {
  useRef,
  useCallback,
  useEffect,
  useState,
  type FormEvent,
} from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { useTask } from "./r21-work";
import { type TeamPanelProps, stageName } from "./r21-shared";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { useIdempotency } from "./use-commercial-action";
import styles from "./r22-daily.module.css";

const jobs = {
  sales: [
    "销售",
    "Sales",
    "客户发起人会如何确认下次决策时间？",
    "How will the sponsor confirm the next decision date?",
  ],
  sa: [
    "售前",
    "Presales",
    "哪项要求缺少可验证的材料？怎样证明满足？",
    "What proof is missing? How would you demonstrate compliance?",
  ],
  delivery: [
    "交付",
    "Delivery",
    "为达到验收条件，客户还需完成什么准备？",
    "What must the customer prepare before acceptance?",
  ],
  service: [
    "服务",
    "Service",
    "谁承担当前响应责任，剩余时间以哪个合同为准？",
    "Who owns the response and which contract sets the remaining time?",
  ],
  finance: [
    "财务",
    "Finance",
    "哪张凭证触发付款，币种和周期由谁确认？",
    "Which document triggers payment? Who verifies currency and timing?",
  ],
  legal: [
    "法务",
    "Legal",
    "哪项例外影响责任边界，应由谁书面确认？",
    "Which exception changes liability, and who must confirm it in writing?",
  ],
  manager: [
    "负责人",
    "Manager",
    "哪项决定需要独立签署？先核实哪个版本？",
    "Which decision requires separate sign-off? Which revision matters?",
  ],
};
const actions = {
  verify: [
    "补核客户条件",
    "Verify customer conditions",
    "记录客户原话、负责人和下次日期。拿到证据后再确认推进条件。",
    "Record the exact wording, owner and next date. Check the conditions before moving ahead.",
    "work",
  ],
  correct: [
    "修订退回项或失效条款",
    "Correct returned or stale terms",
    "先处理退回原因或更新依据，再重新提交会签。",
    "Address the return reason or refresh the evidence before resubmission.",
    "terms",
  ],
  review: [
    "完成独立会签或签发核查",
    "Review or issue internally",
    "核对所需岗位与修订号。通过会签后仍需独立签发。",
    "Check reviewer roles and revisions. Sign-off follows independent review.",
    "terms",
  ],
  handover: [
    "确认交付接手",
    "Check delivery handover",
    "核实接手人和验收边界。内部签发不代表客户已签收。",
    "Confirm the new owner and scope. Internal issue does not establish customer acceptance.",
    "terms",
  ],
  respond: [
    "处理未结服务工单",
    "Handle open service cases",
    "先确认响应时限、工单归属和接班状态。",
    "Check response time, ownership and shift coverage first.",
    "fulfilment",
  ],
  collect: [
    "核实客户签收和回款",
    "Verify acceptance and payment",
    "分别核对客户签收和到账凭证，缺一项也要单独跟进。",
    "Check customer acceptance and payment independently. Follow up on missing receipts.",
    "terms",
  ],
  retire: [
    "复盘已结束的工作",
    "Review completed work",
    "区分团队判断和实际记录，保留未验证的假设。",
    "Separate team assessments from recorded facts. Mark untested assumptions.",
    "learning",
  ],
};
const reasons = {
  evidence: ["核对依据", "Evidence"],
  scope: ["明确范围", "Scope"],
  responsibility: ["指定责任人", "Ownership"],
  timing: ["确认时点", "Timing"],
};
const states = {
  waiting: ["待负责人复核", "Awaiting review"],
  revise: ["需要重做", "Try again"],
  returned: ["已退回", "Returned"],
  approved: ["已复核", "Reviewed"],
  replaced: ["已修订", "Revised"],
};
const terms = {
  empty: ["未提报", "Not submitted"],
  stale: ["已失效", "Stale"],
  review: ["会签中", "In review"],
  blocked: ["退回", "Returned"],
  ready: ["待签发", "Ready to issue"],
  issued: ["已签发", "Issued"],
};
const handoffs = {
  none: ["未交接", "Not handed over"],
  offered: ["待接手", "Offered"],
  accepted: ["已接手", "Accepted"],
  returned: ["退回", "Returned"],
};
const changes = {
  stage: ["阶段", "Stage"],
  state: ["承诺", "Terms"],
  reviews: ["意见", "Reviews"],
  handoff: ["交接", "Handoff"],
  signed: ["签收", "Acceptance"],
  paid: ["付款", "Payment"],
  service: ["内部工单", "Internal ticket"],
  active_cases: ["未结工单", "Open cases"],
};
const outcomes = {
  applied: ["已用于项目", "Applied"],
  not_used: ["未采用", "Not used"],
  inconclusive: ["尚无定论", "Inconclusive"],
};
type Job = keyof typeof jobs;
type Choice = keyof typeof actions;
type Facts = {
  stage: TeamPanelProps["opportunity"]["stage"];
  state: keyof typeof terms;
  reviews: string[];
  handoff: keyof typeof handoffs;
  signed: boolean;
  paid: boolean;
  service: string;
  active_cases: number;
};
type Attempt = {
  id: string;
  mine: boolean;
  author: string;
  status: keyof typeof states;
  decision: Choice;
  expected: Choice;
  round: number;
  job: Job;
  at: string;
  rationale: string;
  quote: string;
  before: Facts;
  advice?: string;
  reason?: keyof typeof reasons;
  due?: string;
  reminder: boolean;
  can_review: boolean;
  followup?: {
    changed: (keyof typeof changes)[];
    outcome: keyof typeof outcomes;
    after: Facts;
  };
};
type Sheet = {
  revision: number;
  basis: string;
  jobs: Job[];
  progress: Facts;
  spans: { id: string; text: string }[];
  signal_version: number;
  items: Attempt[];
  patterns: Partial<
    Record<
      Job,
      { prevented_rework: number; no_change: number; needs_revision: number }
    >
  >;
};
type Props = TeamPanelProps & { next: (tool: string) => void; zone: string };
const fields = <T extends object>(x: T) => Object.keys(x) as (keyof T)[];
export function PracticePanel(p: Props) {
  const { token, opportunity, lang, zone } = p,
    i = lang === "en" ? 1 : 0;
  const t = (zh: string, en: string) => (i ? en : zh);
  const url = projectPath(opportunity.id) + "/practice";
  const [sheet, set] = useState<Sheet>(),
    [selected, select] = useState<Job>(),
    [position, move] = useState(0),
    [editing, edit] = useState("");
  const dirty = !!editing,
    epoch = useRef(0),
    quoteField = useRef<HTMLTextAreaElement>(null);
  const { run, error, busy } = useTask(p),
    key = useIdempotency();
  useWorkspaceUnsaved(dirty);
  const load = useCallback(async () => {
    const n = ++epoch.current;
    const result = await run(() => commercialRequest<Sheet>(url, token));
    if (n === epoch.current && !document.hidden) set(result);
  }, [url, token, run]);
  useEffect(() => {
    let live = true;
    // Reject in-flight responses on either loss of visibility or unmount.
    const invalidate = () => {
      ++epoch.current;
    };
    const change = () => {
      if (document.hidden) {
        invalidate();
        set(undefined);
        edit("");
      } else if (live) void load();
    };
    void Promise.resolve().then(() => {
      if (live) change();
    });
    document.addEventListener("visibilitychange", change);
    return () => {
      live = false;
      invalidate();
      document.removeEventListener("visibilitychange", change);
    };
  }, [load]);
  const job =
    selected && sheet?.jobs.includes(selected) ? selected : sheet?.jobs[0];
  if (!sheet || !job)
    return (
      <>
        {error}
        {busy ? (
          <p role="status">{t("核对岗位和原文…", "Checking access…")}</p>
        ) : (
          <button onClick={load}>{t("重新核对岗位", "Check access")}</button>
        )}
      </>
    );
  const send = async (payload: Record<string, unknown>) => {
    const n = ++epoch.current;
    const cmd = {
      basis: sheet.basis,
      expected_revision: sheet.revision,
      ...payload,
    };
    const result = await run(() =>
      commercialRequest<Sheet>(
        url,
        token,
        sendJSON({ ...cmd, idempotency_key: key(cmd) }),
      ),
    );
    if (n !== epoch.current || document.hidden) return;
    set(result);
    edit("");
  };
  const practice = sheet.items.find(
    (x) => x.mine && x.job === job && x.status !== "replaced" && !x.followup,
  );
  const sample = sheet.patterns[job],
    snapshot = sheet.progress;
  const span = sheet.spans[position] ?? sheet.spans[0];
  const canTry =
    span && (!practice || ["returned", "revise"].includes(practice.status));
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void send({
      action: "attempt",
      job,
      span_id: span.id,
      quote: form.get("quote"),
      decision: form.get("decision"),
      rationale: form.get("rationale"),
      correction: practice?.id,
    });
  };
  const fmt = (v: string) =>
    new Intl.DateTimeFormat(i ? "en-GB" : "zh-CN", {
      timeZone: zone,
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(new Date(v));
  const facts = (s: Facts) =>
    [
      stageName(s.stage, lang),
      terms[s.state][i],
      handoffs[s.handoff][i],
      s.signed ? t("已签收", "Signed") : t("未签收", "Unsigned"),
      s.paid ? t("已回款", "Paid") : t("未回款", "Unpaid"),
      s.service !== "none" && s.service !== "closed"
        ? t("内部工单处理中", "Active internal ticket")
        : "",
      t("正式工单未结 ", "Open cases ") + s.active_cases,
    ]
      .filter(Boolean)
      .join(" · ");
  return (
    <section className={styles.desk} aria-busy={busy}>
      <div className={styles.top}>
        <h2>{t("如何推进这个项目？", "What would you do next?")}</h2>
        <span>
          {t(
            "仅供内部练习。切离标签页会清除草稿。",
            "Practice only. Switching tabs clears drafts.",
          )}
        </span>
        <button
          disabled={busy}
          onClick={() => {
            if (
              !dirty ||
              window.confirm(
                t("放弃未提交的内容并重读？", "Discard edits and reload?"),
              )
            ) {
              edit("");
              set(undefined);
              void load();
            }
          }}
        >
          {t("重读项目", "Reload project")}
        </button>
      </div>
      {error}
      <div className={styles.columns}>
        <div className={styles.box}>
          <label>
            {t("我的岗位", "My role")}
            <select
              disabled={dirty || busy}
              value={job}
              onChange={(e) => select(e.target.value as Job)}
            >
              {sheet.jobs.map((j) => (
                <option key={j} value={j}>
                  {jobs[j][i]}
                </option>
              ))}
            </select>
          </label>
          <p className={styles.tip}>{jobs[job][i + 2]}</p>
          <strong>{t("项目当前记录", "Current project record")}</strong>
          <p>{facts(snapshot)}</p>
          <label>
            {t("依据原文", "Source evidence")} · v{sheet.signal_version}
            <select
              value={span?.id ?? ""}
              disabled={dirty || busy}
              onChange={(e) => move(e.target.selectedIndex)}
            >
              {sheet.spans.map((s, n) => (
                <option key={s.id} value={s.id}>
                  {n + 1} · {s.text.slice(0, 36)}
                </option>
              ))}
            </select>
          </label>
          <blockquote className={styles.excerpt} tabIndex={0}>
            {span?.text ?? t("未找到可核实的原文。", "No verifiable excerpt.")}
          </blockquote>
          <details>
            <summary>
              {t("其他项目的同岗复盘", "Reviewed feedback from peers")}
            </summary>
            {sample ? (
              <>
                <p>
                  {t("避免返工", "Avoided rework")} {sample.prevented_rework} ·{" "}
                  {t("无变化", "No change")} {sample.no_change} ·{" "}
                  {t("需修订", "Revise")} {sample.needs_revision}
                </p>
                {sample.needs_revision > 0 && (
                  <p>
                    {t(
                      "已有修订反馈，请写明停止使用旧做法的条件。",
                      "Prior feedback requests revisions. State when to stop using the old approach.",
                    )}
                  </p>
                )}
              </>
            ) : (
              <p>{t("暂无可引用记录。", "No eligible feedback.")}</p>
            )}
            <small>
              {t(
                "仅取最近 30 本其他项目复盘簿的有效反馈。",
                "Eligible feedback from up to 30 other project journals.",
              )}
            </small>
          </details>
        </div>
        {canTry ? (
          <form
            key={job + sheet.revision}
            className={styles.box}
            onSubmit={submit}
            onChange={() => edit("draft")}
          >
            <fieldset disabled={busy || (dirty && editing !== "draft")}>
              <h2>
                {practice
                  ? t("修订判断", "Revise your decision")
                  : t("给出你的判断", "Your recommendation")}
              </h2>
              {practice && (
                <p className={styles.tip}>
                  {practice.advice || actions[practice.expected][i + 2]}
                </p>
              )}
              <label>
                {t("下一步", "Next step")}
                <select required name="decision" defaultValue="">
                  <option disabled value="">
                    {t("请选择…", "Select…")}
                  </option>
                  {fields(actions).map((k) => (
                    <option key={k} value={k}>
                      {actions[k][i]}
                    </option>
                  ))}
                </select>
              </label>
              {span.text.trim().length >= 4 &&
                span.text.trim().length <= 400 && (
                  <button
                    type="button"
                    onClick={() => {
                      if (quoteField.current) {
                        quoteField.current.value = span.text.trim();
                        quoteField.current.focus();
                        edit("draft");
                      }
                    }}
                  >
                    {t("引用所选原文", "Use selected excerpt")}
                  </button>
                )}
              <label>
                {t("原文摘录 · 4–400 字", "Exact quote · 4–400 characters")}
                <textarea
                  ref={quoteField}
                  required
                  name="quote"
                  minLength={4}
                  maxLength={400}
                />
              </label>
              <label>
                {t(
                  "依据、责任人和核对时间 · 10–400 字",
                  "Reason, owner and timing · 10–400 characters",
                )}
                <textarea
                  required
                  name="rationale"
                  minLength={10}
                  maxLength={400}
                />
              </label>
              <button className="primary" disabled={busy}>
                {t("提交判断", "Submit decision")}
              </button>
            </fieldset>
          </form>
        ) : (
          <div className={styles.box}>
            <h2>
              {practice
                ? states[practice.status][i]
                : t("需补原文", "Evidence required")}
            </h2>
            <p>
              {practice
                ? practice.rationale
                : t("先在来源页核对材料。", "Review the source first.")}
            </p>
            {practice && (
              <p className={styles.tip}>
                {practice.advice ||
                  t(
                    "已通过流程顺序检查，仍需另一位负责人核实理由与原文是否相符。",
                    "The sequence check passed. Another manager must check the rationale against the quote.",
                  )}
              </p>
            )}
            <button
              onClick={() =>
                p.next(practice ? actions[practice.expected][4] : "source")
              }
            >
              {t("去办理", "Open workflow")} →
            </button>
          </div>
        )}
      </div>
      <div className={styles.top}>
        <h2>{t("复核与回访", "Review and follow-up")}</h2>
        <span>
          {sheet.items.length} ·{" "}
          {t(
            "仅本人和当前负责人可见",
            "Visible to author and project managers",
          )}
        </span>
      </div>
      {sheet.items.map((row) => {
        const changed = fields(changes).filter(
          (k) => JSON.stringify(snapshot[k]) !== JSON.stringify(row.before[k]),
        );
        return (
          <details
            key={row.id + row.status}
            className={styles.box}
            open={row.can_review || row.reminder || row.id === practice?.id}
          >
            <summary>
              {row.author} · {jobs[row.job][i]} · {states[row.status][i]} ·{" "}
              {t("第 ", "Round ")}
              {row.round}
              {t(" 次", "")} · {fmt(row.at)}
            </summary>
            <p className={styles.muted}>{facts(row.before)}</p>
            <blockquote className={styles.excerpt}>{row.quote}</blockquote>
            <p>
              <b>{actions[row.decision][i]}</b> · {row.rationale}
            </p>
            <p className={styles.tip}>{actions[row.expected][i + 2]}</p>
            {row.advice && (
              <p>
                {row.reason
                  ? reasons[row.reason][i]
                  : t("带教意见", "Coach feedback")}{" "}
                · {row.advice}
              </p>
            )}
            {row.can_review && (
              <form
                onChange={() => edit(row.id)}
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  void send({
                    action:
                      f.get("reason") === "approve" ? "approve" : "return",
                    entry: row.id,
                    advice: f.get("advice"),
                    reason:
                      f.get("reason") === "approve" ? null : f.get("reason"),
                  });
                }}
              >
                <fieldset disabled={busy || (dirty && editing !== row.id)}>
                  <label>
                    {t("复核结论", "Review decision")}
                    <select name="reason" required defaultValue="">
                      <option value="" disabled>
                        {t("选择结论", "Select decision")}
                      </option>
                      <option value="approve">{t("通过", "Approve")}</option>
                      {fields(reasons).map((k) => (
                        <option value={k} key={k}>
                          {t("退回", "Return")} · {reasons[k][i]}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t(
                      "核实原文是否支持判断，注明建议 · 6–300 字",
                      "Check support for the claim and give feedback · 6–300 characters",
                    )}
                    <textarea
                      name="advice"
                      minLength={6}
                      maxLength={300}
                      required
                    />
                  </label>
                  <button disabled={busy}>
                    {t("记录复核", "Record review")}
                  </button>
                </fieldset>
              </form>
            )}
            {row.followup ? (
              <p>
                {outcomes[row.followup.outcome][i]} ·{" "}
                {row.followup.changed.map((k) => changes[k][i]).join(" / ") ||
                  t("无可见变化", "No recorded changes")}
              </p>
            ) : (
              row.due && (
                <>
                  <p>
                    {t("回访时间", "Check back")} {fmt(row.due)} ·{" "}
                    {changed.map((k) => changes[k][i]).join(" / ") ||
                      t("未发现变化", "No recorded changes")}
                  </p>
                  {row.mine && (row.reminder || changed.length > 0) && (
                    <div className={styles.bar}>
                      {fields(outcomes).map((k) => (
                        <button
                          key={k}
                          disabled={
                            busy ||
                            dirty ||
                            (!changed.length && k === "applied")
                          }
                          onClick={() =>
                            send({
                              action: "followup",
                              entry: row.id,
                              outcome: k,
                            })
                          }
                        >
                          {outcomes[k][i]}
                        </button>
                      ))}
                    </div>
                  )}
                </>
              )
            )}
            <button
              disabled={busy || dirty}
              onClick={() => {
                if (
                  window.confirm(
                    t(
                      "撤回后该条不再参与统计。确认撤回？",
                      "Withdraw and remove from the current totals?",
                    ),
                  )
                )
                  void send({ action: "withdraw", entry: row.id });
              }}
            >
              {t("撤回记录", "Withdraw entry")}
            </button>
          </details>
        );
      })}
    </section>
  );
}
