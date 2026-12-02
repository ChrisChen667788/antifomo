"use client";
import { useEffect, useState } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { ProjectForm } from "./project-form";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { canEdit, canReview, Field, fieldClass, Notice } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  codes,
  fields,
  numericFields,
  recordTitle,
  topics,
  verbs,
  type Event,
  type View,
} from "./r11-pursuit-fields";

const days = (iso: string) =>
  new Date(iso).toLocaleString("zh-CN", { hour12: false });
const detailLabels: Record<string, string> = {
  claim: "假设",
  falsifier: "反证条件",
  result: "结论",
  finding: "核查发现",
  stakeholder: "拟访岗位",
  question: "问题",
  respondent: "实际答复",
  answer: "记录",
  criterion: "维度",
  type: "选项性质",
  option: "购买选项",
  rating: "评分",
  assessment: "判断",
  margin: "倾向选项分差",
  reason: "理由",
  objection: "异议",
  response: "回应",
  limit: "适用边界",
  requirement: "门槛",
  deadline: "响应截止",
  clock_quotes: "截止时点依据",
  step: "办理步骤",
  note: "说明",
  issue: "问题",
  impact: "影响度",
  due_at: "核查期限",
  previous_owner_id: "原负责人",
  owner_id: "负责人",
  resolution: "澄清结论",
  concession: "拟作让步",
  requested_return: "交换条件",
  cost: "成本（元）",
  floor: "最低净回报（元）",
  offered_return: "对价（元）",
  net_return: "净回报（元）",
  meets_floor: "满足底线",
  estimate: "赢面估计（%）",
  low: "下界（%）",
  high: "上界（%）",
  driver: "变数",
  outcome: "实际结果",
  mean_brier: "平均 Brier 分",
  lesson: "偏差原因",
  next_test: "下次验证",
};
function navigationFields(row: Event, events: Event[]) {
  return ["target", "preferred", "other"].flatMap((k) => {
    const target = events.find((r) => r.id === row[k]);
    return target
      ? [
          [
            k === "target"
              ? "关联记录"
              : k === "preferred"
                ? "倾向选项"
                : "对照选项",
            recordTitle(target),
          ],
        ]
      : [];
  });
}
function Readout({
  topic,
  view,
  members,
}: {
  topic: number;
  view: View;
  members: ProjectProps["assignees"];
}) {
  const member = (id: string) =>
    members.find((m) => m.user_id === id)?.name ?? "已归档成员";
  if (topic === 0) {
    const open = view.events.filter(
      (r) =>
        r.action === "hypothesis" &&
        !view.events.some(
          (v) =>
            v.action === "verify" &&
            v.target === r.id &&
            v.evidence?.revision_id === view.notice_revision &&
            ["supported", "refuted"].includes(String(v.result)),
        ),
    );
    if (open.length)
      return <p>尚需证实或反驳 · {open.map(recordTitle).join("、")}</p>;
  }
  if (topic === 1) {
    const unanswered = view.events.filter(
      (r) =>
        r.action === "question" &&
        !view.events.some((v) => v.action === "answer" && v.target === r.id),
    );
    if (unanswered.length)
      return (
        <p>
          等待访谈回填 ·{" "}
          {unanswered
            .map((r) => String(r.stakeholder) + "：" + String(r.question))
            .join("；")}
        </p>
      );
  }
  if (topic === 4)
    return (
      <p>
        {view.blockers.length
          ? "待核条件 · " +
            view.blockers
              .map((k) => (k === "submission" ? "有效投标截止" : codes[k]))
              .join("、")
          : "三项门槛和有效截止均已核实"}
        {view.events.some((e) => e.action === "decide") &&
          (view.decision_current ? " · 决定依据有效" : " · 原决定需要复核")}
      </p>
    );
  if (topic === 5 && view.plan)
    return (
      <div>
        {!view.plan.current && <p>截止依据已变化，请重新排期。</p>}
        <ol>
          {view.plan.steps.map((s) => (
            <li key={s.step}>
              {codes[s.step]} · {member(s.owner_id)} · {days(s.start)} 至{" "}
              {days(s.end)} · {codes[s.status]}
            </li>
          ))}
        </ol>
      </div>
    );
  if (topic === 6)
    return (
      <div>
        <h4>待澄清 · {view.gap_queue.length} 项</h4>
        <ol>
          {view.gap_queue.map((r) => (
            <li key={r.id}>
              {recordTitle(r)} · {member(String(r.owner_id))} ·{" "}
              {r.owner_available === false && "原负责人当前无法办理，待改派 · "}
              {r.overdue ? "已逾期 · " : ""}
              {days(String(r.due_at))}
            </li>
          ))}
        </ol>
      </div>
    );
  if (topic === 3) {
    const pending = view.events.filter(
      (r) =>
        r.action === "rebuttal" &&
        !view.events.some(
          (v) => v.action === "review_rebuttal" && v.target === r.id,
        ),
    );
    if (pending.length)
      return <p>等待另一成员复核 · {pending.length} 份回应稿</p>;
  }
  if (topic === 8) {
    const f = view.forecast_summary;
    return (
      <p>
        已冻结 {f.count} 份预测
        {f.median !== null
          ? ` · 中位数 ${f.median}% · 判断相差 ${f.spread} 个百分点`
          : " · 提交个人预测后可比较团队判断"}
      </p>
    );
  }
  if (topic === 9)
    return (
      <p>
        {view.calibration
          ? `实际${codes[view.calibration.outcome]} · ${view.calibration.count} 份事前预测 · 平均 Brier 分 ${view.calibration.mean_brier.toFixed(4)}（越低越准）`
          : "商机结案后，系统会按赢输结果核对事前预测。"}
      </p>
    );
  return null;
}
export function R11Pursuit(props: ProjectProps) {
  return <Notebook key={props.token + "|" + props.opportunity.id} {...props} />;
}
function Notebook(props: ProjectProps) {
  const { token, opportunity, space, assignees } = props;
  const { canLeave } = useWorkspaceNavigation();
  const [view, setView] = useState<View | null>(null);
  const [topic, setTopic] = useState(0);
  const [op, setOp] = useState<string>("hypothesis");
  const { perform, busy, error, message, setMessage } =
    useCommercialAction(props);
  const key = useIdempotency();
  const path = projectPath(opportunity.id) + "/pursuit";
  useEffect(() => {
    let active = true;
    void perform(() => commercialRequest<View>(path, token)).then((r) => {
      if (active) setView(r?.value ?? null);
    });
    return () => {
      active = false;
    };
  }, [path, token, perform]);
  const privileged = ["decide", "review_rebuttal", "retrospect"].includes(op);
  const closed = view && ["won", "lost"].includes(view.stage);
  const permitted =
    (privileged ? canEdit(space.role) : canReview(space.role)) &&
    (!closed || op === "retrospect") &&
    (op !== "reassign_gap" || space.role === "owner");
  async function save(data: Record<string, string>) {
    if (!view) return false;
    const body: Record<string, unknown> = {
      action: op,
      expected_revision: view.revision,
    };
    for (const [k, v] of Object.entries(data)) {
      if (k === "evidence") {
        if (v) body.evidence = view.sources.find((s) => s.span_id === v);
      } else if (numericFields.has(k)) body[k] = Number(v);
      else if (k === "due_at") body[k] = new Date(v).toISOString();
      else body[k] = v;
    }
    const r = await perform(async () => {
      try {
        return await commercialRequest<View>(
          path,
          token,
          sendJSON({ ...body, idempotency_key: key(body) }),
        );
      } catch (e) {
        if (
          e instanceof CommercialApiError &&
          [401, 403, 404].includes(e.status)
        )
          setView(null);
        throw e;
      }
    });
    if (!r) return false;
    setView(r.value);
    setMessage("办理记录已保存");
    return true;
  }
  const actions: readonly string[] = topics[topic].slice(1);
  const visible = (view?.events ?? [])
    .filter((e) => actions.includes(e.action))
    .reverse();
  return (
    <section className="space-y-3" aria-label="追单推演">
      <h3 className="text-base font-semibold">追单推演</h3>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="办理主题">
          <select
            className={fieldClass}
            value={topic}
            disabled={busy}
            onChange={(e) => {
              if (!canLeave()) return;
              const i = Number(e.target.value);
              setTopic(i);
              setOp(topics[i][1]);
              setMessage("");
            }}
          >
            {topics.map(([label], i) => (
              <option key={label} value={i}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="办理动作">
          <select
            className={fieldClass}
            value={op}
            disabled={busy}
            onChange={(e) => {
              if (!canLeave()) return;
              setOp(e.target.value);
              setMessage("");
            }}
          >
            {actions
              .filter((k) => k !== "reassign_gap" || space.role === "owner")
              .map((k) => (
                <option key={k} value={k}>
                  {verbs[k]}
                </option>
              ))}
          </select>
        </Field>
      </div>
      <button
        type="button"
        className="underline"
        disabled={busy}
        onClick={() =>
          void perform(() => commercialRequest<View>(path, token)).then((r) => {
            setView(r?.value ?? null);
          })
        }
      >
        刷新办理记录
      </button>
      <Notice error={error} message={message} />
      {view && (
        <>
          <Readout topic={topic} view={view} members={assignees} />
          {permitted && (
            <ProjectForm
              key={op}
              fields={fields(op, view, assignees)}
              busy={busy}
              submit={verbs[op]}
              send={save}
            />
          )}
          {visible.length > 0 && (
            <div>
              <h4>办理记录 · {visible.length}</h4>
              {visible.map((e) => (
                <details key={e.id} className="border-b py-2">
                  <summary>
                    {verbs[e.action]} · {recordTitle(e)}
                  </summary>
                  <p>
                    {days(e.at)} ·{" "}
                    {assignees.find((m) => m.user_id === e.actor_id)?.name ??
                      "已归档成员"}
                  </p>
                  <dl>
                    {navigationFields(e, view.events).map(([k, v]) => (
                      <div key={k}>
                        <dt className="inline">{k}　</dt>
                        <dd className="inline">{v}</dd>
                      </div>
                    ))}
                    {Object.entries(detailLabels)
                      .filter(([k]) => e[k] !== undefined && e[k] !== null)
                      .map(([k, label]) => (
                        <div key={k}>
                          <dt className="inline">{label}　</dt>
                          <dd className="inline">
                            {typeof e[k] === "boolean"
                              ? e[k]
                                ? "是"
                                : "否"
                              : k === "previous_owner_id" || k === "owner_id"
                                ? (assignees.find((m) => m.user_id === e[k])
                                    ?.name ?? "已归档成员")
                                : (codes[String(e[k])] ?? String(e[k]))}
                          </dd>
                        </div>
                      ))}
                  </dl>
                  {e.evidence && (
                    <blockquote className="border-l-2 pl-2">
                      {e.evidence.quote} ·{" "}
                      {e.evidence.revision_id === view.notice_revision
                        ? "当期原文"
                        : "历史修订"}
                    </blockquote>
                  )}
                </details>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
