"use client";
import { AdminJump, AdminPanel, AdminEmpty } from "./admin-sections";
import css from "./admin-sections.module.css";
import { useEffect, useState } from "react";
import {
  CommercialSpace,
  commercialRequest,
  commercialResponse,
} from "@/lib/api/commercial";
import { businessApi } from "@/lib/api/commercial-business";
import { sendJSON } from "@/lib/api/commercial-project";
import { PilotCapacity, type Capacity } from "./pilot-capacity";
import { ReleaseReview } from "./pilot-release-review";
import { PilotPairs } from "./pilot-pairs";
import { PilotCosts } from "./pilot-costs";
import {
  PilotOptions,
  type OptionResult,
  type TrialComparison,
  type ComparisonMetric,
} from "./pilot-options";
import { ProjectField, ProjectForm } from "./project-form";
import {
  AuthBoundary,
  useCommercialAction,
  useIdempotency,
} from "./use-commercial-action";
import { Notice, secondaryClass } from "./ui";

const roles = { sales: "销售", sa: "售前", delivery: "交付", service: "服务" };
const cases = {
  ai: "适合 AI 的项目",
  digital: "常规数字化项目",
  insufficient: "资料不足项目",
};
const status: Record<string, string> = {
  awaiting_confirmation: "待岗位确认",
  active: "进行中",
  closed: "已结案",
};
const outcome: Record<string, string> = {
  expand: "扩大",
  revise: "调整后继续",
  exit: "结束试点",
};
const units: Record<string, string> = {
  sales: "准备时长（分钟）",
  sa: "遗漏项数",
  delivery: "交接退回数",
  service: "工单重开数",
};
interface Trial {
  id: string;
  revision: number;
  data: {
    title: string;
    environment: string;
    status: string;
    start_date: string;
    end_date: string;
    baseline_tool: string;
    data_permission: string;
    success_criteria: string;
    exit_procedure: string;
    role_tasks?: Record<string, string>;
    observations: {
      role: keyof typeof roles;
      opportunity_id: string;
      baseline: number | null;
      result: number | null;
      outcome: string;
      maintenance_minutes: number;
      baseline_minutes?: number | null;
      assisted_minutes?: number | null;
      actual_cost_fen?: number | null;
      missed_items?: number | null;
      rework_count?: number | null;
      human_checks?: number | null;
      note: string;
    }[];
    participants: Record<string, string>;
    cases: {
      opportunity_id: string;
      kind: keyof typeof cases;
      difficulty: string;
    }[];
    option_comparisons?: TrialComparison[];
    option_decisions?: OptionResult[];
    option_metrics?: ComparisonMetric[];
    capacity?: Capacity;
    confirmations: Record<string, { at: string; attestation: string }>;
    decisions: {
      choice: string;
      reason: string;
      basis: string;
      next_review: string;
      quality?: { status: string; sample_versions: unknown[] };
    }[];
  };
  metrics: Record<
    string,
    {
      observations: number;
      paired: number;
      deltas: number[];
      failed: number;
      abandoned: number;
      maintenance_minutes: number;
    }
  >;
}
interface TeamPilot {
  items: Trial[];
  role_tasks: Record<string, string>;
  scheduling_stopped: boolean;
  participants?: { user_id: string; name: string; persona: string }[];
  exit?: {
    data: {
      reason: string;
      unresolved: unknown[];
      reconciliation_owner_id: string;
    };
  };
  erasure_review?: {
    revision: number;
    data: {
      status: string;
      manifest_digest: string;
      reason: string;
      proposer: string;
      erased_objects: number;
      counts: Record<string, number>;
    };
  };
}
type Data = Record<string, string>;
type Props = AuthBoundary & {
  token: string;
  space: CommercialSpace;
  userId: string;
  persona: string;
};
const text = (key: string, label: string): ProjectField => ({
  key,
  label,
  required: true,
});
const options = (
  key: string,
  label: string,
  values: Record<string, string>,
): ProjectField => ({ ...text(key, label), options: Object.entries(values) });
const difficulty = { routine: "一般", complex: "复杂", uncertain: "条件待核" };

export function PilotPanel({
  token,
  space,
  userId,
  persona,
  onExpired,
  onForbidden,
}: Props) {
  const [snapshot, setSnapshot] = useState<TeamPilot>();
  const [projects, setProjects] = useState<
    { id: string; title: string; signal_id: string }[]
  >([]);
  const [digest, setDigest] = useState("");
  const { busy, error, message, perform, setMessage } = useCommercialAction({
    onExpired,
    onForbidden,
  });
  const idem = useIdempotency();
  const manager = space.role === "owner";
  const base =
    "/api/commercial/spaces/" + encodeURIComponent(space.space_id) + "/pilot";
  async function refresh() {
    const r = await perform(() => commercialRequest<TeamPilot>(base, token));
    setSnapshot(r?.value);
  }
  useEffect(() => {
    let active = true;
    void perform(async () =>
      Promise.all([
        commercialRequest<TeamPilot>(base, token),
        businessApi.opportunities(token, space.space_id),
      ]),
    ).then((r) => {
      if (active) {
        setSnapshot(r?.value[0]);
        setProjects(r?.value[1] ?? []);
      }
    });
    return () => {
      active = false;
    };
  }, [base, token, space.space_id, perform]);
  async function post(
    path: string,
    data: Record<string, unknown>,
    notice: string,
  ) {
    const result = await perform(() =>
      commercialRequest(
        base + path,
        token,
        sendJSON({ ...data, idempotency_key: idem({ path, data }) }),
      ),
    );
    if (!result) return false;
    await refresh();
    setMessage(notice);
    return true;
  }
  async function download() {
    const r = await perform(async () => {
      const response = await commercialResponse(base + "/archive", token);
      return {
        blob: await response.blob(),
        digest: response.headers.get("X-Content-Digest") ?? "",
      };
    });
    if (r) {
      const a = document.createElement("a");
      const href = URL.createObjectURL(r.value.blob);
      a.href = href;
      a.download = "workspace-" + space.space_id + ".zip";
      a.click();
      setTimeout(() => URL.revokeObjectURL(href), 1000);
      setDigest(r.value.digest);
      setMessage("工作区归档已下载。");
    }
  }
  const projectOptions = projects.map((p) => [p.id, p.title] as const);
  const people = snapshot?.participants ?? [];
  const erasure = snapshot?.erasure_review?.data;
  const independentApproval =
    erasure?.status === "proposed" &&
    erasure.proposer !== userId &&
    digest === erasure.manifest_digest;
  const impact = erasure && (
    <details>
      <summary>查看本次审阅涉及的记录版本数</summary>
      <dl>
        {Object.entries(erasure.counts).map(([kind, count]) => (
          <div key={kind}>
            <dt className="inline">{kind}</dt>
            {" · "}
            <dd className="inline">{count} 个版本</dd>
          </div>
        ))}
      </dl>
    </details>
  );
  const createFields: ProjectField[] = [
    text("title", "试点名称"),
    options("environment", "试点环境", {
      rehearsal: "合成演练",
      internal: "内部真实试用",
      customer: "客户试点",
    }),
    { ...text("start_date", "开始日期"), kind: "date" },
    { ...text("end_date", "结束日期"), kind: "date" },
    text("data_permission", "数据范围及授权依据"),
    text("baseline_tool", "旧工具或流程"),
    text("success_criteria", "完成与复核标准"),
    text("exit_procedure", "退出和故障责任"),
    ...Object.entries(roles).map(([k, v]) => ({
      ...text(k, v + "代表"),
      options: people
        .filter((p) => p.persona === k)
        .map((p) => [p.user_id, p.name] as const),
    })),
    ...Object.entries(roles).map(([k, v]) => ({
      ...text(k + "_task", v + "任务和完成凭据"),
      initial: snapshot?.role_tasks[k] ?? "",
    })),
    ...Object.entries(cases).flatMap(([k, v]) => [
      { ...text(k, v), options: projectOptions },
      options(k + "_difficulty", v + "难度", difficulty),
    ]),
  ];
  async function create(d: Data) {
    return post(
      "",
      {
        title: d.title,
        environment: d.environment,
        start_date: d.start_date,
        end_date: d.end_date,
        data_permission: d.data_permission,
        baseline_tool: d.baseline_tool,
        success_criteria: d.success_criteria,
        exit_procedure: d.exit_procedure,
        participants: Object.fromEntries(
          Object.keys(roles).map((k) => [k, d[k]]),
        ),
        role_tasks: Object.fromEntries(
          Object.keys(roles).map((k) => [k, d[k + "_task"]]),
        ),
        cases: Object.keys(cases).map((k) => ({
          kind: k,
          opportunity_id: d[k],
          difficulty: d[k + "_difficulty"],
        })),
      },
      "试点已登记，等待各岗位本人确认。",
    );
  }
  return (
    <div className="space-y-4" data-admin-page="pilot">
      <AdminJump compact
        label="试点分区"
        items={[
          ["trials", "试点概况"],
          ["exit", "归档与退出", !!manager && !!snapshot],
          [
            "erase",
            "清单复核",
            space.role === "editor" &&
              snapshot?.erasure_review?.data.status === "proposed",
          ],
        ]}
      />
      <AdminPanel part="trials" title="四岗位试点">
        <Notice error={error} message={message} />
        {manager && snapshot && !snapshot.scheduling_stopped && (
          <details>
            <summary>登记试点范围与岗位</summary>
            <ProjectForm
              fields={createFields}
              submit="保存试点范围"
              busy={busy}
              send={create}
            />
          </details>
        )}
        {!snapshot ? (
          <p>正在读取试点…</p>
        ) : !snapshot.items.length ? (
          <AdminEmpty title="当前空间暂无可读试点。">
            {manager && !snapshot.scheduling_stopped
              ? "先登记试点范围、四个岗位及验收标准，再请参与人逐一确认。"
              : "仅展示当前权限内的试点。请与负责人核实岗位和参与范围。"}
          </AdminEmpty>
        ) : (
          snapshot.items.map((t, index) => {
            const d = t.data,
              editable = d.status !== "closed" && !snapshot.scheduling_stopped;
            const mine = d.participants[persona] === userId;
            return (
              <details
                key={t.id}
                className={css.trial}
                open={index === 0 || (mine && editable)}
              >
                <summary>
                  <strong>{d.title}</strong>
                  <span>
                    {status[d.status]} ·{" "}
                    {d.environment === "rehearsal"
                      ? "合成演练"
                      : d.environment === "customer"
                        ? "客户试点"
                        : "内部试用"}
                  </span>
                  {mine && (
                    <span>
                      我的岗位 ·{" "}
                      {roles[persona as keyof typeof roles] ?? persona}
                    </span>
                  )}
                </summary>
                <div className={css.stage}>
                  <strong>
                    {d.start_date} 至 {d.end_date}
                  </strong>
                  <span>
                    已确认岗位{" "}
                    {
                      Object.keys(roles).filter((k) => d.confirmations[k])
                        .length
                    }{" "}
                    / {Object.keys(roles).length}
                  </span>
                </div>
                <p>数据授权：{d.data_permission}</p>
                <p>
                  原流程：{d.baseline_tool}。验收标准：{d.success_criteria}
                </p>
                <p>退出安排：{d.exit_procedure}</p>
                <ul className="my-4 grid gap-3 md:grid-cols-2">
                  {Object.entries(roles).map(([k, v]) => (
                    <li key={k} className="space-y-1 rounded-lg border p-3">
                      <strong>{v}</strong> ·{" "}
                      {d.confirmations[k]
                        ? d.confirmations[k].attestation === "participant"
                          ? "本人已确认"
                          : "演练确认"
                        : "待确认"}
                      {d.role_tasks?.[k] && <p>{d.role_tasks[k]}</p>}
                      {t.metrics[k].paired > 0 && (
                        <p>
                          {units[k]}较原流程变化{" "}
                          {t.metrics[k].deltas
                            .map((value) => (value > 0 ? "+" + value : value))
                            .join("、")}
                        </p>
                      )}
                      办理 {t.metrics[k].observations} 次，含对照{" "}
                      {t.metrics[k].paired} 次 ，失败 {t.metrics[k].failed}
                      ，放弃 {t.metrics[k].abandoned}，维护{" "}
                      {t.metrics[k].maintenance_minutes} 分钟
                    </li>
                  ))}
                </ul>
                {d.observations.length > 0 && (
                  <details>
                    <summary>按案例核对结果与维护成本</summary>
                    <ul>
                      {d.observations.map((obs) => {
                        const which = d.cases.find(
                          (c) => c.opportunity_id === obs.opportunity_id,
                        );
                        return (
                          <li
                            className="my-2"
                            key={obs.role + obs.opportunity_id}
                          >
                            <strong>
                              {roles[obs.role]} ·{" "}
                              {
                                projects.find(
                                  (p) => p.id === obs.opportunity_id,
                                )?.title
                              }
                            </strong>
                            {which &&
                              " · " +
                                cases[which.kind] +
                                " · " +
                                (difficulty[
                                  which.difficulty as keyof typeof difficulty
                                ] ?? which.difficulty)}
                            <p>
                              {
                                {
                                  completed: "完成",
                                  failed: "失败",
                                  abandoned: "放弃",
                                }[obs.outcome]
                              }{" "}
                              · {units[obs.role]} {obs.baseline ?? "未记录基线"}{" "}
                              → {obs.result ?? "未测"} · 维护{" "}
                              {obs.maintenance_minutes} 分钟
                            </p>
                            <p>
                              旧流程／本次耗时 {obs.baseline_minutes ?? "未知"}
                              ／{obs.assisted_minutes ?? "未知"} 分钟 · 漏项{" "}
                              {obs.missed_items ?? "未知"} · 返工{" "}
                              {obs.rework_count ?? "未知"} · 人工核查{" "}
                              {obs.human_checks ?? "未知"} · 实际成本{" "}
                              {obs.actual_cost_fen ?? "未知"} 分
                            </p>
                            <p>{obs.note}</p>
                          </li>
                        );
                      })}
                    </ul>
                  </details>
                )}
                {mine && editable && !d.confirmations[persona] && (
                  <ProjectForm
                    fields={[text("note", "我的范围确认说明")]}
                    submit="确认我的试点范围"
                    busy={busy}
                    send={(f) =>
                      post(
                        "/" + t.id + "/confirm",
                        {
                          expected_revision: t.revision,
                          note: f.note,
                          attestation:
                            d.environment === "rehearsal"
                              ? "rehearsal"
                              : "participant",
                        },
                        "已记录当前账号的确认。",
                      )
                    }
                  />
                )}
                {mine && editable && d.confirmations[persona] && (
                  <details>
                    <summary>登记我的任务结果</summary>
                    <ProjectForm
                      fields={[
                        {
                          ...text("opportunity_id", "试点案例"),
                          options: d.cases.map((c) => [
                            c.opportunity_id,
                            projects.find((p) => p.id === c.opportunity_id)
                              ?.title ?? cases[c.kind],
                          ]),
                        },
                        options("outcome", "结果", {
                          completed: "完成",
                          failed: "失败",
                          abandoned: "放弃",
                        }),
                        {
                          key: "baseline",
                          label: "旧流程" + units[persona] + "（可留空）",
                          kind: "number",
                          min: 0,
                        },
                        {
                          key: "result",
                          label: "本次" + units[persona],
                          kind: "number",
                          min: 0,
                        },
                        {
                          ...text("maintenance", "额外维护分钟数"),
                          kind: "number",
                          min: 0,
                        },
                        ...Object.entries({
                          baseline_minutes: "旧流程实测分钟",
                          assisted_minutes: "本次实测分钟",
                          missed_items: "漏项数",
                          rework_count: "返工次数",
                          human_checks: "人工查证次数",
                          actual_cost_fen: "实际成本（人民币分）",
                        }).map(([key, label]) => ({
                          key,
                          label,
                          kind: "number" as const,
                          min: 0,
                        })),
                        text("note", "任务证据、人工修订与例外"),
                      ]}
                      submit="保存我的结果"
                      busy={busy}
                      send={(f) =>
                        post(
                          "/" + t.id + "/observation",
                          {
                            expected_revision: t.revision,
                            opportunity_id: f.opportunity_id,
                            outcome: f.outcome,
                            baseline: f.baseline ? Number(f.baseline) : null,
                            result: f.result ? Number(f.result) : null,
                            maintenance_minutes: Number(f.maintenance),
                            ...Object.fromEntries(
                              [
                                "baseline_minutes",
                                "assisted_minutes",
                                "missed_items",
                                "rework_count",
                                "human_checks",
                                "actual_cost_fen",
                              ].map((key) => [
                                key,
                                f[key] ? Number(f[key]) : null,
                              ]),
                            ),
                            note: f.note,
                          },
                          "岗位结果已保存。",
                        )
                      }
                    />
                  </details>
                )}
                {d.environment === "rehearsal" && (mine || manager) && (
                  <PilotPairs
                    key={JSON.stringify([userId, t.id, t.revision])}
                    path={base + "/" + t.id}
                    token={token}
                    active={d.status === "active"}
                    editable={editable}
                    manager={manager}
                    confirmed={
                      mine &&
                      d.confirmations[persona]?.attestation === "rehearsal"
                    }
                    projects={d.cases.map((c) => [
                      c.opportunity_id,
                      projects.find((p) => p.id === c.opportunity_id)?.title ??
                        cases[c.kind],
                    ])}
                    onExpired={onExpired}
                    onForbidden={onForbidden}
                  />
                )}
                {(mine || manager) && (
                  <PilotCosts
                    key={JSON.stringify([token, t.id, t.revision])}
                    path={base + "/" + t.id}
                    revision={t.revision}
                    token={token}
                    start={d.start_date}
                    projects={d.cases.map((c) => [
                      c.opportunity_id,
                      projects.find((p) => p.id === c.opportunity_id)?.title ??
                        cases[c.kind],
                    ])}
                    busy={busy}
                    editable={mine && editable && !!d.confirmations[persona]}
                    submit={(body) =>
                      post(
                        "/" + t.id + "/worklogs",
                        body,
                        "已保存工时，请复算当前版。",
                      )
                    }
                    onExpired={onExpired}
                    onForbidden={onForbidden}
                  />
                )}
                <PilotOptions
                  token={token}
                  projects={projects.filter((p) =>
                    d.cases.some((c) => c.opportunity_id === p.id),
                  )}
                  revision={t.revision}
                  active={d.status === "active"}
                  mine={mine}
                  manager={manager && d.status !== "closed"}
                  busy={busy}
                  comparisons={d.option_comparisons ?? []}
                  metrics={d.option_metrics ?? []}
                  decisions={d.option_decisions ?? []}
                  post={(op, body, msg) =>
                    post("/" + t.id + "/" + op, body, msg)
                  }
                  onExpired={onExpired}
                  onForbidden={onForbidden}
                />
                {d.capacity && <PilotCapacity data={d.capacity} />}
                {d.decisions.map((decision, i) => (
                  <p key={i}>
                    {outcome[decision.choice]} ·{" "}
                    {decision.basis === "paired" ? "成对观测" : "观察性反馈"} ·{" "}
                    {decision.reason} · {decision.next_review}
                    {decision.quality &&
                      " · 质量证据 " +
                        decision.quality.sample_versions.length +
                        " 个，" +
                        ({
                          blocked: "阻断",
                          insufficient: "待补",
                          observed: "已观测",
                        }[decision.quality.status] ?? decision.quality.status)}
                  </p>
                ))}
                {manager && (
                  <ReleaseReview
                    key={JSON.stringify([userId, t.id, t.revision])}
                    path={base + "/" + t.id}
                    token={token}
                    rehearsal={d.environment === "rehearsal"}
                    stopped={snapshot.scheduling_stopped}
                    onExpired={onExpired}
                    onForbidden={onForbidden}
                  />
                )}
                {manager && editable && (
                  <details>
                    <summary>记录负责人决定</summary>
                    <ProjectForm
                      fields={[
                        options("decision", "决定", outcome),
                        text("reason", "依据与代价"),
                        text("next_review", "责任人和复核安排"),
                      ]}
                      submit="保存试点决定"
                      busy={busy}
                      send={(f) =>
                        post(
                          "/" + t.id + "/decision",
                          { ...f, expected_revision: t.revision },
                          "决定已记录。",
                        )
                      }
                    />
                  </details>
                )}
              </details>
            );
          })
        )}
      </AdminPanel>
      {manager && snapshot && (
        <AdminPanel part="exit" title="工作区归档与退出">
          <button
            className={secondaryClass}
            disabled={busy}
            onClick={() => void download()}
          >
            下载工作区归档
          </button>
          {digest && <p className="break-all">清单摘要 {digest}</p>}
          {snapshot.scheduling_stopped ? (
            <>
              <p>
                调度已停止。待对账的外部动作（记忆投影按当前回执复核）{" "}
                {snapshot.exit?.data.unresolved.length ?? 0} 项。数据保留。
                对账负责人为{" "}
                {people.find(
                  (p) =>
                    p.user_id === snapshot.exit?.data.reconciliation_owner_id,
                )?.name ?? "已登记成员"}
                。
              </p>
              <details data-consequence>
                <summary>单独审阅擦除清单</summary>
                <p>先下载退出后的最新归档。审批记录保留范围和责任人。</p>
                {snapshot.erasure_review && (
                  <p>
                    状态 ·{" "}
                    {snapshot.erasure_review.data.status === "approved"
                      ? "已批准"
                      : "待独立复核"}
                    。{snapshot.erasure_review.data.reason}
                  </p>
                )}
                {impact}
                {digest &&
                  (digest !== erasure?.manifest_digest ||
                    independentApproval) && (
                    <ProjectForm
                      fields={[text("reason", "审阅范围与理由")]}
                      submit={
                        snapshot.erasure_review?.data.status === "proposed" &&
                        snapshot.erasure_review.data.proposer !== userId
                          ? "独立批准清单"
                          : "登记擦除清单"
                      }
                      busy={busy}
                      send={(f) =>
                        post(
                          "/erasure-review",
                          {
                            reason: f.reason,
                            manifest_digest: digest,
                            expected_revision:
                              snapshot.erasure_review?.revision ?? 0,
                            action:
                              snapshot.erasure_review?.data.status ===
                                "proposed" &&
                              snapshot.erasure_review.data.proposer !== userId
                                ? "approve"
                                : "propose",
                          },
                          "已记录清单审阅，擦除对象为 0。",
                        )
                      }
                    />
                  )}
              </details>
            </>
          ) : (
            <details data-consequence>
              <summary>停止本空间后续调度</summary>
              <p>已保存资料仍可查阅。进行中的外部动作会交给指定成员对账。</p>
              <ProjectForm
                fields={[
                  text("reason", "停止原因"),
                  {
                    ...text("owner", "对账负责人"),
                    options: people.map((p) => [p.user_id, p.name]),
                  },
                ]}
                submit="确认停止空间调度"
                busy={busy}
                send={async (f) => {
                  const ok = await post(
                    "/exit",
                    { reason: f.reason, reconciliation_owner_id: f.owner },
                    "调度已停止。",
                  );
                  if (ok) setDigest("");
                  return ok;
                }}
              />
            </details>
          )}
        </AdminPanel>
      )}
      {space.role === "editor" &&
        snapshot?.erasure_review?.data.status === "proposed" && (
          <AdminPanel part="erase" title="独立复核擦除清单">
            <p>{snapshot.erasure_review.data.reason}</p>
            {impact}
            <p className="break-all">
              清单摘要 {snapshot.erasure_review.data.manifest_digest}
            </p>
            <ProjectForm
              fields={[text("reason", "独立复核依据")]}
              submit="独立批准清单"
              busy={busy}
              send={(f) =>
                post(
                  "/erasure-review",
                  {
                    action: "approve",
                    reason: f.reason,
                    manifest_digest:
                      snapshot.erasure_review!.data.manifest_digest,
                    expected_revision: snapshot.erasure_review!.revision,
                  },
                  "审批已记录，归档继续保留。",
                )
              }
            />
          </AdminPanel>
        )}
    </div>
  );
}
