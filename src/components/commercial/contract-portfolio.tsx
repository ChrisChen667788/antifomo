"use client";
import { useEffect, useRef, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { TeamPanelProps } from "./r21-shared";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import {
  MeasurementSummary,
  measurementErrors,
  type MeasurementAudit,
} from "./portfolio-measurement";
import styles from "./response-collaboration.module.css";
type Field = {
  type?: string;
  format?: string;
  minLength?: number;
  maxLength?: number;
  pattern?: string;
  minimum?: number;
  maximum?: number;
  enum?: string[];
  items?: Field;
  anyOf?: Field[];
};
type Action = { label: string; area: string; fields: Record<string, Field> };
type Metrics = {
  approved: boolean;
  published: boolean;
  result: MeasurementAudit & {
    definition: { metric: string; period: string; population: string };
    tasks: number;
    decision: string;
    costs: Record<string, number>;
    missing_cost_categories?: string[];
    cost_by_category?: Record<string, number>;
    currency: string | null;
    groups: {
      method: string;
      n: number;
      missing: number;
      independent_rate: number;
      stage_seconds?: Record<string, number>;
      origin?: string;
      configuration?: string;
      entry?: string;
      difficulty?: string;
      seconds: number;
      role: string;
    }[];
    pairs: Record<
      string,
      {
        paired: number;
        usable: number;
        failures: number;
        delta_seconds: number | null;
        stage_delta_seconds?: Record<string, number> | null;
        denominator?: number;
        exclusion_reasons?: Record<string, number>;
      }
    >;
  };
  lessons: { practice: string; applicability: string }[];
  pending: { practice: string; counterexample: boolean; task: string }[];
};
type Contract = {
  lot: string;
  line: string;
  amount: number;
  currency: string;
  stale: boolean;
  verified?: object;
  closed?: object;
  balances: number[];
  days: number;
  notice: string;
  pending: string[];
  signers: string[];
  signatures: object[];
  comparisons: Record<
    string,
    { expected: string; observed: string; matches: boolean; page: number }
  >;
  batches: Record<
    string,
    { owner: string; due: string; accepted?: object; requirement: string }
  >;
  receipts: Record<
    string,
    {
      amount: number;
      phase: number;
      reverse: string | null;
      bank?: { bank_reference: string; booked: string };
    }
  >;
  bookings: Record<
    string,
    {
      member: string;
      share: number;
      confirmed?: string;
      released?: string;
      expires: string;
    }
  >;
  sites: Record<string, { minutes: number; calendar: string }>;
  tickets: Record<
    string,
    {
      reason: string;
      offer?: { note: string };
      tests: { result: string }[];
      closed?: object;
    }
  >;
  service: {
    tickets: {
      ticket: string;
      site: string;
      seconds: number;
      gap_seconds: number;
      unresolved: boolean;
      partner_overdue: boolean;
      follow_up: boolean;
      owner: string;
    }[];
    risks: string[];
  };
};
type View = {
  basis: string;
  revision: number;
  organization: string;
  partner_batches?: Record<string, string>;
  members: Record<string, string>;
  actions: Record<string, Action>;
  contracts: Record<string, Contract>;
  currency: string | null;
  ceiling: string | null;
  metrics: {
    earliest_notice: string | null;
    current: Record<string, number>;
    protocols: Record<string, Metrics>;
  };
};
const captions: Record<string, string> = {
  lot: "标包",
  line: "订单行",
  currency: "币种",
  amount: "金额 · 分",
  signers: "签署方 · 按顺序每行一方",
  end: "结束时间",
  notice_days: "提前通知天数",
  original: "原件 SHA-256",
  amounts: "各期金额 · 每行一期，单位为分",
  tax: "税额 · 分",
  retained: "保留款 · 分",
  trigger: "触发条件",
  document: "盖章件 SHA-256",
  page: "页码",
  clause: "条款位置",
  field: "核对字段",
  observed: "实际记录",
  evidence: "依据编号",
  signer: "回执签署方",
  batch: "批次",
  phase: "期次",
  owner: "负责人",
  requires: "前置批次 · 每行一项，无则留空",
  customer: "客户配合项",
  requirement: "验收要求",
  due: "到期时间",
  booking: "预约号",
  member: "成员",
  skill: "技能岗位",
  start: "开始时间",
  share: "占用比例 %",
  decision: "决定",
  effective: "生效时间",
  reason: "原因",
  reference: "关联编号",
  receipt: "到账凭据编号",
  bank_reference: "银行流水唯一编号",
  booked: "银行入账时间",
  reverse: "冲正对应原凭据 · 可选",
  responsibility: "责任归属",
  successor: "后续合同",
  site: "站点",
  calendar: "值守日历",
  minutes: "时限 · 分钟",
  ticket: "工单",
  tickets: "工单号 · 每行一单",
  component: "服务组件",
  note: "备注",
  party: "等待方或伙伴批次",
  requirements: "必验项 · 每行一项",
  follow_up: "复联时间",
  scope: "协作范围",
  cause: "共因",
  mode: "窗口性质",
  version: "输入版本 SHA-256",
  environment: "测试环境",
  result: "测试结论",
  period: "期间",
  metric: "指标",
  denominator: "分母",
  exclude: "排除项",
  direction: "目标方向",
  unit: "单位",
  min_tasks: "每组最低可比题数",
  participant: "参与人匿名码（64 位小写十六进制）",
  window_start: "评测开始时间",
  window_end: "评测结束时间",
  planned_tasks: "计划题数",
  min_people: "每组每种方法最低人数",
  population: "样本群体",
  target: "独立完成目标 %",
  task: "匿名任务 SHA-256",
  role: "岗位",
  difficulty: "任务难度",
  method: "处理方式",
  configuration: "配置与版本",
  entry: "入岗分组",
  outcome: "完成情况",
  origin: "记录来源",
  stage: "计时环节",
  rating: "评分 · 0–5",
  equipment: "成本项编号",
  category: "成本类别",
  native: "原生流程 %",
  local: "本地模型 %",
  practice: "去标识方法",
  applicability: "适用条件",
  until: "复核截止",
};
const names: Record<string, string> = {
  accept: "接受",
  return: "退回",
  reject: "拒绝",
  confirm: "确认",
  release: "释放",
  amount: "金额（分）",
  schedule: "工期",
  scope: "范围",
  clause: "责任",
  payment: "付款",
  acceptance: "验收",
  customer_tasks: "客户配合",
  customer: "客户",
  internal: "内部",
  unresolved: "待核",
  pass: "通过",
  fail: "失败",
  maintenance: "维护",
  freeze: "冻结",
  synthetic: "合成",
  employee: "员工",
  instrumented: "系统计时",
  manual: "人工登记",
  independent: "独立完成",
  guided: "带教完成",
  proxy: "代做",
  timeout: "超时",
  wrong: "错误",
  refused: "拒答",
  active: "有效操作",
  background: "后台",
  review: "复核",
  rework: "返工",
  wait: "等待",
  new: "新人",
  experienced: "熟手",
  basic: "基础",
  advanced: "进阶",
  complex: "复杂",
  sales: "销售",
  sa: "售前",
  delivery: "交付",
  finance: "财务",
  legal: "法务",
  manager: "主管",
  service: "服务",
  native: "原生",
  local: "本地模型",
  memory: "可选记忆",
  lower: "越低越好",
  higher: "越高越好",
  rate: "比例",
  seconds: "秒",
  hardware: "硬件",
  integration: "集成",
  training: "培训",
  inference: "推理",
  revoke: "撤回",
  weekdays_utc: "工作日 09–18 UTC",
  "24x7": "全天",
  insufficient: "证据不足",
  manual_review: "待人工评审",
  missing_run: "缺少一组记录",
  origin_mismatch: "计时来源不同",
  assisted_or_failed: "非独立完成",
  simultaneous_methods: "同人跨方法计时重叠",
  no_active_time: "无有效计时",
  restrict: "建议限制",
};
const errors: Record<string, string> = {
  portfolio_not_linked: "请先在组织管理中绑定本项目。",
  portfolio_role: "当前组织身份或岗位无法访问。",
  portfolio_identity: "请先完成独立身份复核。",
  portfolio_original_unchecked: "请先逐项核对原件、分期与所有签约方回执。",
  portfolio_ceiling: "本次金额会超过已签发额度。",
  portfolio_schedule_total: "分期合计与合同金额不符，或税额及保留款超额。",
  portfolio_independent_review: "需要另一位获权成员复核。",
  portfolio_signing_order: "请按合同约定的顺序登记。",
  portfolio_resource_full: "当前时段资源不足。",
  portfolio_window_collision: "维护时段或资源冲突。",
  portfolio_period_locked: "期间已冻结，请建立新的评测编号。",
};
function formType(field: Field) {
  return field.anyOf?.find((f) => f.type !== "null") ?? field;
}
function collect(schema: Record<string, Field>, form: FormData) {
  return Object.fromEntries(
    Object.entries(schema).map(([k, raw]) => {
      const v = String(form.get(k) ?? "").trim(),
        f = formType(raw);
      if (!v && raw.anyOf) return [k, null];
      if (f.type === "array")
        return [
          k,
          v
            .split(/\r?\n/)
            .map((s) => s.trim())
            .filter(Boolean)
            .map((x) => (f.items?.type === "integer" ? Number(x) : x)),
        ];
      if (f.format === "date-time") return [k, new Date(v).toISOString()];
      if (f.type === "integer") return [k, Number(v)];
      return [k, v];
    }),
  );
}
const human = (text: string) =>
  text.replaceAll("_", " ").replace(/^\w/, (s) => s.toUpperCase());
const money = (c: Contract, minor: number) =>
  new Intl.NumberFormat(undefined, {
    style: "currency",
    currency: c.currency,
  }).format(minor / 100);
function FormFields({
  operation,
  fields,
  view,
  en,
}: {
  fields: Record<string, Field>;
  operation: string;
  view: View;
  en: boolean;
}) {
  return (
    <div className={styles.compare}>
      {Object.entries(fields).map(([k, raw]) => {
        const f = formType(raw),
          required = !raw.anyOf && k !== "requires";
        const list =
          k === "party" && operation === "partner"
            ? (view.partner_batches ?? {})
            : ["owner", "member"].includes(k)
              ? view.members
              : f.enum
                ? Object.fromEntries(
                    f.enum.map((e) => [e, en ? human(e) : (names[e] ?? e)]),
                  )
                : null;
        const props = { name: k, required };
        return (
          <label key={k}>
            {operation === "reconcile" && k === "evidence"
              ? en
                ? "Statement SHA-256"
                : "银行对账单 SHA-256"
              : en
                ? human(k) +
                  (["amount", "tax", "retained", "amounts"].includes(k)
                    ? " · minor units"
                    : "")
                : (captions[k] ?? k)}
            {list ? (
              <select {...props}>
                {Object.entries(list).map(([v, s]) => (
                  <option key={v} value={v}>
                    {s}
                  </option>
                ))}
              </select>
            ) : f.type === "array" ? (
              <textarea
                {...props}
                rows={3}
                placeholder={en ? "One per line" : "每行一项"}
              />
            ) : (
              <input
                {...props}
                type={
                  f.type === "integer"
                    ? "number"
                    : f.format === "date-time"
                      ? "datetime-local"
                      : "text"
                }
                step={f.format === "date-time" ? 1 : undefined}
                min={f.minimum}
                max={f.maximum}
                minLength={f.minLength}
                maxLength={f.maxLength}
                pattern={f.pattern?.includes("64") ? f.pattern : undefined}
              />
            )}
          </label>
        );
      })}
    </div>
  );
}
export function ContractPortfolio(p: TeamPanelProps) {
  const en = p.lang === "en";
  const t = (a: string, b: string) => (en ? b : a);
  const [view, setView] = useState<View>();
  const [area, setArea] = useState("contracts");
  const [chosen, choose] = useState("");
  const [action, pick] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, say] = useState("");
  const [dirty, setDirty] = useState(false);
  const current = useRef<AbortController | null>(null);
  const path = projectPath(p.opportunity.id) + "/fulfilment/portfolio";
  useWorkspaceUnsaved(dirty);
  useEffect(() => () => current.current?.abort(), []);
  async function run(data?: FormData) {
    if (current.current) return;
    const controller = new AbortController();
    current.current = controller;
    setBusy(true);
    say("");
    try {
      const id = String(data?.get("contract") ?? key ?? "").trim();
      const result = await commercialRequest<View>(path, p.token, {
        cache: "no-store",
        signal: controller.signal,
        ...(data && view && spec
          ? sendJSON({
              organization: view.organization,
              expected_revision: view.revision,
              basis: view.basis,
              action: op,
              contract: area === "metrics" ? null : id,
              fields: collect(spec.fields, data),
              idempotency_key: crypto.randomUUID(),
            })
          : {}),
      });
      if (!controller.signal.aborted) {
        setView(result);
        setDirty(false);
        if (data) {
          if (op === "open") choose(id);
          say(t("已登记，未向外部发送。", "Recorded internally."));
        }
      }
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof CommercialApiError) {
        if ([401, 403, 404].includes(e.status)) {
          setView(undefined);
          setDirty(false);
        }
        if (e.status === 401) p.onExpired();
        if (measurementErrors[e.code]) {
          say(measurementErrors[e.code][en ? 1 : 0]);
          return;
        }
        if (!en && errors[e.code]) {
          say(errors[e.code]);
          return;
        }
      }
      say(
        t(
          "无法核实当前版本、身份或输入。请核对分工、已签发额度与前置记录。",
          "Check organization membership, award, version and prerequisites.",
        ),
      );
    } finally {
      if (current.current === controller) {
        current.current = null;
        setBusy(false);
      }
    }
  }
  function change(fn: () => void) {
    if (
      !dirty ||
      window.confirm(
        t("放弃本次尚未登记的输入？", "Discard the current draft?"),
      )
    ) {
      setDirty(false);
      fn();
    }
  }
  const keys = Object.keys(view?.contracts ?? {});
  const key = keys.includes(chosen) ? chosen : keys[0];
  const c = view?.contracts[key];
  const options = Object.entries(view?.actions ?? {}).filter(
    ([, a]) => a.area === area,
  );
  const op = options.some(([id]) => id === action) ? action : options[0]?.[0];
  const spec = view?.actions[op];
  return (
    <details
      className={styles.shell}
      onToggle={(e) => {
        if (e.currentTarget.open) {
          if (!view) void run();
        } else if (dirty) e.currentTarget.open = true;
        else {
          current.current?.abort();
          current.current = null;
          setView(undefined);
          setBusy(false);
        }
      }}
    >
      <summary>
        {t("合同履约与成效核对", "Contract delivery and measurement")}
      </summary>
      <div className={styles.bar}>
        {Object.entries({
          contracts: t("合同与回款", "Contracts"),
          service: t("站点服务", "Sites"),
          metrics: t("同题评测", "Evaluation"),
        }).map(([id, label]) => (
          <button
            key={id}
            type="button"
            disabled={busy}
            aria-pressed={area === id}
            onClick={() =>
              change(() => {
                setArea(id);
                pick("");
              })
            }
          >
            {label}
          </button>
        ))}
        <button
          disabled={busy}
          type="button"
          onClick={() => change(() => void run())}
        >
          {dirty
            ? t("放弃修改并刷新", "Discard and reload")
            : t("刷新合同台账", "Refresh portfolio")}
        </button>
      </div>
      <p role="status">
        {busy ? t("正在核实组织与项目权限…", "Checking access…") : notice}
      </p>
      {view && (
        <fieldset disabled={busy}>
          <p className={styles.caption}>
            {t(
              "内部核对 · 不代签、不转账、不自动扣款。",
              "Internal review only. No external actions.",
            )}{" "}
            {view.ceiling
              ? t("会签金额", "Approved amount") +
                " " +
                view.currency +
                " " +
                view.ceiling
              : t("项目尚无有效会签。", "No active award.")}
          </p>
          {area !== "metrics" && (
            <>
              {c ? (
                <>
                  <label>
                    {t("当前合同", "Contract")}
                    <select
                      value={key}
                      onChange={(e) => change(() => choose(e.target.value))}
                    >
                      {keys.map((k) => (
                        <option key={k}>{k}</option>
                      ))}
                    </select>
                  </label>
                  <div className={styles.row}>
                    <strong>
                      {c.lot} · {c.line} · {money(c, c.amount)}
                    </strong>
                    <span>
                      {c.stale
                        ? t("需重核", "Recheck")
                        : c.closed
                          ? t("已结项", "Closed")
                          : c.verified
                            ? t("已核实", "Verified")
                            : t("待核实", "Pending")}
                    </span>
                  </div>
                  <p>
                    {t("最晚通知", "Notify by")}{" "}
                    {new Date(c.notice).toLocaleDateString()} · {c.days}{" "}
                    {t("天", "days")} · {t("最早需处理", "Earliest")}{" "}
                    {view.metrics.earliest_notice ?? "—"}
                  </p>
                  {area === "contracts" ? (
                    <>
                      <div className={styles.compare}>
                        <div>
                          <b>{t("签署回执", "Receipts")}</b>
                          <p>
                            {c.signatures.length} / {c.signers.length} ·{" "}
                            {c.signers[c.signatures.length] ?? "—"}
                          </p>
                        </div>
                        <div>
                          <b>{t("未结余款", "Outstanding")}</b>
                          <p>
                            {c.balances.length
                              ? money(
                                  c,
                                  c.balances.reduce((sum, v) => sum + v, 0),
                                )
                              : "—"}
                          </p>
                        </div>
                        <div>
                          <b>{t("未决变更", "Pending changes")}</b>
                          <p>{c.pending.join(" · ") || "—"}</p>
                        </div>
                      </div>
                      {c.balances.map((n, i) => (
                        <div className={styles.row} key={i}>
                          <span>
                            {t("期次", "Phase")} {i + 1}
                          </span>
                          <strong>{money(c, n)}</strong>
                        </div>
                      ))}
                      {Object.entries(c.comparisons).map(([k, r]) => (
                        <div key={k} className={styles.row}>
                          <b>
                            {en ? human(k) : names[k]} · p.{r.page}
                          </b>
                          <span>
                            {r.matches
                              ? t("一致", "Matches")
                              : r.expected + " / " + r.observed}
                          </span>
                        </div>
                      ))}
                      {Object.entries(c.batches).map(([k, b]) => (
                        <div key={k} className={styles.row}>
                          <b>
                            {k} · {b.requirement}
                          </b>
                          <span>
                            {view.members[b.owner]} ·{" "}
                            {new Date(b.due).toLocaleString()} ·{" "}
                            {b.accepted
                              ? t("已验收", "Accepted")
                              : t("未验收", "Pending")}
                          </span>
                        </div>
                      ))}
                      {Object.entries(c.bookings).map(([id, b]) => (
                        <div key={id} className={styles.row}>
                          <b>
                            {id} · {view.members[b.member]} {b.share}%
                          </b>
                          <span>
                            {b.released
                              ? t("已释放", "Released")
                              : b.confirmed
                                ? t("已预约", "Booked")
                                : new Date(b.expires).toLocaleString()}
                          </span>
                        </div>
                      ))}
                      {Object.entries(c.receipts).map(([id, r]) => (
                        <div key={id} className={styles.row}>
                          <b>
                            {id} · {t("第", "Phase ")}
                            {r.phase}
                            {t("期", "")} ·{" "}
                            {r.bank
                              ? t("已对账", "Matched")
                              : t("待核流水", "Unchecked")}
                          </b>
                          <span>
                            {r.reverse ? "−" : ""}
                            {money(c, r.amount)}
                          </span>
                        </div>
                      ))}
                    </>
                  ) : (
                    <>
                      {Object.entries(c.sites).map(([k, s]) => (
                        <div key={k} className={styles.row}>
                          <b>{k}</b>
                          <span>
                            {s.calendar} · {s.minutes} min
                          </span>
                        </div>
                      ))}
                      <p>
                        {t("需重核站点", "Review sites")} ·{" "}
                        {c.service.risks.join(" / ") || "—"}
                      </p>
                      {c.service.tickets.map((r) => (
                        <div key={r.ticket} className={styles.row}>
                          <div>
                            <b>
                              {r.site} · {r.ticket} · {view.members[r.owner]}
                            </b>
                            <p>
                              {c.tickets[r.ticket].reason}{" "}
                              {c.tickets[r.ticket].offer?.note}
                            </p>
                          </div>
                          <span>
                            {Math.ceil(r.seconds / 60)} min · {t("空档", "Gap")}{" "}
                            {r.gap_seconds} s ·{" "}
                            {r.partner_overdue
                              ? t("伙伴逾期", "Partner late")
                              : r.follow_up
                                ? t("待复联", "Follow up")
                                : r.unresolved
                                  ? t("待核实", "Open")
                                  : t("已核实", "Verified")}
                          </span>
                        </div>
                      ))}
                    </>
                  )}
                </>
              ) : (
                <p>
                  {t(
                    "请先关联有效签发并登记第一份合同。",
                    "Link an active award to register a contract.",
                  )}
                </p>
              )}
            </>
          )}
          {area === "metrics" && (
            <>
              <p>
                {t(
                  "只比较同题、同口径的可用样本。失败计入分母，未核实的时间差不折算为收入。",
                  "Same-task comparisons include failures. Time savings are separate from revenue.",
                )}
              </p>
              {Object.entries(view.metrics.protocols).map(([k, v]) => (
                <section key={k}>
                  <h5>
                    {k} · {v.result.definition.metric} ·{" "}
                    {v.result.definition.period} ·{" "}
                    {en
                      ? v.result.definition.population
                      : names[v.result.definition.population]}
                  </h5>
                  <p>
                    {v.published
                      ? t("期间已冻结", "Locked")
                      : v.approved
                        ? t("已复核", "Reviewed")
                        : t("待复核", "Pending")}{" "}
                    · {en ? human(v.result.decision) : names[v.result.decision]}
                  </p>
                  <MeasurementSummary en={en} audit={v.result} />
                  {v.result.groups.map((r, i) => (
                    <div className={styles.row} key={i}>
                      <b>
                        {en ? r.role : names[r.role]} ·{" "}
                        {en ? r.method : names[r.method]} · n={r.n}
                        <small>
                          {[r.entry, r.difficulty, r.origin]
                            .map((z) => z && (en ? human(z) : names[z]))
                            .filter(Boolean)
                            .map((z) => " · " + z)}
                          {r.configuration && " · " + r.configuration}
                        </small>
                      </b>
                      <span>
                        {t("独立完成", "Independent")}{" "}
                        {(100 * r.independent_rate).toFixed(1)}% · {r.seconds}s
                        · {t("计时缺失", "Missing")} {r.missing}
                        {r.stage_seconds && (
                          <small>
                            {Object.entries(r.stage_seconds).map(
                              ([key, n]) =>
                                " · " +
                                (en ? human(key) : names[key]) +
                                " " +
                                n +
                                "s",
                            )}
                          </small>
                        )}
                      </span>
                    </div>
                  ))}
                  {Object.entries(v.result.pairs).map(([id, r]) => (
                    <details key={id}>
                      <summary>
                        {en ? id : names[id]} · {t("可比", "Usable")} {r.usable}
                        /{v.result.tasks} · {t("有效工时差", "Work delta")}{" "}
                        {r.delta_seconds ?? "—"} s
                      </summary>
                      <p>
                        {t(
                          "原生用时减对照用时。仅比较同一来源、双方均独立完成的任务。等待和后台时间另列。",
                          "Native minus variant. Only independent, same-source pairs count. Waiting and background are separate.",
                        )}
                      </p>
                      <p>
                        {t("非独立完成", "Not independent")} {r.failures}/
                        {r.denominator ?? "—"} · {t("同源配对", "Paired")}{" "}
                        {r.paired}
                      </p>
                      {Object.entries(r.stage_delta_seconds ?? {}).map(
                        ([key, n]) => (
                          <p key={key}>
                            {en ? human(key) : names[key]} {n} s
                          </p>
                        ),
                      )}
                      {Object.entries(r.exclusion_reasons ?? {}).map(
                        ([key, n]) => (
                          <p key={key}>
                            {en ? human(key) : names[key]} {n}
                          </p>
                        ),
                      )}
                    </details>
                  ))}
                  {v.result.missing_cost_categories?.length ? (
                    <p>
                      {t("成本尚缺", "Missing costs")} ·{" "}
                      {v.result.missing_cost_categories
                        .map((z) => (en ? human(z) : names[z]))
                        .join(" / ")}
                    </p>
                  ) : null}
                  {v.result.currency && v.result.cost_by_category && (
                    <details>
                      <summary>
                        {t(
                          "分类成本与分摊（最小货币单位）",
                          "Categories and allocation in minor units",
                        )}
                      </summary>
                      {Object.entries({
                        ...v.result.cost_by_category,
                        ...v.result.costs,
                      }).map(([key, n]) => (
                        <p key={key}>
                          {en ? human(key) : names[key]} · {n}
                        </p>
                      ))}
                    </details>
                  )}
                  {v.result.currency && (
                    <p>
                      {v.result.currency} ·{" "}
                      {t("分摊合计（分）", "Cost in minor units")}{" "}
                      {Object.values(v.result.costs).reduce((a, b) => a + b, 0)}
                    </p>
                  )}
                  {v.pending.map((l) => (
                    <p key={l.task}>
                      {l.counterexample
                        ? t("反例", "Counterexample")
                        : t("待审", "Pending")}{" "}
                      · {l.task} · {l.practice}
                    </p>
                  ))}
                  {v.lessons.map((l) => (
                    <p key={l.practice}>
                      {l.practice} · {l.applicability}
                    </p>
                  ))}
                </section>
              ))}
            </>
          )}
          {spec && (
            <>
              <label>
                {t("办理事项", "Action")}
                <select
                  value={op}
                  onChange={(e) => change(() => pick(e.target.value))}
                >
                  {options.map(([id, a]) => (
                    <option value={id} key={id}>
                      {en ? human(id) : a.label}
                    </option>
                  ))}
                </select>
              </label>
              <form
                key={[op, key, view.revision].join("/")}
                onInput={() => setDirty(true)}
                onSubmit={(e) => {
                  e.preventDefault();
                  void run(new FormData(e.currentTarget));
                }}
              >
                {op === "open" && (
                  <label>
                    {t("新合同编号", "New contract")}
                    <input name="contract" required maxLength={96} />
                  </label>
                )}
                {op === "protocol" && (
                  <p className={styles.caption}>
                    {t(
                      "员工评测须预先锁定起止时间、计划题数和最低人数。计划题数按不同题目计，同题多种方法只算一题。",
                      "Employee trials require a fixed window, task target and participant minimum. Count each task once across methods.",
                    )}
                  </p>
                )}
                {op === "measure" && (
                  <p className={styles.caption}>
                    {t(
                      "员工评测请使用随机发放的 64 位小写十六进制匿名码。同一人本期跨项目沿用同一码。不要填写姓名、邮箱或工号。",
                      "Use the same random 64-character lowercase hexadecimal code per employee across this period’s projects. Never use names, email addresses or staff IDs.",
                    )}
                  </p>
                )}
                <FormFields
                  operation={op}
                  fields={spec.fields}
                  view={view}
                  en={en}
                />
                <button
                  type="submit"
                  disabled={
                    area !== "metrics" &&
                    (!view.ceiling || (op !== "open" && !c))
                  }
                >
                  {en ? human(op) : spec.label}
                </button>
              </form>
            </>
          )}
        </fieldset>
      )}
    </details>
  );
}
