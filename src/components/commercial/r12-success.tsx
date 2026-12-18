"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { HealthRecovery, RenewalQueue } from "./r17-success";
import { ImpactPanel } from "./r19-impact-panel";
import { SuccessPeriod } from "./success-period";
import { ProjectForm, type ProjectField } from "./project-form";
import { canReview, Field, fieldClass, Notice, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import {
  actionFields,
  bodyFor,
  labels,
  terms,
  type Board,
  type Plan,
} from "./r12-success-fields";

export function R12Success(props: ProjectProps) {
  return (
    <SuccessBoard
      key={JSON.stringify([
        props.token,
        props.space.space_id,
        props.space.role,
        props.userId,
        props.persona,
        props.opportunity.id,
      ])}
      {...props}
    />
  );
}
function SuccessBoard(props: ProjectProps) {
  const { perform, busy, error, message, setMessage } =
      useCommercialAction(props),
    idem = useIdempotency();
  const [board, setBoard] = useState<Board | null>(null),
    [selected, select] = useState(""),
    [checking, setChecking] = useState(true);
  const detailRef = useRef<HTMLDivElement>(null);
  const seq = useRef(0),
    path = projectPath(props.opportunity.id) + "/success-plans",
    token = props.token;
  const load = useCallback(async () => {
    const n = ++seq.current;
    setChecking(true);
    const result = await perform(() => commercialRequest<Board>(path, token));
    if (n === seq.current) {
      setBoard(result?.value ?? null);
      setChecking(false);
    }
  }, [path, token, perform]);
  const invalidate = useCallback(() => {
    seq.current++;
  }, []);
  useEffect(() => {
    let mounted = true;
    const refresh = () => {
      if (mounted && document.visibilityState !== "hidden") void load();
    };
    void Promise.resolve().then(refresh);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      mounted = false;
      invalidate();
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [invalidate, load]);
  async function save(values: Record<string, unknown>, plan?: Plan) {
    const command = { ...values, expected_revision: plan?.revision ?? 0 };
    const key = idem([plan?.id, command]);
    const result = await perform(() =>
      commercialRequest<Plan>(
        path + (plan ? "/" + plan.id : ""),
        token,
        sendJSON({ ...command, idempotency_key: key }),
      ),
    );
    if (!result) return false;
    select(result.value.id);
    await load();
    setMessage("客户成功计划已保存。");
    return true;
  }
  const row = board?.items.find((p) => p.id === selected) ?? board?.items[0];
  const writable = canReview(props.space.role);
  const createFields: ProjectField[] = [
    {
      key: "ticket",
      label: "来源服务工单",
      required: true,
      options: (board?.choices ?? []).map((t) => [
        t.id,
        t.title + " · 第 " + t.revision + " 版",
      ]),
    },
    { key: "title", label: "计划名称", required: true },
    {
      key: "commitments",
      label: "服务承诺（每行一项）",
      kind: "textarea",
      required: true,
    },
  ];
  return (
    <section className="cu-panel space-y-4 p-4">
      <header className="flex items-center justify-between gap-3">
        <h3 className="font-semibold">客户成功计划</h3>
        <button
          className={secondaryClass}
          disabled={busy}
          onClick={() => void load()}
        >
          刷新计划
        </button>
      </header>
      <Notice error={error} message={message} />
      {checking && <p role="status">正在核对商机与工单权限…</p>}
      {board && (
        <div hidden={checking} className="space-y-4">
          {writable &&
            ["service", "delivery"].includes(props.persona ?? "") &&
            !!board.choices.length && (
              <ProjectForm
                fields={createFields}
                busy={busy}
                submit={labels.create}
                disclosure={board.items.length ? "新建计划" : undefined}
                send={async (v) => {
                  const source = board.choices.find((t) => t.id === v.ticket);
                  return (
                    !!source &&
                    save({
                      ...bodyFor(createFields, v),
                      ticket: { id: source.id, revision: source.revision },
                    })
                  );
                }}
              />
            )}
          {!board.items.length && (
            <p>
              {board.choices.length
                ? "当前商机还没有客户成功计划。"
                : "先在本商机登记关联冻结交付范围的服务工单。"}
            </p>
          )}
          <RenewalQueue
            items={board.items}
            busy={busy}
            member={(id) => props.assignees.find((m) => m.user_id === id)?.name ?? "待核实成员"}
            open={(id) => {
              select(id);
              requestAnimationFrame(() => detailRef.current?.focus());
            }}
          />
          {board.items.length > 1 && (
            <Field label="选择计划">
              <select
                className={fieldClass}
                value={row?.id}
                onChange={(e) => select(e.target.value)}
              >
                {board.items.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.data.title}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {row && (
            <div ref={detailRef} tabIndex={-1}>
              <PlanView
                key={row.id + "/" + row.revision}
                row={row}
                props={props}
                busy={busy}
                save={(v) => save(v, row)}
              />
            </div>
          )}
        </div>
      )}
    </section>
  );
}
function PlanView({
  row,
  props,
  busy,
  save,
}: {
  row: Plan;
  props: ProjectProps;
  busy: boolean;
  save: (v: Record<string, unknown>) => Promise<boolean>;
}) {
  const [chosen, setChosen] = useState("");
  const d = row.data,
    health = d.observations.at(-1),
    win = row.window;
  const actions = canReview(props.space.role)
    ? row.actions
        .map((key) => ({ key, fields: actionFields(key, row, props) }))
        .filter((a) => !a.fields.some((f) => f.options?.length === 0))
    : [];
  const action = actions.find((a) => a.key === chosen) ?? actions[0];
  const name = (id: string) =>
    props.assignees.find((m) => m.user_id === id)?.name ??
    "成员 " + id.slice(0, 8);
  return (
    <article className="space-y-4 border-t pt-4">
      <header>
        <h4 className="font-semibold">
          {d.title} · {terms[d.stage]}
        </h4>
        <p>
          来源工单 · {row.source.title} · 锁定第 {d.ticket.revision} 版，当前第{" "}
          {row.source.current_revision} 版
        </p>
      </header>
      <SuccessPeriod props={props} planId={row.id} today={row.today} />
      <dl className="grid gap-3 sm:grid-cols-3">
        <div>
          <dt>服务承诺</dt>
          <dd>
            {d.commitments.filter((c) => c.finding === "met").length} /{" "}
            {d.commitments.length} 已履行
          </dd>
        </div>
        <div>
          <dt>最近健康诊断</dt>
          <dd>{health ? terms[health.health] : "待观察"}</dd>
        </div>
        <div>
          <dt>合同通知窗口</dt>
          <dd>
            {win
              ? win.status === "open"
                ? "通知期内"
                : terms[win.status]
              : "待登记"}
          </dd>
        </div>
      </dl>
      <ul className="space-y-1">
        {d.commitments.map((c) => (
          <li key={c.id}>
            {c.title} · {c.finding ? terms[c.finding] : "待核对"}
            {c.evidence && " · " + c.evidence}
          </li>
        ))}
      </ul>
      <details>
        <summary>工单上的续约准备依据</summary>
        {row.renewal_checklist.map((c) => (
          <p key={c.item}>
            {c.item} · {c.ready ? "已登记" : "待补"} · {c.basis}
          </p>
        ))}
      </details>
      {!!row.delivery_outcomes.length && (
        <details>
          <summary>同一交付范围的已复核效果</summary>
          {row.delivery_outcomes.map((o, i) => (
            <p key={i}>
              {o.title} · 第 {o.revision} 版 · {o.metric}从 {o.before} 到{" "}
              {o.after} {o.unit}
            </p>
          ))}
        </details>
      )}
      {d.targets && (
        <div>
          <h5 className="font-medium">采用率与请求成功率</h5>
          <p>
            目标分别为 {d.targets.adoption}% 和 {d.targets.reliability}%
          </p>
          {d.observations.map((o) => (
            <p key={o.observed_on}>
              {o.observed_on} · {terms[o.health]} · 活跃 {o.active}/{o.eligible}
              （{o.adoption}%）· 成功 {o.successful}/{o.requests}（
              {o.reliability}%）· {o.evidence}
            </p>
          ))}
        </div>
      )}
      <HealthRecovery data={d} />
      {canReview(props.space.role) && (d.observations.length>=2 || row.impact) && (
        <ImpactPanel key={row.source.current_revision} plan={row} project={props} save={save} busy={busy} />
      )}
      {win && d.calendar && (
        <div>
          <h5 className="font-medium">合同与内部通知</h5>
          <p>
            合同到期 {d.calendar.expires_on} · {d.calendar.reference}
          </p>
          <p>
            准备期 {win.opens_on} 至 {win.deadline} ·{" "}
            {win.days_left >= 0
              ? "距最晚通知日 " + win.days_left + " 天"
              : "超过最晚通知日 " + Math.abs(win.days_left) + " 天"}
          </p>
          {d.notice && (
            <p>
              内部提醒 · {d.notice.evidence} ·{" "}
              {d.notice.acknowledged?.evidence ?? "待销售确认"}
            </p>
          )}
        </div>
      )}
      {!!d.interventions.length && (
        <div>
          <h5 className="font-medium">干预措施</h5>
          {d.interventions.map((i) => (
            <div className="py-1" key={i.id}>
              <p>
                {i.issue} · {terms[i.status]} · {name(i.owner_id)} · {i.due_on}
                {i.due_on < row.today && i.status !== "confirmed"
                  ? "（逾期）"
                  : ""}
              </p>
              <p>{i.measure}</p>
              {i.attempts.map((a, n) => (
                <p key={n}>
                  第 {n + 1} 次 · {a.result} · {a.evidence}
                  {a.review && " · " + a.review.reason}
                </p>
              ))}
            </div>
          ))}
        </div>
      )}
      {d.value && (
        <div>
          <h5 className="font-medium">价值复盘 · {terms[d.value.status]}</h5>
          <p>
            {d.value.from} 至 {d.value.to} · 采用率变化{" "}
            {d.value.adoption_change} 个百分点，成功率变化{" "}
            {d.value.reliability_change} 个百分点。
          </p>
          <p>
            {d.value.conclusion}
            {d.value.review && " · " + d.value.review}
          </p>
        </div>
      )}
      {d.decision && (
        <div>
          <h5 className="font-medium">
            内部续约意见 · {terms[d.decision.choice]}
          </h5>
          <p>
            {d.decision.reason} ·{" "}
            {d.decision.verdict ? terms[d.decision.verdict] : "待审核"}
            {d.decision.review && " · " + d.decision.review}
          </p>
        </div>
      )}
      {d.handoff && (
        <div>
          <h5 className="font-medium">交接给 {name(d.handoff.owner_id)}</h5>
          {d.handoff.checklist.map((i) => (
            <p key={i.id}>
              {i.title} · {i.evidence ?? "待接收"}
            </p>
          ))}
          <p>接班演练 · {d.handoff.scenario}</p>
          <p>评阅导师 · {name(d.handoff.coach_id ?? d.handoff.by)}</p>
          {d.handoff.coach_changes?.map((c) => (
            <p key={c.revision}>
              第 {c.revision} 版 · {name(c.by)} 将导师从 {name(c.from)} 改为{" "}
              {name(c.to)} · {c.reason}
            </p>
          ))}
          {d.handoff.exercise && (
            <p>
              {d.handoff.exercise.response} · {terms[d.handoff.exercise.status]}{" "}
              · {d.handoff.exercise.reason}
            </p>
          )}
        </div>
      )}
      {row.blocking.length > 0 && (
        <details>
          <summary>续约决策还缺 {row.blocking.length} 项</summary>
          <ul>
            {row.blocking.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </details>
      )}
      {action && (
        <>
          <Field label="办理事项">
            <select
              className={fieldClass}
              value={action.key}
              onChange={(e) => setChosen(e.target.value)}
            >
              {actions.map((a) => (
                <option key={a.key} value={a.key}>
                  {labels[a.key]}
                </option>
              ))}
            </select>
          </Field>
          <ProjectForm
            key={action.key}
            fields={action.fields}
            busy={busy}
            submit={labels[action.key]}
            send={(v) =>
              save({ action: action.key, ...bodyFor(action.fields, v) })
            }
          />
        </>
      )}
      <details>
        <summary>办理记录（{d.history.length}）</summary>
        <ol>
          {[...d.history].reverse().map((e) => (
            <li key={e.revision}>
              第 {e.revision} 版 · {labels[e.action]} · {name(e.by)} ·{" "}
              {new Date(e.at).toLocaleString("zh-CN")} · {e.note}
            </li>
          ))}
        </ol>
      </details>
    </article>
  );
}
