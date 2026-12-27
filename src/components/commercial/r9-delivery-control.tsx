"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { ProjectForm, type ProjectField } from "./project-form";
import type { ProjectProps } from "./project-tools";
import { canReview, fieldClass, Notice, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { useWorkspaceUnsaved } from "./workspace-navigation";

type Domain = "scope-change" | "risk" | "recurrence";
type Props = ProjectProps & { domain: Domain; openCase?: (id: string) => void };
const headings = {
  "scope-change": "冻结范围变更单",
  risk: "交付风险登记与销项",
  recurrence: "服务复发问题复盘",
};
const roles: Record<string, string> = {
  delivery: "交付",
  sa: "售前",
  service: "服务",
};
const labels: Record<string, string> = {
  register: "登记",
  pending: "待审议",
  resubmit: "补正",
  approved: "已批准",
  approve: "批准",
  return: "退回",
  returned: "待补正",
  open: "待办理",
  review: "待复验",
  submit: "提交处置证据",
  close: "复验销项",
  closed: "已销项",
  observe: "安排观察",
  observing: "观察中",
  verified: "观察通过",
  recurred: "再次复发",
  high: "高",
  medium: "中",
  low: "低",
};
const scopeFields = [
  ["deliverable", "交付物"],
  ["prerequisites", "前置条件"],
  ["exclusions", "排除范围"],
  ["acceptance_criteria", "验收标准"],
] as const;
type Choice = {
  id?: string;
  revision: number;
  title: string;
  delivery_id?: string;
  purpose?: string;
  item_id?: string;
} & Partial<Record<(typeof scopeFields)[number][0], string>>;
type History = {
  action: string;
  at: string;
  actor_id: string;
  proposed?: string;
  impact?: string;
  boundary?: string;
  result?: string;
  finding?: string;
  criterion?: string;
  start_on?: string;
  end_on?: string;
  observed_on?: string;
};
type Row = {
  id: string;
  revision: number;
  data: {
    state: string;
    title?: string;
    author: string;
    field?: string;
    before?: string;
    proposed?: string;
    impact?: string | number;
    boundary?: string;
    mitigation?: string;
    owner_id?: string;
    owner_role?: string;
    priority?: string;
    probability?: number;
    score?: number;
    due_on?: string;
    corrective_action?: string;
    cause?: string;
    unknowns?: string;
    window?: { start_on: string; end_on: string; criterion: string };
    history: History[];
  };
  basis: {
    title?: string;
    cases?: Choice[];
    evidence?: (Choice & { result: string; at: string })[];
  };
};
type Board = {
  items: Row[];
  choices: Choice[];
  has_more: boolean;
  more_choices: boolean;
};
const text = (key: string, label: string, initial = ""): ProjectField => ({
  key,
  label,
  initial,
  kind: "textarea",
  required: true,
});
const select = (
  key: string,
  label: string,
  options: readonly (readonly [string, string])[],
  initial = "",
): ProjectField => ({ key, label, options, initial, required: true });
const day = (key: string, label: string): ProjectField => ({
  key,
  label,
  kind: "date",
  required: true,
});
const levels = [
  ["1", "1 · 很低"],
  ["2", "2 · 较低"],
  ["3", "3 · 中等"],
  ["4", "4 · 较高"],
  ["5", "5 · 很高"],
] as const;
const scopePin = (c: Choice) => ({
  delivery_id: c.delivery_id,
  item_id: c.item_id,
  revision: c.revision,
  purpose: c.purpose,
});
const casePin = (c: Choice) => ({ id: c.id, revision: c.revision });
const choiceId = (c: Choice) => JSON.stringify(c.id ? casePin(c) : scopePin(c));
const choiceLabel = (c: Choice) =>
  c.title +
  " · 第 " +
  c.revision +
  " 版" +
  (c.purpose ? (c.purpose === "internal" ? " · 内部" : " · 服务") : "");

export function DeliveryControl(props: Props) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="rounded-lg border border-slate-200 p-3"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary className="cursor-pointer font-semibold">
        {headings[props.domain]}
      </summary>
      {open && (
        <Worksheet
          key={JSON.stringify([
            props.token,
            props.space.space_id,
            props.space.role,
            props.opportunity.id,
            props.userId,
            props.persona,
            props.domain,
          ])}
          {...props}
        />
      )}
    </details>
  );
}

function Worksheet(props: Props) {
  const { domain, persona = "", token, userId, openCase } = props;
  const { perform, busy, error, message, setMessage } =
    useCommercialAction(props);
  const [board, setBoard] = useState<Board | null>(null),
    [offset, setOffset] = useState(0);
  const [choiceLimit, setChoiceLimit] = useState(25);
  const [checking, setChecking] = useState(true);
  const [picked, setPicked] = useState<string[]>([]);
  const [selectedScope, setSelectedScope] = useState("");
  const seq = useRef(0);
  const idem = useIdempotency();
  const path =
    projectPath(props.opportunity.id) + "/delivery-control/" + domain;
  const load = useCallback(async () => {
    const turn = ++seq.current;
    setChecking(true);
    const res = await perform(async () => {
      const first = await commercialRequest<Board>(
        path + "?offset=" + offset,
        token,
      );
      for (let at = 25; at < choiceLimit && first.more_choices; at += 25) {
        const page = await commercialRequest<Board>(
          path + "?offset=" + offset + "&choice_offset=" + at,
          token,
        );
        first.choices.push(...page.choices);
        first.more_choices = page.more_choices;
      }
      return first;
    });
    if (turn !== seq.current) return;
    setBoard(res?.value ?? null);
    setChecking(false);
    const available = new Set((res?.value.choices ?? []).map(choiceId));
    setPicked((old) => old.filter((id) => available.has(id)));
    setSelectedScope((old) => (available.has(old) ? old : ""));
  }, [path, token, offset, choiceLimit, perform]);
  const invalidate = useCallback(() => {
    seq.current++;
  }, []);
  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (active) return load();
    });
    window.addEventListener("focus", load);
    return () => {
      active = false;
      invalidate();
      window.removeEventListener("focus", load);
    };
  }, [load, invalidate]);
  useWorkspaceUnsaved(!!picked.length || !!selectedScope);
  const editable = canReview(props.space.role);
  const operator = editable && persona in roles;
  const editScope = operator && persona !== "service",
    editCases = operator && persona === "service";
  const member = (id?: string) =>
    props.assignees.find((a) => a.user_id === id)?.name || "项目成员";
  const choices = board?.choices ?? [];
  const scope = choices.find((c) => choiceId(c) === selectedScope);
  const choiceOptions = choices.map(
    (c) => [choiceId(c), choiceLabel(c)] as const,
  );
  async function write(body: Record<string, unknown>, row?: Row) {
    const target = path + (row ? "/" + row.id : "");
    const input = { ...body, expected_revision: row?.revision ?? 0 };
    const res = await perform(() =>
      commercialRequest<Row>(
        target,
        token,
        sendJSON({ ...input, idempotency_key: idem([target, input]) }),
      ),
    );
    if (!res) return false;
    if (!row) {
      setPicked([]);
      setSelectedScope("");
    }
    await load();
    setMessage("已保存至项目办理记录。");
    return true;
  }
  return (
    <section aria-label={headings[domain]} className="mt-3 space-y-4">
      <Notice error={error} message={message} />
      {checking && <p role="status">正在核对项目记录与来源权限…</p>}
      {board && (
        <div hidden={checking} className="space-y-4">
          {domain === "scope-change" && editScope && (
            <>
              <label>
                冻结范围条目
                <select
                  aria-label="冻结范围条目"
                  className={fieldClass}
                  value={selectedScope}
                  onChange={(e) => setSelectedScope(e.target.value)}
                >
                  <option value="">选择交付范围</option>
                  {choiceOptions.map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              {!choices.length && <p>先在交付项目中冻结内部或服务范围。</p>}
              {scope && (
                <div key={selectedScope}>
                  <dl>
                    {scopeFields.map(([key, name]) => (
                      <div key={key}>
                        <dt>{name}</dt>
                        <dd>{scope[key] || "未约定"}</dd>
                      </div>
                    ))}
                  </dl>
                  <ProjectForm
                    busy={busy}
                    fields={[
                      select("field", "拟调整字段", scopeFields),
                      text("proposed", "变更后约定"),
                      text("impact", "对工期、成本或验收的影响"),
                    ]}
                    submit="提交冻结范围变更单"
                    send={(f) => write({ ...f, scope: scopePin(scope) })}
                  />
                </div>
              )}
            </>
          )}
          {domain === "risk" && operator && (
            <ProjectForm
              busy={busy}
              fields={[
                text("title", "风险事项"),
                select(
                  "owner_id",
                  "处置责任人",
                  props.assignees
                    .filter(
                      (a) =>
                        a.persona &&
                        a.persona in roles &&
                        canReview(a.role as Props["space"]["role"]),
                    )
                    .map((a) => [
                      a.user_id,
                      a.name + " · " + roles[a.persona!],
                    ]),
                ),
                select("probability", "发生概率", levels),
                select("impact", "影响程度", levels),
                text("mitigation", "处置措施"),
                day("due_on", "处置期限"),
              ]}
              submit="登记交付风险"
              send={(f) =>
                write({
                  ...f,
                  probability: Number(f.probability),
                  impact: Number(f.impact),
                })
              }
            />
          )}
          {domain === "recurrence" && editCases && (
            <>
              <fieldset>
                <legend>同类工单（选择 2 至 12 张）</legend>
                {choices.map((c) => {
                  const key = choiceId(c);
                  return (
                    <label key={key} className="block">
                      <input
                        type="checkbox"
                        checked={picked.includes(key)}
                        disabled={!picked.includes(key) && picked.length >= 12}
                        onChange={(e) =>
                          setPicked(
                            e.target.checked
                              ? [...picked, key]
                              : picked.filter((i) => i !== key),
                          )
                        }
                      />{" "}
                      {choiceLabel(c)}
                    </label>
                  );
                })}
              </fieldset>
              {choices.length < 2 && (
                <p>本商机至少需要两张可读工单才能发起复盘。</p>
              )}
              {picked.length >= 2 && (
                <ProjectForm
                  key={JSON.stringify([...picked].sort())}
                  busy={busy}
                  fields={[
                    text("title", "共同问题"),
                    text("cause", "已知根因及依据"),
                    text("corrective_action", "纠正措施"),
                    text("unknowns", "尚待验证的问题"),
                  ]}
                  submit="建立复发问题复盘"
                  send={(f) =>
                    write({
                      ...f,
                      cases: choices
                        .filter((c) => picked.includes(choiceId(c)))
                        .map(casePin),
                    })
                  }
                />
              )}
            </>
          )}
          {board.more_choices && (
            <button
              className={secondaryClass}
              onClick={() => setChoiceLimit((v) => v + 25)}
            >
              载入更多依据
            </button>
          )}
          {!board.items.length && <p>本页暂无办理记录。</p>}
          {board.items.map((row) => {
            const d = row.data;
            const base = row.basis;
            const sources = base.cases ?? [];
            const freshCases = choices.filter(
              (c) => !sources.some((s) => s.id === c.id),
            );
            return (
              <article
                key={row.id + "-" + row.revision}
                className="space-y-2 rounded-md border p-3"
              >
                <h4 className="font-semibold">
                  {d.title || base.title} · {labels[d.state]} · 第{" "}
                  {row.revision} 版
                </h4>
                {domain === "scope-change" && (
                  <>
                    <p>
                      {scopeFields.find(([key]) => key === d.field)?.[1]} ·
                      申请人 {member(d.author)}
                    </p>
                    <dl>
                      {d.state === "approved" && (
                        <>
                          <dt>内部批准单号</dt>
                          <dd>{row.id} · 请在原交接项关联本单，登记客户确认后生效。</dd>
                        </>
                      )}
                      <dt>冻结约定</dt>
                      <dd>{d.before || "未约定"}</dd>
                      <dt>变更后约定</dt>
                      <dd>{d.proposed}</dd>
                      <dt>影响</dt>
                      <dd>{d.impact}</dd>
                      {d.boundary && (
                        <>
                          <dt>最近审议意见与边界</dt>
                          <dd>{d.boundary}</dd>
                        </>
                      )}
                    </dl>
                    {editScope &&
                      d.state === "pending" &&
                      d.author !== userId && (
                        <ProjectForm
                          key={row.revision}
                          busy={busy}
                          fields={[
                            select("action", "审议决定", [
                              ["approve", "批准"],
                              ["return", "退回"],
                            ]),
                            text("boundary", "适用边界或补正要求"),
                          ]}
                          submit="记录范围审议"
                          send={(f) => write(f, row)}
                        />
                      )}
                    {editScope &&
                      d.state === "returned" &&
                      d.author === userId && (
                        <ProjectForm
                          key={row.revision}
                          busy={busy}
                          fields={[
                            text("proposed", "修订后约定", d.proposed),
                            text("impact", "修订影响", String(d.impact)),
                          ]}
                          submit="补正范围变更单"
                          send={(f) => write({ ...f, action: "resubmit" }, row)}
                        />
                      )}
                  </>
                )}
                {domain === "risk" && (
                  <>
                    <p>
                      优先级 {labels[d.priority!]} · 概率 {d.probability} × 影响{" "}
                      {d.impact} = {d.score}
                    </p>
                    <p>
                      {member(d.owner_id)} · {roles[d.owner_role!]} · 截止{" "}
                      {d.due_on}
                    </p>
                    <p>处置措施 · {d.mitigation}</p>
                    {!!base.evidence?.length && (
                      <div>
                        {base.evidence.map((e, i) => (
                          <details key={e.at + "-" + i}>
                            <summary>
                              处置依据 {i + 1} · {choiceLabel(e)}
                            </summary>
                            <p>证据位置与结果 · {e.result}</p>
                            <p>冻结交付物 · {e.deliverable}</p>
                            <p>约定验收标准 · {e.acceptance_criteria}</p>
                          </details>
                        ))}
                      </div>
                    )}
                    {operator &&
                      d.owner_id === userId &&
                      ["open", "returned"].includes(d.state) &&
                      (choices.length ? (
                        <ProjectForm
                          key={row.revision}
                          busy={busy}
                          fields={[
                            select(
                              "scope",
                              "处置依据（冻结条目）",
                              choiceOptions,
                            ),
                            text("result", "证据位置与处置结果"),
                          ]}
                          submit="提交风险处置证据"
                          send={(f) => {
                            const c = choices.find(
                              (x) => choiceId(x) === f.scope,
                            );
                            return c
                              ? write(
                                  {
                                    scope: scopePin(c),
                                    result: f.result,
                                    action: "submit",
                                  },
                                  row,
                                )
                              : Promise.resolve(false);
                          }}
                        />
                      ) : (
                        <p>选定冻结范围后可提交处置证据。</p>
                      ))}
                    {operator &&
                      d.owner_id !== userId &&
                      d.state === "review" && (
                        <ProjectForm
                          key={row.revision}
                          busy={busy}
                          fields={[
                            select("action", "复验决定", [
                              ["close", "通过并销项"],
                              ["return", "退回处置"],
                            ]),
                            text("finding", "复验依据和结论"),
                          ]}
                          submit="记录风险复验"
                          send={(f) => write(f, row)}
                        />
                      )}
                  </>
                )}
                {domain === "recurrence" && (
                  <>
                    <dl>
                      <dt>已知根因</dt>
                      <dd>{d.cause}</dd>
                      <dt>纠正措施</dt>
                      <dd>{d.corrective_action}</dd>
                      <dt>待验证</dt>
                      <dd>{d.unknowns}</dd>
                    </dl>
                    {sources.map((c) => (
                      <button
                        key={choiceId(c)}
                        className={secondaryClass}
                        onClick={() => openCase?.(c.id!)}
                      >
                        查看工单 · {choiceLabel(c)}
                      </button>
                    ))}
                    {d.window && (
                      <p>
                        观察期 {d.window.start_on} 至 {d.window.end_on} ·{" "}
                        {d.window.criterion}
                      </p>
                    )}
                    {editCases && ["open", "recurred"].includes(d.state) && (
                      <ProjectForm
                        key={row.revision}
                        busy={busy}
                        fields={[
                          day("start_on", "观察开始"),
                          day("end_on", "观察结束"),
                          text("criterion", "验证标准"),
                        ]}
                        submit="安排复发观察期"
                        send={(f) => write({ ...f, action: "observe" }, row)}
                      />
                    )}
                    {editCases && d.state === "observing" && (
                      <>
                        <ProjectForm
                          busy={busy}
                          fields={[
                            day("observed_on", "验证日期"),
                            text("finding", "观察结果与依据"),
                          ]}
                          submit="记录验证通过"
                          send={(f) => write({ ...f, action: "verified" }, row)}
                        />
                        {freshCases.length > 0 && (
                          <ProjectForm
                            busy={busy}
                            fields={[
                              day("observed_on", "复发日期"),
                              select(
                                "case",
                                "新发工单",
                                freshCases.map((c) => [
                                  choiceId(c),
                                  choiceLabel(c),
                                ]),
                              ),
                              text("finding", "复发经过"),
                            ]}
                            submit="记录再次复发"
                            send={(f) => {
                              const c = freshCases.find(
                                (x) => choiceId(x) === f.case,
                              );
                              return c
                                ? write(
                                    {
                                      ...f,
                                      case: casePin(c),
                                      action: "recurred",
                                    },
                                    row,
                                  )
                                : Promise.resolve(false);
                            }}
                          />
                        )}
                      </>
                    )}
                  </>
                )}
                <details>
                  <summary>办理历史 · {d.history.length}</summary>
                  <ol>
                    {d.history.map((e, i) => (
                      <li key={i}>
                        {e.at.slice(0, 10)} · {member(e.actor_id)} ·{" "}
                        {labels[e.action]}{" "}
                        {[
                          e.proposed,
                          e.impact,
                          e.boundary,
                          e.result,
                          e.finding,
                          e.start_on,
                          e.end_on,
                          e.criterion,
                          e.observed_on,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </li>
                    ))}
                  </ol>
                </details>
              </article>
            );
          })}
          {(offset > 0 || board.has_more) && (
            <nav aria-label="交付记录分页">
              <button
                disabled={!offset || busy}
                onClick={() => setOffset((v) => Math.max(0, v - 25))}
              >
                上一页
              </button>
              <button
                disabled={!board.has_more || busy}
                onClick={() => setOffset((v) => v + 25)}
              >
                下一页
              </button>
            </nav>
          )}
        </div>
      )}
    </section>
  );
}
