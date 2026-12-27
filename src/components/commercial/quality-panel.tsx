"use client";
import { CommercialIcon } from "./icons";
import {
  AdminReadState,
  AdminEmpty,
  AdminJump,
  AdminPanel,
} from "./admin-sections";
import sections from "./admin-navigation.module.css";
import css from "./admin-sections.module.css";

import { useCallback, useEffect, useRef, useState } from "react";
import { CommercialSpace, commercialRequest } from "@/lib/api/commercial";
import { businessApi, Opportunity } from "@/lib/api/commercial-business";
import { ProjectForm } from "./project-form";
import {
  QualityCitationReview,
  type CitationReviewHint,
  type ReviewLocation,
} from "./quality-citation-review";
import {
  AuthBoundary,
  useCommercialAction,
  useIdempotency,
} from "./use-commercial-action";
import {
  canEdit,
  canReview,
  Field,
  fieldClass,
  Notice,
  secondaryClass,
} from "./ui";

const roles = {
  sales: "销售拜访",
  presales: "售前条款响应",
  delivery: "交付接收",
  service: "服务回访",
};
const origin = {
  synthetic: "隔离演练",
  internal_trial: "内部岗位试用",
  customer_trial: "客户试点",
};
const errors: Record<string, string> = {
  critical_business_error: "出现高风险业务错误",
  duration: "耗时超过门槛",
  citations: "引用命中率不足",
  cost: "已知模型费用超过预算",
  criteria: "发布门槛",
  observations: "辅助流程用时",
  completed_duration: "完成任务耗时",
  citation_labels: "带原文标签的对照",
  model_cost: "模型费用",
  participant_trial: "真实岗位记录",
};
const outcomes: Record<string, string> = {
  completed: "完成",
  failed: "失败",
  abandoned: "放弃",
  excluded: "排除",
};
const methods: Record<string, string> = {
  source_order: "按原文顺序",
  ranked: "按问题检索",
  grounded_draft: "据原文整理答复",
  field_checked: "字段证据校验（试验）",
};
type Role = keyof typeof roles;
type Origin = keyof typeof origin;
type Obj = Record<string, string>;
type Ref = { text: string; start: number; end: number; page: number | null };
type Comparison = {
  id: string;
  outputs: Record<
    string,
    { text: string; references: Ref[]; review_hint?: CitationReviewHint }
  >;
  methods: Record<string, string> | null;
  ratings: number;
  can_rate: boolean;
  disagreement: boolean | null;
};
type Sample = {
  id: string;
  revision: number;
  data: {
    role: Role;
    provenance: Origin;
    question: string;
    split: string;
    baseline_tool: string;
    source_revision: string;
    release: string;
    observations: {
      workflow: string;
      outcome: string;
      duration_seconds: number;
      reason: string;
    }[];
    comparisons: Comparison[];
  };
};
type Cost = {
  known_total: number;
  unknown: number;
  mean_per_known_task?: number | null;
};
type Policy = {
  revision: number;
  data: {
    release: string;
    max_p95_seconds: number;
    min_citation_fraction: number;
    max_cost_minor: number;
    candidate_enabled: boolean;
    paused_candidate?: "ranked" | "grounded_draft" | "field_checked" | null;
  };
};
type Board = {
  samples: Sample[];
  policy: Policy | null;
  metrics: {
    role: Role;
    provenance: Origin;
    workflow: string;
    denominator: number;
    excluded: number;
    completed: number;
    failed: number;
    abandoned: number;
    p95_seconds: number | null;
    business_errors?: Record<string, number>;
    model_cost_minor: Cost;
    human_cost_minor: Cost;
  }[];
  gates: {
    status: string;
    missing: string[];
    reasons: string[];
    citation_fraction: number | null;
    citation_denominator: number;
  };
  service?: {
    cases: number;
    sla_denominator: number;
    overdue: number;
    unknown_target: number;
    reopened: number;
    first_response_denominator: number;
    duplicate_candidates?: number;
    handoff_denominator?: number;
    handoff_p95_seconds?: number | null;
    first_response_p95_minutes: number | null;
  };
  protocol_reference?: {
    measured_on: string;
    harness: {
      name: string;
      cases: number;
      p95_ms: number;
      tool_calls: number;
    }[];
    memory: {
      name: string;
      cases: number;
      matched: number;
      expected: number;
      irrelevant: number;
    }[];
  };
  operational: {
    queue_wait_p95_seconds: number | null;
    queue_wait_denominator: number;
    stage_p95_seconds: number | null;
    stage_denominator: number;
    recent_failures: {
      run_id: string;
      workflow: string;
      status: string;
      error: string | null;
    }[];
    sources: {
      id: string;
      name: string;
      status: string;
      error: string | null;
    }[];
    runs: {
      status: string;
      count: number;
      booked_minor: number;
      reserved_minor: number;
      budget_minor: number;
    }[];
  };
};
type Props = AuthBoundary & { space: CommercialSpace; token: string };

export function QualityPanel(props: Props) {
  const { space, token } = props;
  const root =
    "/api/commercial/spaces/" + encodeURIComponent(space.space_id) + "/quality";
  const [displayedDays, setDisplayedDays] = useState(0);
  const [board, setBoard] = useState<Board | null>(null);
  const [projects, setProjects] = useState<Opportunity[]>([]);
  const [days, setDays] = useState(90);
  const [selected, setSelected] = useState("");
  const { perform, busy, error, setMessage, message } =
    useCommercialAction(props);
  const idem = useIdempotency();
  async function openContext(revision: string, row: ReviewLocation) {
    const result = await perform(() =>
      commercialRequest<{
        revision_id: string;
        raw_text: string;
        spans: { char_start: number; char_end: number }[];
      }>("/api/intelligence/evidence/" + encodeURIComponent(revision), token),
    );
    if (!result || result.value.revision_id !== revision) return null;
    if (
      !result.value.spans.some(
        (s) => s.char_start <= row.start && row.end <= s.char_end,
      )
    )
      return null;
    // Offsets index Unicode characters in the server's original, including non-BMP characters.
    return Array.from(result.value.raw_text)
      .slice(Math.max(0, row.start - 110), row.end + 160)
      .join("");
  }
  // Keep the report period tied to the data that was actually returned.
  // A delayed response from an older window must not replace the current one.
  const readSequence = useRef(0);
  const invalidate = useCallback(() => {
    readSequence.current += 1;
  }, []);
  const refresh = useCallback(async () => {
    const requestId = ++readSequence.current;
    const result = await perform(() =>
      Promise.all([
        commercialRequest<Board>(root + "?window_days=" + days, token),
        businessApi.opportunities(token, space.space_id),
      ]),
    );
    if (result && requestId === readSequence.current) {
      setBoard(result.value[0]);
      setProjects(result.value[1]);
      setDisplayedDays(days);
    }
  }, [root, token, days, perform, space.space_id]);
  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (active) void refresh();
    });
    return () => {
      active = false;
      invalidate();
    };
  }, [refresh, invalidate]);
  useEffect(() => {
    const onFocus = () => {
      if (!busy) void refresh();
    };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [busy, refresh]);
  async function post(path: string, data: Record<string, unknown>) {
    const result = await perform(() =>
      commercialRequest<{ id: string }>(root + path, token, {
        method: "POST",
        body: JSON.stringify({
          ...data,
          idempotency_key: idem({ root, path, data }),
        }),
      }),
    );
    if (!result) return false;
    if (path === "/samples") setSelected(result.value.id);
    await refresh();
    setMessage("已保存，可重新打开核对。");
    return true;
  }
  const sample = board?.samples.find((row) => row.id === selected);
  const policy = board?.policy;
  async function observe(f: Obj) {
    if (!sample) return false;
    return post("/samples/" + sample.id + "/observations", {
      ...f,
      started_at: new Date(f.started_at).toISOString(),
      ended_at: new Date(f.ended_at).toISOString(),
      revisions: Number(f.revisions),
      model_cost_minor:
        f.model_cost_minor === "" ? null : Number(f.model_cost_minor),
      human_cost_minor:
        f.human_cost_minor === "" ? null : Number(f.human_cost_minor),
      expected_revision: sample.revision,
    });
  }
  return (
    <div className="space-y-4" data-admin-page="quality">
      <AdminJump
        compact
        label="看板分区"
        items={[
          ["overview", "质量总览"],
          ["policy", "门槛配置", !!board && space.role === "owner"],
          ["samples", "任务样本", !!board],
          ["results", "岗位统计", !!board],
          ["service", "工单时效", !!board?.service],
          ["memory", "离线对照", !!board?.protocol_reference],
          ["runs", "运行与来源", !!board],
        ]}
      />
      <AdminPanel part="overview" title="质量与运行成本">
        <div className={sections.period}>
          <Field label="统计窗口">
            <select
              className={fieldClass}
              disabled={busy}
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
            >
              <option value={7}>最近 7 天</option>
              <option value={30}>最近 30 天</option>
              <option value={90}>最近 90 天</option>
            </select>
          </Field>
          <button
            className={secondaryClass}
            disabled={busy}
            onClick={() => void refresh()}
          >
            <CommercialIcon name="refresh" size={15} />
            刷新看板
          </button>
        </div>
        {board ? (
          <Notice error={error} message={message} />
        ) : (
          <AdminReadState subject="质量看板" error={error} />
        )}
        {board && days !== displayedDays && (
          <p role="status" className={sections.stale}>
            <CommercialIcon name={busy ? "clock" : "warning"} size={16} />
            {busy ? "正在读取" : "未能载入"}最近 {days}{" "}
            天的记录，以下指标仍为最近 {displayedDays} 天。
          </p>
        )}
        {board && (
          <div className={sections.status}>
            <div className={css.stage}>
              <strong>{policy?.data.release ?? "尚未登记版本"}</strong>
              <strong data-gate={board.gates.status}>
                <CommercialIcon
                  name={
                    board.gates.status === "blocked"
                      ? "warning"
                      : board.gates.status === "observed"
                        ? "outcomes"
                        : "clock"
                  }
                  size={15}
                />
                {
                  {
                    blocked: "触发阻断",
                    insufficient: "待补测",
                    observed: "已有观测",
                  }[board.gates.status]
                }
              </strong>
              <span>{board.samples.length} 条可读样本</span>
              <span>
                候选引用命中：
                {board.gates.citation_fraction === null
                  ? "待测"
                  : Math.round(board.gates.citation_fraction * 100) + "%"}
                （{board.gates.citation_denominator} 组）
              </span>
            </div>
            {!!board.gates.reasons.length && (
              <p role="alert">
                {board.gates.reasons.map((k) => errors[k] ?? k).join("、")}
              </p>
            )}
            {!!board.gates.missing.length && (
              <p>
                待补记录：
                {board.gates.missing.map((k) => errors[k] ?? k).join("、")}
              </p>
            )}
          </div>
        )}
      </AdminPanel>
      {board && space.role === "owner" && (
        <AdminPanel part="policy" title="发布条件">
          <details open={!policy}>
            <summary>登记门槛与候选流程</summary>
            <ProjectForm
              key={policy?.revision ?? 0}
              busy={busy}
              submit="保存发布条件"
              fields={[
                {
                  key: "release",
                  label: "版本",
                  required: true,
                  initial: policy?.data.release ?? "2.20",
                },
                {
                  key: "latency",
                  label: "完成耗时 P95 上限（秒）",
                  kind: "number",
                  min: 1,
                  required: true,
                  initial: String(policy?.data.max_p95_seconds ?? 600),
                },
                {
                  key: "citation",
                  label: "引用命中率下限（%）",
                  kind: "number",
                  min: 0,
                  max: 100,
                  required: true,
                  initial: String(
                    Math.round(
                      (policy?.data.min_citation_fraction ?? 0.95) * 100,
                    ),
                  ),
                },
                {
                  key: "cost",
                  label: "每次已知模型费用上限（最小货币单位）",
                  kind: "number",
                  min: 0,
                  required: true,
                  initial: String(policy?.data.max_cost_minor ?? 0),
                },
                {
                  key: "enabled",
                  label: "本地对照",
                  required: true,
                  options: [
                    ["yes", "启用全部对照"],
                    ["ranked", "暂停检索对照"],
                    ["grounded_draft", "暂停答复对照"],
                    ["field_checked", "暂停字段证据校验对照"],
                    ["no", "暂停全部对照"],
                  ],
                  initial:
                    policy?.data.candidate_enabled === false
                      ? "no"
                      : (policy?.data.paused_candidate ?? "yes"),
                },
                { key: "reason", label: "依据或回退原因", required: true },
              ]}
              send={(f) =>
                post("/policy", {
                  expected_revision: policy?.revision ?? 0,
                  release: f.release,
                  max_p95_seconds: Number(f.latency),
                  min_citation_fraction: Number(f.citation) / 100,
                  max_cost_minor: Number(f.cost),
                  candidate_enabled: f.enabled !== "no",
                  paused_candidate: [
                    "ranked",
                    "grounded_draft",
                    "field_checked",
                  ].includes(f.enabled)
                    ? f.enabled
                    : null,
                  reason: f.reason,
                })
              }
            />
          </details>
        </AdminPanel>
      )}
      {board && (
        <AdminPanel part="samples" title="岗位任务样本">
          {canEdit(space.role) && policy && (
            <details>
              <summary>登记一条任务</summary>
              <ProjectForm
                busy={busy}
                submit="登记样本"
                fields={[
                  {
                    key: "opportunity_id",
                    label: "关联商机",
                    required: true,
                    options: projects.map((v) => [v.id, v.title]),
                  },
                  {
                    key: "role",
                    label: "岗位任务",
                    required: true,
                    options: Object.entries(roles),
                  },
                  {
                    key: "question",
                    label: "待完成的问题",
                    kind: "textarea",
                    required: true,
                  },
                  {
                    key: "baseline_tool",
                    label: "原流程或工具",
                    required: true,
                  },
                  {
                    key: "authorization_ref",
                    label: "数据使用依据",
                    required: true,
                  },
                  {
                    key: "evidence_quote",
                    label: "原文答案（无答案留空）",
                    kind: "textarea",
                  },
                  {
                    key: "difficulty",
                    label: "难度",
                    required: true,
                    options: [
                      ["routine", "常规"],
                      ["complex", "复杂"],
                      ["insufficient", "资料不足"],
                    ],
                  },
                  {
                    key: "provenance",
                    label: "样本来源",
                    required: true,
                    options: Object.entries(origin),
                  },
                ]}
                send={(f) =>
                  post("/samples", { ...f, answerable: !!f.evidence_quote })
                }
              />
            </details>
          )}
          {!board.samples.length ? (
            <AdminEmpty title="还没有可查看的任务样本。" icon="review">
              {policy
                ? canEdit(space.role)
                  ? "请先登记一条任务，再选择样本开展复核。"
                  : "空间成员登记任务后，可在此核对样本。"
                : "请先由空间负责人登记发布条件。"}
            </AdminEmpty>
          ) : (
            <Field label="查看任务">
              <select
                className={fieldClass}
                value={selected}
                onChange={(e) => setSelected(e.target.value)}
              >
                <option value="">选择已登记样本</option>
                {board?.samples.map((s) => (
                  <option value={s.id} key={s.id}>
                    {roles[s.data.role]} · {s.data.question}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {sample && (
            <section className="mt-3 space-y-2" key={sample.id}>
              <p>
                {origin[sample.data.provenance]} ·{" "}
                {sample.data.split === "holdout" ? "留出客户组" : "开发客户组"}{" "}
                · {sample.data.release} · 原流程：{sample.data.baseline_tool}
              </p>
              <p className="break-all">
                来源修订 {sample.data.source_revision}
              </p>
              {sample.data.observations.map((o, i) => (
                <p key={i}>
                  {o.workflow === "baseline" ? "原流程" : "辅助流程"} ·{" "}
                  {outcomes[o.outcome]} · {o.duration_seconds} 秒 {o.reason}
                </p>
              ))}
              {canReview(space.role) && (
                <>
                  <details>
                    <summary>记录一次实际办理</summary>
                    <ProjectForm
                      busy={busy}
                      submit="保存办理记录"
                      send={observe}
                      fields={[
                        {
                          key: "workflow",
                          label: "办理方式",
                          required: true,
                          options: [
                            ["baseline", "原流程"],
                            ["assisted", "辅助流程"],
                          ],
                        },
                        {
                          key: "started_at",
                          label: "开始时间",
                          required: true,
                          kind: "datetime-local",
                        },
                        {
                          key: "ended_at",
                          label: "结束时间",
                          required: true,
                          kind: "datetime-local",
                        },
                        {
                          key: "outcome",
                          label: "结果",
                          required: true,
                          options: Object.entries(outcomes),
                        },
                        {
                          key: "revisions",
                          label: "人工修订次数",
                          kind: "number",
                          min: 0,
                          required: true,
                          initial: "0",
                        },
                        {
                          key: "business_error",
                          label: "业务错误",
                          required: true,
                          initial: "none",
                          options: [
                            ["none", "无"],
                            ["privacy", "越权"],
                            ["hard_qualification", "硬资质误判"],
                            ["deadline", "错截止"],
                            ["expired", "引用或提示已过期"],
                            ["missed_reminder", "漏提醒"],
                            ["other", "其他"],
                          ],
                        },
                        { key: "reason", label: "未完成、排除或例外原因" },
                        {
                          key: "model_cost_minor",
                          label: "模型成本（未知留空）",
                          kind: "number",
                          min: 0,
                        },
                        {
                          key: "human_cost_minor",
                          label: "人工成本（未知留空）",
                          kind: "number",
                          min: 0,
                        },
                      ]}
                    />
                  </details>
                  {policy?.data.candidate_enabled && (
                    <ProjectForm
                      busy={busy}
                      submit="生成盲评对照"
                      fields={[
                        {
                          key: "candidate",
                          label: "对照模块",
                          required: true,
                          initial:
                            policy.data.paused_candidate === "ranked"
                              ? "grounded_draft"
                              : "ranked",
                          options: [
                            ["ranked", "检索排序，与原文顺序对比"],
                            [
                              "field_checked",
                              "字段证据校验（试验），与当前检索对比",
                            ],
                            [
                              "grounded_draft",
                              "据原文整理答复，与同一检索结果对比",
                            ],
                          ].filter(
                            ([value]) => value !== policy.data.paused_candidate,
                          ) as [string, string][],
                        },
                        {
                          key: "limit",
                          label: "双方引用上限",
                          kind: "number",
                          min: 1,
                          max: 5,
                          initial: "2",
                          required: true,
                        },
                      ]}
                      send={(f) =>
                        post("/samples/" + sample.id + "/replay", {
                          expected_revision: sample.revision,
                          candidate: f.candidate,
                          baseline:
                            f.candidate === "ranked"
                              ? "source_order"
                              : "ranked",
                          reference_limit: Number(f.limit),
                        })
                      }
                    />
                  )}
                </>
              )}
              {sample.data.comparisons.map((c) => (
                <details key={c.id}>
                  <summary>
                    对照 {c.id.slice(0, 8)} · {c.ratings} 份评审
                  </summary>
                  {Object.entries(c.outputs).map(([key, value]) => (
                    <section key={key} className="my-2">
                      <strong>
                        答复 {key} {c.methods ? methods[c.methods[key]] : ""}
                      </strong>
                      <p>{value.text}</p>
                      <QualityCitationReview
                        key={token + sample.data.source_revision + key}
                        references={value.references}
                        hint={value.review_hint}
                        open={(row) =>
                          openContext(sample.data.source_revision, row)
                        }
                      />
                    </section>
                  ))}
                  {c.disagreement !== null && (
                    <p>
                      {c.disagreement ? "独立意见存在分歧" : "独立意见一致"}
                    </p>
                  )}
                  {c.can_rate && canReview(space.role) && (
                    <ProjectForm
                      busy={busy}
                      submit="提交独立评审"
                      fields={[
                        {
                          key: "preferred",
                          label: "选择",
                          required: true,
                          options: [
                            ["A", "答复 A"],
                            ["B", "答复 B"],
                            ["tie", "相当"],
                            ["neither", "均不适用"],
                          ],
                        },
                        { key: "reason", label: "判断依据", required: true },
                      ]}
                      send={(f) =>
                        post("/samples/" + sample.id + "/reviews", {
                          ...f,
                          expected_revision: sample.revision,
                          replay_id: c.id,
                        })
                      }
                    />
                  )}
                </details>
              ))}
            </section>
          )}
        </AdminPanel>
      )}
      {board && (
        <>
          <AdminPanel part="results" title="岗位成效">
            {board.metrics.length === 0 ? (
              <AdminEmpty icon="outcomes" title="尚无办理记录。">
                登记办理结果后，可按岗位核对完成情况与成本。
              </AdminEmpty>
            ) : (
              <div
                className={css.metrics}
                tabIndex={0}
                role="region"
                aria-label="岗位成效横向表格"
              >
                <table>
                  <thead>
                    <tr>
                      {[
                        "任务 / 来源",
                        "方式",
                        "完成 / 分母",
                        "放弃 / 失败 / 排除",
                        "P95 秒",
                        "模型 / 人工成本（已知合计）",
                        "单次模型 / 人工均费（费用已知的完成项）",
                        "未知成本项（模型 / 人工）",
                        "过期 / 漏提醒",
                      ].map((h) => (
                        <th className="p-2 text-left" key={h}>
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {board.metrics.map((m) => (
                      <tr key={[m.role, m.provenance, m.workflow].join(".")}>
                        <td>
                          {roles[m.role]} / {origin[m.provenance]}
                        </td>
                        <td>{m.workflow === "baseline" ? "原流程" : "辅助"}</td>
                        <td>
                          {m.completed} / {m.denominator}
                        </td>
                        <td>
                          {m.abandoned} / {m.failed} / {m.excluded}
                        </td>
                        <td>{m.p95_seconds ?? "待测"}</td>
                        <td>
                          {m.model_cost_minor.known_total} /{" "}
                          {m.human_cost_minor.known_total}
                        </td>
                        <td>
                          {m.model_cost_minor.mean_per_known_task ?? "待测"} /{" "}
                          {m.human_cost_minor.mean_per_known_task ?? "待测"}
                        </td>
                        <td>
                          {m.model_cost_minor.unknown} /{" "}
                          {m.human_cost_minor.unknown}
                        </td>
                        <td>
                          {m.business_errors?.expired ?? 0} /{" "}
                          {m.business_errors?.missed_reminder ?? 0}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </AdminPanel>
          {board.service && (
            <AdminPanel part="service" title="服务工单时效">
              <p>
                窗口内登记或更新 {board.service.cases} 单 · 已超期{" "}
                {board.service.overdue} / 有时限 {board.service.sla_denominator}{" "}
                单 · 未设时限 {board.service.unknown_target} 单 · 重新打开{" "}
                {board.service.reopened} 单
              </p>
              <p>
                首次响应 P95{" "}
                {board.service.first_response_p95_minutes ?? "待测"} 分钟（
                {board.service.first_response_denominator} 单有响应记录）
              </p>
              <p>
                重复候选 {board.service.duplicate_candidates ?? 0} 次 ·
                服务提交至销售接手 P95{" "}
                {board.service.handoff_p95_seconds ?? "待测"} 秒（
                {board.service.handoff_denominator ?? 0} 项）
              </p>
            </AdminPanel>
          )}
          {board.protocol_reference && (
            <AdminPanel part="memory" title="可选执行器与记忆">
              <details>
                <summary>
                  离线对照 · {board.protocol_reference.measured_on}
                </summary>
                <p>固定输入与本地协议回放。真实提供方尚待测量。</p>
                {board.protocol_reference.harness.map((h) => (
                  <p key={h.name}>
                    {h.name} · {h.cases} 例 · P95 {h.p95_ms} 毫秒 ·{" "}
                    {h.tool_calls} 次工具调用
                  </p>
                ))}
                {board.protocol_reference.memory.map((m) => (
                  <p key={m.name}>
                    {{
                      none: "仅本地",
                      memmy: "Memmy",
                      memos: "MemOS",
                      both: "Memmy + MemOS",
                    }[m.name] ?? m.name}{" "}
                    · {m.cases} 例 · 相关引用 {m.matched}/{m.expected} ·
                    无关引用 {m.irrelevant}
                  </p>
                ))}
              </details>
            </AdminPanel>
          )}
          <AdminPanel part="runs" title="运行额度与来源状态">
            {!board.operational.runs.length && <p>窗口内暂无运行记录。</p>}
            <p>
              排队至首阶段 P95：
              {board.operational.queue_wait_p95_seconds ?? "待测"} 秒（
              {board.operational.queue_wait_denominator} 项） · 阶段执行 P95：
              {board.operational.stage_p95_seconds ?? "待测"} 秒（
              {board.operational.stage_denominator} 项）
            </p>
            {board.operational.recent_failures?.length > 0 && (
              <details>
                <summary>追查最近失败</summary>
                {board.operational.recent_failures.map((r) => (
                  <p key={r.run_id}>
                    {r.workflow} · {r.error ?? r.status} · 运行 {r.run_id}
                  </p>
                ))}
              </details>
            )}
            {board.operational.runs.map((r) => (
              <p key={r.status}>
                {r.status} · {r.count} 次 · 已入账 {r.booked_minor} / 预算{" "}
                {r.budget_minor} · 预留 {r.reserved_minor}
              </p>
            ))}
            {board.operational.sources.map((s) => (
              <p key={s.id}>
                {s.name} · {s.status}
                {s.error ? " · " + s.error : ""}
              </p>
            ))}
          </AdminPanel>
        </>
      )}
    </div>
  );
}
