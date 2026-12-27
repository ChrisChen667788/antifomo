"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { ProjectForm, type ProjectField } from "./project-form";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { useWorkspaceNavigation, useReturnState } from "./workspace-navigation";
import { secondaryClass, canReview, Notice } from "./ui";
import { beijing } from "./bid-meeting-logic";
import styles from "./bid-meeting.module.css";
import layout from "./r19-pursuit.module.css";

type Fact = { quote: string; meeting_id: string; revision: number };
type Board = {
  opportunity_id: string;
  signal_revision: string;
  revision: number;
  closed: boolean;
  signal_title: string;
  discovery: string;
  meetings: {
    id: string;
    facts: string;
    at: string;
    revision: number;
    later: boolean;
  }[];
  questions: {
    label: string;
    topic: string;
    ask: string;
    fact?: Fact;
    quote: string;
    span: string | null;
  }[];
  prior: { alias: string; role: string }[];
  links: (Fact & {
    by: string;
    link_id: number;
    alias: string;
    role: string;
    via: string | null;
  })[];
  chain: {
    contacts: number;
    next: string;
    roles: { role: string; label: string; reached: string[]; lost: string[] }[];
  };
  options: Record<string, string>;
  route?: {
    option: string;
    basis: Fact;
    hypothesis: string;
    counterexample: string;
    stale: boolean;
    finding?: Fact & { outcome: string; interpretation: string };
  };
  slot?: {
    state: string;
    start: string;
    end: string;
    expired?: boolean;
    stale?: boolean;
    assignee: string | null;
    pooled?: boolean;
    requester: string;
    deliverable: string;
    reason?: string;
  };
  duty?: {
    eligible: boolean;
    assignee_ids?: string[];
    available: boolean;
    can_release: boolean;
    assigned_unavailable: boolean;
    recent: {
      revision: number;
      action: string;
      by: string;
      at: string;
      assignee: string | null;
      previous: string | null;
      reason?: string;
    }[];
  };
  objections: {
    id: string;
    revision: number;
    question: string;
    source: string;
    subject: string;
    open: string;
    version: string;
    scope: string;
    limitations: string;
    expires: string;
  }[];
  feedback_stale: boolean;
  feedback?: Fact & {
    objection_id: string;
    reaction: string;
    next_check: string;
  };
  plan?: {
    active: boolean;
    linked: boolean;
    changed: boolean;
    complete: boolean;
    feedback_stale: boolean;
    actions: {
      id: string;
      status: string;
      owner_id: string;
      title: string;
      due_at: string | null;
    }[];
    revisit?: Fact & { result: string; rationale: string };
  };
};
type Context = {
  b: Board;
  project: ProjectProps;
  busy: boolean;
  send: (action: string, fields: Record<string, unknown>) => Promise<boolean>;
};
type Pairs = [string, string][];
const input = (
  key: string,
  label: string,
  options?: Pairs,
  placeholder?: string,
): ProjectField => ({ key, label, options, required: true, placeholder });
const routes: Pairs = [
  ["incumbent", "沿用现状"],
  ["build", "客户自研"],
  ["vendor", "其他厂商"],
];
const reactions: Pairs = [
  ["accepted", "认可"],
  ["challenged", "提出反例"],
  ["unresolved", "尚未决定"],
];
const findings: Pairs = [
  ["supports", "支持原判断"],
  ["rejects", "推翻原判断"],
  ["unclear", "证据不足"],
];
const results: Pairs = [
  ["advance", "继续推进"],
  ["change", "调整分工或路线"],
  ["hold", "暂缓"],
];
const names = (list: Pairs, v: string) => list.find((a) => a[0] === v)?.[1];
const who = (c: Context, id: string | null) =>
  id === null
    ? "售前值班池"
    : c.project.assignees.find((m) => m.user_id === id)?.name || "成员待核";

export function JointDiscovery({
  project,
  feedbackOnly = false,
}: {
  project: ProjectProps;
  feedbackOnly?: boolean;
}) {
  if (!canReview(project.space.role)) return null;
  return (
    <Session
      key={project.space.space_id + project.opportunity.id + project.token}
      project={project}
      feedbackOnly={feedbackOnly}
    />
  );
}
function Session({
  project,
  feedbackOnly,
}: {
  project: ProjectProps;
  feedbackOnly: boolean;
}) {
  const [fromQueue] = useReturnState("r20-duty-focus", false);
  const [tab, open] = useState(
    feedbackOnly ? "feedback" : fromQueue ? "slot" : "discovery",
  );
  const origin = useRef<HTMLElement>(null);
  const [board, show] = useState<Board>();
  const action = useCommercialAction(project);
  const nav = useWorkspaceNavigation();
  const path =
    projectPath(project.opportunity.id) + "/sales-development/pursuit";
  const idem = useIdempotency();
  const generation = useRef(0);
  useEffect(() => {
    if (!board) return;
    const clear = () => {
      generation.current++;
      show(undefined);
    };
    const clock = setTimeout(
      clear,
      Math.max(
        0,
        Math.min(
          15 * 60000,
          ...board.objections.map((o) => Date.parse(o.expires) - Date.now()),
        ),
      ),
    );
    window.addEventListener("pagehide", clear);
    document.addEventListener("visibilitychange", clear);
    return () => {
      clearTimeout(clock);
      window.removeEventListener("pagehide", clear);
      document.removeEventListener("visibilitychange", clear);
    };
  }, [board]);
  async function send(name?: string, values?: Record<string, unknown>) {
    const turn = ++generation.current;
    const data =
      name && board
        ? {
            action: name,
            expected_revision: board.revision,
            signal_revision: board.signal_revision,
            ...values,
          }
        : null;
    if (!data) show(undefined);
    const reply = await action.perform(() =>
      commercialRequest<Board>(
        path,
        project.token,
        data
          ? sendJSON({ ...data, idempotency_key: idem({ path, ...data }) })
          : undefined,
      ),
    );
    if (!reply || turn !== generation.current || document.hidden) return false;
    if (reply.value.opportunity_id !== project.opportunity.id) {
      show(undefined);
      action.setError("商机已切换，请重新核实。");
      return false;
    }
    show(reply.value);
    if (data) action.setMessage("已保存至当前商机。");
    return true;
  }
  const openDuty = useEffectEvent(async () => {
    if (await send()) {
      origin.current?.focus({ preventScroll: true });
      origin.current?.scrollIntoView?.({ block: "start" });
    }
  });
  useEffect(() => {
    if (!fromQueue || feedbackOnly) return;
    const timer = setTimeout(() => void openDuty(), 0);
    return () => clearTimeout(timer);
  }, [fromQueue, feedbackOnly]);
  const ctx = {
    b: board!,
    project,
    busy: action.busy || !!board?.closed,
    send,
  };
  const tabs: Pairs = [
    ["discovery", "首访核实"],
    ["chain", "决策链"],
    ["route", "竞争路线"],
    ["slot", "售前协同"],
    ["feedback", "异议反馈"],
    ["plan", "共同下一步"],
  ];
  return (
    <section
      ref={origin}
      tabIndex={-1}
      className={styles.panel}
      aria-label="销售与售前联访"
    >
      <div className={layout.header}>
        <div>
          <strong>销售与售前联访</strong>
          <p className={styles.hint}>
            {board
              ? board.signal_title
              : "从商机原文和客户确认过的话开始，约定下一次共同行动。"}
          </p>
        </div>
        <button
          type="button"
          disabled={action.busy}
          className={secondaryClass}
          onClick={() => {
            if (!board || nav.canLeave()) void send();
          }}
        >
          {board ? "刷新联访" : feedbackOnly ? "回收异议反馈" : "打开联访"}
        </button>
      </div>
      <Notice error={action.error} message={action.message} />
      {board && (
        <>
          <nav aria-label="联访任务" className={layout.tabs}>
            {tabs.map(([key, label]) => (
              <button
                type="button"
                key={key}
                disabled={action.busy}
                aria-current={tab === key ? "page" : undefined}
                onClick={() => {
                  if (tab !== key && nav.canLeave()) open(key);
                }}
              >
                {label}
              </button>
            ))}
          </nav>
          <div className={styles.content} key={board.revision}>
            {board.closed && (
              <p className={styles.warning}>商机已关闭，仅可核读。</p>
            )}
            {tab === "discovery" && <Discovery {...ctx} />}
            {tab === "chain" && <Chain {...ctx} />}
            {tab === "route" && <Routes {...ctx} />}
            {tab === "slot" && <Resource {...ctx} />}
            {tab === "feedback" && <Feedback {...ctx} />}
            {tab === "plan" && <Plan {...ctx} />}
            <p className={styles.hint}>
              会后记录有变化时请刷新联访。切到后台或资料过期后清空此面板，最长保留
              15 分钟。
            </p>
          </div>
        </>
      )}
    </section>
  );
}

type EntryProps = {
  c: Context;
  action: string;
  fields: ProjectField[];
  label: string;
  later?: boolean;
  extra?: Record<string, unknown>;
};
function Citation({ c, action, fields, label, later, extra }: EntryProps) {
  const candidates = c.b.meetings.filter((m) => !later || m.later);
  const quotes = candidates.flatMap((m) =>
    m.facts
      .split(/[。；\n]/)
      .map((t) => t.trim())
      .filter((t) => t.length >= 4 && t.length <= 600)
      .map((quote) => ({ id: m.id, quote, at: m.at })),
  );
  if (!candidates.length)
    return (
      <p className={styles.notice}>
        {later
          ? "请先在「会后记录」登记建单后的新会谈。"
          : "请先在「会后记录」填写客户事实，待核问题不能作为依据。"}
      </p>
    );
  const full = quotes.length === 0;
  return (
    <ProjectForm
      busy={c.busy}
      fields={[
        ...(full
          ? [
              input(
                "meeting_id",
                "引用会谈",
                candidates.map((m) => [
                  m.id,
                  beijing(m.at) + " · " + m.facts.slice(0, 30),
                ]),
              ),
              input("quote", "客户事实原句"),
            ]
          : [
              input(
                "pin",
                "客户事实原句",
                quotes.map((q, i) => [
                  String(i),
                  beijing(q.at) + " · " + q.quote,
                ]),
              ),
            ]),
        ...fields,
      ]}
      submit={label}
      send={async ({ pin, ...f }) => {
        const selected = quotes[Number(pin)];
        return c.send(action, {
          ...f,
          ...(action === "link" && f.via === "direct" ? { via: null } : {}),
          ...extra,
          ...(selected
            ? { meeting_id: selected.id, quote: selected.quote }
            : {}),
        });
      }}
    />
  );
}
function Discovery(c: Context) {
  const { questions, discovery } = c.b;
  return (
    <>
      <div className={styles.notice}>
        <strong>{discovery}</strong>　已引证{" "}
        {questions.filter((q) => q.fact).length} / {questions.length}{" "}
        项。公告原句用于提问，只有会后记录才能补齐事实。
      </div>
      {questions.map((q) => (
        <article className={layout.question} key={q.topic}>
          <strong>{q.label}</strong>
          <div>
            {q.fact ? (
              <>
                <p>{q.fact.quote}</p>
                {q.quote && (
                  <details>
                    <summary>核对商机原句</summary>
                    <blockquote className={styles.quote}>{q.quote}</blockquote>
                  </details>
                )}
                <small className={styles.hint}>
                  会谈 {q.fact.meeting_id.slice(0, 8)} · 第 {q.fact.revision} 版
                </small>
              </>
            ) : (
              <>
                {q.quote && (
                  <blockquote className={styles.quote}>
                    原文　{q.quote}
                  </blockquote>
                )}
                <p>{q.ask}</p>
              </>
            )}
          </div>
        </article>
      ))}
      <Citation
        c={c}
        action="fact"
        label="记录客户事实"
        fields={[
          input(
            "topic",
            "核实维度",
            questions.map((q) => [
              q.topic,
              q.label + (q.fact ? " · 更新" : ""),
            ]),
          ),
        ]}
      />
    </>
  );
}

function Chain(c: Context) {
  const { chain, prior, links } = c.b;
  const roles: Pairs = chain.roles.map((r) => [r.role, r.label]);
  const choices = [...new Set(links.map((r) => r.alias))];
  return (
    <>
      <div className={styles.notice}>
        <strong>{chain.contacts} 个可触达对象</strong>　{chain.next}
      </div>
      <p className={styles.hint}>
        逐一移除单个联系人，检查哪些岗位会失去所有联络路径。同一代称只算一个联系人。
      </p>
      <div className={layout.grid}>
        {chain.roles.map((r) => (
          <div key={r.role} className={layout.box}>
            <strong>{r.label}</strong>
            <p>{r.reached.join("、") || "尚未接触"}</p>
            <p className={r.lost.length ? styles.warning : styles.hint}>
              {r.lost.length
                ? "依赖 " + r.lost.join("、")
                : r.reached.length
                  ? "有替代路径"
                  : "待引荐"}
            </p>
          </div>
        ))}
      </div>
      {prior.length > 0 && (
        <p>
          已有角色登记，仅作线索　
          {prior.map((r) => r.alias + " · " + names(roles, r.role)).join("，")}
        </p>
      )}
      {links.map((r, i) => (
        <details key={i}>
          <summary>
            {r.via || "本团队"} → {r.alias} · {names(roles, r.role)}
          </summary>
          <blockquote className={styles.quote}>{r.quote}</blockquote>
          {(c.project.userId === r.by ||
            c.project.userId === c.project.opportunity.owner_id ||
            c.project.space.role === "owner") && (
            <ProjectForm
              fields={[input("reason", "撤回原因")]}
              submit="撤回这条路径"
              busy={c.busy}
              send={(f) => c.send("unlink", { ...f, link_id: r.link_id })}
            />
          )}
        </details>
      ))}
      <Citation
        c={c}
        action="link"
        label="登记联络路径"
        fields={[
          input("alias", "客户岗位代称", undefined, "使用原句中的岗位代称"),
          input("role", "决策职责", roles),
          {
            ...input("via", "引荐人", [
              ["direct", "团队直接接触"],
              ...choices.map((s): [string, string] => [s, s]),
            ]),
            initial: "direct",
          },
        ]}
      />
    </>
  );
}
function Routes(c: Context) {
  const { route, options, questions } = c.b;
  const bases: Pairs = questions
    .filter((q) => q.fact)
    .map((q) => [q.topic, q.label + " · " + q.fact?.quote]);
  return (
    <>
      {!route && (
        <p className={styles.hint}>
          把客户可能保留的替代方案写成可被事实推翻的判断。比较对象也可以是沿用现状。
        </p>
      )}
      {route && (
        <div className={styles.stack}>
          <h4>
            {names(routes, route.option)} · {route.hypothesis}
          </h4>
          <blockquote className={styles.quote}>
            引用　{route.basis.quote}
          </blockquote>
          <p>推翻条件　{route.counterexample}</p>
          <p className={styles.notice}>{options[route.option]}</p>
          {route.stale ? (
            <p className={styles.warning}>情报或引用已变，请重建判断。</p>
          ) : (
            <>
              {route.finding && (
                <p>
                  <strong>{names(findings, route.finding.outcome)}</strong>　
                  {route.finding.quote}　{route.finding.interpretation}
                </p>
              )}
              <Citation
                c={c}
                action="finding"
                label="记录验证结果"
                fields={[
                  input("outcome", "另一场会谈的验证结果", findings),
                  input("interpretation", "为什么改变或保留判断"),
                ]}
              />
            </>
          )}
        </div>
      )}
      {bases.length ? (
        <ProjectForm
          busy={c.busy}
          fields={[
            input("topic", "判断基于哪条事实", bases),
            input("option", "替代方案", routes),
            input("hypothesis", "本次需要验证的假设"),
            input("counterexample", "看到什么会推翻它"),
          ]}
          submit={route ? "更新竞争路线" : "制定竞争路线"}
          send={(f) => c.send("route", f)}
        />
      ) : (
        <p>请先在「首访核实」引用一条会后事实。</p>
      )}
    </>
  );
}

const changes: Record<string, string> = {
  request: "点名申请",
  offer: "匹配售前",
  dispatch: "升级改派",
  pool: "发布到值班池",
  release: "转到值班池",
  accept: "接单",
  return: "退回",
  withdraw: "撤回",
};
function Resource(c: Context) {
  const { slot, questions, discovery, duty } = c.b;
  const owner = c.project.userId;
  const statuses: Record<string, string> = {
    request: slot?.assignee === null ? "待售前认领" : "待本人接单",
    accept: "已接单",
    return: "已退回",
    withdraw: "已撤回",
    finished: "已复盘",
  };
  const ready =
    questions.some((q) => q.topic === "pain" && q.fact) &&
    questions.some((q) => ["metric", "constraint"].includes(q.topic) && q.fact);
  const current = slot && ["request", "accept"].includes(slot.state);
  const assignees: Pairs = c.project.assignees
    .filter(
      (m) =>
        duty?.available !== false &&
        m.user_id !== owner &&
        (duty?.assignee_ids
          ? duty.assignee_ids.includes(m.user_id)
          : m.persona === "sa"),
    )
    .map((m) => [m.user_id, m.name]);
  if (duty?.available)
    assignees.unshift(["pool", "售前值班池 · 由在岗售前认领"]);
  const reply: Pairs = [];
  if (slot && current) {
    const canAccept = !slot.expired && !slot.stale;
    if (slot.state === "request" && slot.requester !== owner) {
      if (slot.assignee === null && duty?.eligible && canAccept)
        reply.push(["accept", "由我接单"]);
      if (slot.assignee === owner && !duty?.assigned_unavailable) {
        if (canAccept) reply.push(["accept", "接单"]);
        reply.push(["return", "退回补充"]);
      }
    }
    if (
      slot.requester === owner ||
      c.project.space.role === "owner" ||
      slot.assignee === owner
    ) {
      if (
        !c.b.plan?.active &&
        canAccept &&
        duty?.can_release &&
        (slot.state === "request" || slot.assignee === owner)
      )
        reply.push(["release", "转到售前值班池"]);
      reply.push(["withdraw", "撤回安排"]);
    }
  }
  const knownLocal =
    slot &&
    Number.isFinite(Date.parse(slot.start)) &&
    Number.isFinite(Date.parse(slot.end));
  const format = new Intl.DateTimeFormat("zh-CN", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const zone = format.resolvedOptions().timeZone;
  const reuse = slot && slot.state !== "finished" && slot.requester === owner;
  return (
    <>
      {slot && (
        <article className={layout.appointment}>
          <header>
            <strong>
              {who(c, slot.requester)} → {who(c, slot.assignee)}
            </strong>
            <span>{statuses[slot.state]}</span>
          </header>
          <div className={layout.schedule}>
            {knownLocal && (
              <time dateTime={slot.start}>
                {format.formatRange(new Date(slot.start), new Date(slot.end))} ·{" "}
                {zone}
              </time>
            )}
            {knownLocal && zone !== "Asia/Shanghai" && (
              <small>
                {beijing(slot.start)} 至 {beijing(slot.end)}（北京时间）
              </small>
            )}
          </div>
          <p>
            <b>期望交付</b>　{slot.deliverable}
          </p>
          {slot.reason && (
            <p>
              <b>处理意见</b>　{slot.reason}
            </p>
          )}
          {current && duty?.assigned_unavailable && (
            <p className={styles.warning}>
              原协作人已无法接单，请核对售前岗位和项目权限。
            </p>
          )}
          {slot.expired && (
            <p className={styles.warning}>预约时间已过，请重新约定。</p>
          )}
          {slot.stale && (
            <p className={styles.warning}>
              情报或核实条件已更新，或共享权限有变。请撤回并复核。
            </p>
          )}
          {slot.assignee === null &&
            slot.state === "request" &&
            !slot.expired &&
            !slot.stale && (
              <p className={styles.hint}>
                {slot.requester === owner
                  ? "待有本项目权限的售前认领，暂未占用工时。"
                  : duty?.eligible
                    ? "同组售前可认领，先接单者负责。接单时核对本工作区预约冲突。"
                    : "需由有本项目权限的在岗售前认领。"}
              </p>
            )}
          {!!reply.length && (
            <ProjectForm
              busy={c.busy}
              fields={[
                {
                  ...input("reply", "本次处理", reply),
                  initial: reply[0][0] === "accept" ? "accept" : undefined,
                },
                input(
                  "reason",
                  "协作意见",
                  undefined,
                  "说明接手范围、缺少的条件或改派原因",
                ),
              ]}
              submit="确认处理申请"
              send={(f) => c.send(f.reply, { reason: f.reason })}
            />
          )}
        </article>
      )}
      {c.b.plan?.active ? (
        <p className={styles.hint}>
          两项行动已建立。撤回时段不撤销行动，请先复盘，再发起下一轮。
        </p>
      ) : (
        (!current || slot?.expired) && (
          <>
            <p className={styles.notice}>
              <strong>{discovery}</strong>　
              {ready
                ? "选熟悉项目的售前，或交给值班池。时段按 " +
                  zone +
                  " 填写，只查本工作区冲突。"
                : "请先到「首访核实」确认业务影响，再补一项指标或边界。"}
            </p>
            {ready &&
              (assignees.length ? (
                <ProjectForm
                  busy={c.busy}
                  fields={[
                    input("assignee", "售前协作人", assignees),
                    {
                      ...input("start", "期望开始（本地时间）"),
                      kind: "datetime-local",
                    },
                    {
                      ...input("minutes", "占用分钟"),
                      kind: "number",
                      min: 15,
                      max: 240,
                      initial:
                        reuse && knownLocal
                          ? String(
                              (Date.parse(slot.end) - Date.parse(slot.start)) /
                                60000,
                            )
                          : "60",
                    },
                    {
                      ...input(
                        "deliverable",
                        "希望售前交付什么",
                        undefined,
                        "例如同口径复测报告及条件限制",
                      ),
                      initial: reuse ? slot.deliverable : undefined,
                    },
                  ]}
                  submit="发起售前申请"
                  send={(f) =>
                    c.send(f.assignee === "pool" ? "pool" : "request", {
                      ...(f.assignee === "pool"
                        ? {}
                        : { assignee: f.assignee }),
                      deliverable: f.deliverable,
                      minutes: Number(f.minutes),
                      start: new Date(f.start).toISOString(),
                    })
                  }
                />
              ) : (
                <p className={styles.warning}>
                  没有可选的售前。请核对售前岗位和商机、客户来源的共享权限。
                </p>
              ))}
          </>
        )
      )}
      {questions.some((q) => q.fact) && (
        <div className={layout.basis}>
          {questions
            .filter((q) => q.fact)
            .map((q) => (
              <p key={q.topic}>
                <b>{q.label}</b>
                <span>{q.fact?.quote}</span>
              </p>
            ))}
        </div>
      )}
      {!!duty?.recent?.length && (
        <details className={layout.trail}>
          <summary>近期流转 · {duty.recent.length} 条</summary>
          <ol>
            {duty.recent
              .slice()
              .reverse()
              .map((item) => (
                <li key={item.revision}>
                  <time dateTime={item.at}>
                    {format.format(new Date(item.at))}
                  </time>
                  <span>
                    {who(c, item.by)} · {changes[item.action]}
                    {item.action === "request" && item.assignee
                      ? " → " + who(c, item.assignee)
                      : ""}
                    {item.reason ? "　" + item.reason : ""}
                  </span>
                </li>
              ))}
          </ol>
        </details>
      )}
    </>
  );
}
function Feedback(c: Context) {
  const { feedback, objections, feedback_stale } = c.b;
  const [id, choose] = useState(feedback?.objection_id);
  const current = objections.find((o) => o.id === id) ?? objections[0];
  const nav = useWorkspaceNavigation();
  return (
    <>
      {feedback_stale && (
        <p className={styles.warning}>
          原异议或证据已变，旧反馈暂不展示。请重新核对。
        </p>
      )}
      {!current ? (
        <p>
          先在「竞品异议」登记带有已审原文的客户问题。过期与未核实材料不用于复盘。
        </p>
      ) : (
        <>
          <div className={styles.line}>
            {objections.map((o, i) => (
              <button
                key={o.id}
                className={styles.selector}
                type="button"
                aria-pressed={o === current}
                onClick={() => {
                  if (o !== current && nav.canLeave()) choose(o.id);
                }}
              >
                {i + 1} · {o.subject} · {o.question.slice(0, 32)}
              </button>
            ))}
          </div>
          <h4>{current.question}</h4>
          <p>
            {current.subject} · {current.version} · {current.scope}
          </p>
          <blockquote className={styles.quote}>
            原文　{current.source}
          </blockquote>
          <p className={styles.hint}>
            {current.limitations}　有效至 {beijing(current.expires)}（北京时间）
          </p>
          <p>此前待核　{current.open}</p>
          {feedback?.objection_id === current.id && (
            <div className={styles.notice}>
              <strong>{names(reactions, feedback.reaction)}</strong>　
              {feedback.quote}
              <p>下次核查　{feedback.next_check}</p>
            </div>
          )}
          <Citation
            key={current.id}
            c={c}
            action="feedback"
            label="保存会谈反馈"
            fields={[
              input("reaction", "客户如何回应", reactions),
              input("next_check", "下次需要什么反证或样本"),
            ]}
            extra={{
              objection_id: current.id,
              objection_revision: current.revision,
            }}
          />
          <p className={styles.hint}>
            仅记录本次回应，不改变资料原结论。保存后可在「共同下一步」关联本次核查。
          </p>
        </>
      )}
    </>
  );
}
function Plan(c: Context) {
  const { plan, slot, feedback, chain, route } = c.b;
  const state: Record<string, string> = {
    completed: "已完成",
    open: "待完成",
    returned: "已退回",
  };
  const allowed =
    slot?.state === "accept" && slot.requester === c.project.userId;
  const blocked =
    c.b.duty?.assigned_unavailable ||
    slot?.stale ||
    slot?.expired ||
    route?.stale ||
    route?.finding?.outcome === "rejects";
  return (
    <>
      {plan && (
        <>
          <h4>
            {plan.active ? "本轮共同行动" : "已复盘的联访"} ·{" "}
            {plan.actions.filter((a) => a.status === "completed").length} / 2
            完成
          </h4>
          {plan.actions.map((a, i) => (
            <article key={a.id} className={styles.record}>
              <strong>
                {i ? "售前" : "销售"} · {who(c, a.owner_id)}　{state[a.status]}
              </strong>
              <p>{a.title}</p>
              <p className={styles.hint}>
                {a.due_at
                  ? "截至 " + beijing(a.due_at) + "（北京时间）"
                  : "待补期限"}
                　到「六卡与行动」办理，刷新后同步进度。
              </p>
            </article>
          ))}
          {plan.changed && (
            <p className={styles.warning}>
              原判断已改变，请先确认是否调整路线。
            </p>
          )}
          {plan.feedback_stale && (
            <p className={styles.warning}>建单时的反馈已失效，请重新验证。</p>
          )}
          {plan.linked && !plan.feedback_stale && (
            <p>关联核查　{feedback?.next_check}</p>
          )}
          {plan.active ? (
            <Citation
              c={c}
              later
              action="revisit"
              label="保存联访复盘"
              fields={[
                input(
                  "result",
                  "复访决定",
                  results.filter(
                    ([v]) =>
                      v !== "advance" ||
                      (plan.complete && !plan.changed && !plan.feedback_stale),
                  ),
                ),
                input("rationale", "依据和下一步安排"),
              ]}
            />
          ) : (
            plan.revisit && (
              <div className={styles.notice}>
                <strong>{names(results, plan.revisit.result)}</strong>　
                {plan.revisit.quote}
                <p>{plan.revisit.rationale}</p>
              </div>
            )
          )}
        </>
      )}
      {!plan?.active && (
        <>
          <p className={styles.notice}>{chain.next}</p>
          {blocked ? (
            <p className={styles.warning}>先核对售前申请、时段及竞争判断。</p>
          ) : !allowed ? (
            <p>先在「售前协同」完成接单，再由申请人确认两项行动。</p>
          ) : (
            <>
              <p>
                销售 · {who(c, slot.requester)}　售前 · {who(c, slot.assignee)}
                　{slot.deliverable}
              </p>
              {feedback && <p>可关联核查　{feedback.next_check}</p>}
              <p className={styles.hint}>
                行动标题对本商机成员可见。请使用通用任务描述，保留原文在核查页。两项任务均由团队内部执行。
              </p>
              <ProjectForm
                busy={c.busy}
                fields={[
                  input(
                    "sales_action",
                    "销售下一步",
                    undefined,
                    "例如邀请业务负责人参加复测",
                  ),
                  input(
                    "sa_action",
                    "售前下一步",
                    undefined,
                    "例如复核样本口径",
                  ),
                  {
                    ...input("due_at", "共同行动期限（本地时间）"),
                    kind: "datetime-local",
                  },
                  ...(feedback
                    ? [
                        input("link", "是否关联反馈", [
                          ["yes", "关联本次异议反馈"],
                          ["no", "仅按申请分工"],
                        ]),
                      ]
                    : []),
                ]}
                submit="创建两项行动"
                send={({ link, ...f }) =>
                  c.send("launch", {
                    ...f,
                    due_at: new Date(f.due_at).toISOString(),
                    use_feedback: link === "yes",
                  })
                }
              />
            </>
          )}
        </>
      )}
    </>
  );
}
