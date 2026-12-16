"use client";
import { ReturnVisit, type Callback } from "./demand-feedback";
import { useState } from "react";
import { projectPath } from "@/lib/api/commercial-project";
import { Disclosure, post, useAuthorizedRead } from "./r8-radar-ui";
import { ProjectForm, type ProjectField } from "./project-form";
import { canReview, Notice, secondaryClass } from "./ui";
import {
  useCommercialAction,
  useIdempotency,
  type AuthBoundary,
} from "./use-commercial-action";
import type { ProjectProps } from "./project-tools";
const kinds = {
  competitor_objection: "竞品异议",
  r12_bid_book: "标包响应",
  r11_acceptance_lot: "验收返工",
  service_case: "服务工单",
};
export const causes = {
  process: "流程优化",
  data: "数据核查",
  config: "配置与实施核查",
  training: "培训支持",
  product: "共性产品验证",
  custom: "单项目定制",
};
export type DemandEvent = {
  source_kind: keyof typeof kinds;
  event_id: string;
  event_rev: number;
  issue_key: string;
  owner_id: string;
  owner_name: string;
  reporter_id: string;
  cause: keyof typeof causes;
  reason: string;
  blocked_at: string;
  conditions: string;
  input: string;
  expected: string;
  actual: string;
  workaround: string;
  cost_minutes: number | null;
  counterexample: string;
  hypothesis: string;
  due_on: string;
  excerpt: string;
  follow_up?: string;
  separate_id?: string;
};
type Origin = {
  props: ProjectProps;
  kind: keyof typeof kinds;
  id: string;
  revision: number;
};
type Saved = {
  id: string;
  revision: number;
  data: DemandEvent;
  callback?: Callback;
};
function Form({
  props,
  kind,
  id,
  revision,
  url,
  items,
  reload,
}: Origin & { url: string; items: Saved[]; reload: () => Promise<void> }) {
  const command = useCommercialAction(props),
    key = useIdempotency(),
    [draft, edit] = useState<Record<string, string>>({});
  const list = items.filter(
    (i) => i.data.source_kind === kind && i.data.event_id === id,
  );
  const current = list.find((i) => i.data.issue_key === draft.issue_key);
  const manual = (key: string, label: string): ProjectField => ({
    key,
    label,
    required: true,
  });
  const fields: ProjectField[] = [
    manual("issue_key", "问题简称"),
    manual("reason", "客户问题（脱敏）"),
    {
      key: "cause",
      label: "原因与分流",
      options: Object.entries(causes),
      required: true,
    },
    manual("blocked_at", "受阻环节"),
    manual("conditions", "复现条件"),
    manual("input", "输入"),
    manual("expected", "期望输出"),
    manual("actual", "实际结果及影响"),
    manual("workaround", "当前绕行办法"),
    {
      key: "cost_minutes",
      label: "每次绕行人分钟（未知留空）",
      kind: "number",
      min: 0,
      max: 100000,
    },
    manual("counterexample", "不适用反例"),
    manual("hypothesis", "待验证假设"),
    {
      key: "owner_id",
      label: "回访人",
      required: true,
      options: props.assignees.map((p) => [p.user_id, p.name]),
    },
    { key: "due_on", label: "回访日期", kind: "date", required: true },
  ];
  return (
    <>
      <p>
        仅向有权查看当前项目及原事件的成员分享。填脱敏信息，不粘贴个人笔记、敏感材料或推测损失。
      </p>
      {list.map((i) => (
        <p key={i.id}>
          {i.data.issue_key} · 缺口第 {i.revision} 版{" "}
          {i.data.follow_up && " · 补证要求 " + i.data.follow_up}{" "}
          {i.data.reporter_id === props.userId && (
            <button
              className={secondaryClass}
              type="button"
              onClick={() =>
                edit(
                  Object.fromEntries(
                    fields.map((f) => [
                      f.key,
                      String(i.data[f.key as keyof DemandEvent] ?? ""),
                    ]),
                  ),
                )
              }
            >
              补充本项
            </button>
          )}
        </p>
      ))}
      {list.map(
        (i) =>
          i.callback && (
            <ReturnVisit
              key={i.id}
              data={i.callback}
              props={props}
              path={url + "/" + i.id + "/verification"}
              reload={reload}
            />
          ),
      )}
      <ProjectForm
        draft={{ values: draft, change: edit }}
        fields={fields}
        busy={command.busy}
        submit={current ? "保存缺口新修订" : "确认提交缺口"}
        beforeFields={
          <details open>
            <summary>
              分享预览 · {kinds[kind]}第 {revision} 版
            </summary>
            <p>含本项目关联、本次表单和原事件定位，不自动复制附件和笔记。</p>
            {fields
              .filter((f) => draft[f.key])
              .map((f) => (
                <p key={f.key}>
                  {f.label} ·{" "}
                  {f.options?.find(([k]) => k === draft[f.key])?.[1] ??
                    draft[f.key]}
                </p>
              ))}
          </details>
        }
        send={async (values) => {
          const body = {
            ...values,
            cost_minutes:
              values.cost_minutes === "" ? null : Number(values.cost_minutes),
            source_kind: kind,
            event_id: id,
            event_rev: revision,
            expected_revision: current?.revision ?? 0,
          };
          const done = await command.perform(() =>
            post<Saved>(url, props.token, {
              ...body,
              idempotency_key: key([url, body]),
            }),
          );
          if (done) await reload();
          return !!done;
        }}
      />
      <Notice error={command.error} />
    </>
  );
}
function Load(data: Origin) {
  const { props } = data,
    url = projectPath(props.opportunity.id) + "/citations";
  const read = useAuthorizedRead<{ items: Saved[] }>(
    url + "?updates=true",
    props.token,
    props,
  );
  return read.data ? (
    <Form {...data} url={url} items={read.data.items} reload={read.reload} />
  ) : (
    <Notice
      error={read.error}
      message={read.busy ? "核实分享范围…" : undefined}
    />
  );
}
export function DemandSubmission(origin: Origin) {
  if (!canReview(origin.props.space.role)) return null;
  return (
    <Disclosure title="提交产品缺口">
      <Load
        key={[origin.id, origin.revision, origin.props.userId].join("/")}
        {...origin}
      />
    </Disclosure>
  );
}
export function DemandSource({
  source,
  token,
  auth,
  refresh,
}: {
  source: {
    opportunity_id: string;
    citation_id: string;
    citation_revision: number;
    event?: DemandEvent;
  };
  token: string;
  auth: AuthBoundary;
  refresh: () => void;
}) {
  const command = useCommercialAction(auth),
    key = useIdempotency(),
    d = source.event;
  if (!d) return null;
  const url =
    projectPath(source.opportunity_id) +
    "/citations/" +
    source.citation_id +
    "/review";
  return (
    <details>
      <summary>
        {kinds[d.source_kind]}第 {d.event_rev} 版 · {causes[d.cause]} ·{" "}
        {d.issue_key}
      </summary>
      <p>授权原段 · {d.excerpt}</p>
      <p>
        {d.blocked_at} · {d.conditions} · 输入 {d.input} · 期望 {d.expected} ·
        实际 {d.actual}
      </p>
      <p>
        绕行 · {d.workaround} ·{" "}
        {d.cost_minutes === null ? "成本未知" : d.cost_minutes + " 人分钟"}
      </p>
      <p>
        反例 · {d.counterexample} · 假设 {d.hypothesis}
      </p>
      <p>
        回访人 · {d.owner_name} · {d.due_on}
      </p>
      <details>
        <summary>{d.separate_id ? "恢复按条件归组" : "拆出误并成员"}</summary>
        <p>变更后须按最新清单重新评审，已派待办停止使用。</p>
        <ProjectForm
          fields={[{ key: "follow_up", label: "分组变更原因", required: true }]}
          busy={command.busy}
          submit={d.separate_id ? "确认恢复归组" : "单独审议本项"}
          send={async (values) => {
            const body = {
              ...values,
              separate: !d.separate_id,
              expected_revision: source.citation_revision,
              group: d.reason,
              owner_id: d.owner_id,
            };
            const done = await command.perform(() =>
              post(url, token, { ...body, idempotency_key: key([url, body]) }),
            );
            if (done) refresh();
            return !!done;
          }}
        />
      </details>
      <ProjectForm
        disclosure="退回补证"
        fields={[{ key: "follow_up", label: "缺件及复验要求", required: true }]}
        busy={command.busy}
        submit="退回原提报人"
        send={async (values) => {
          const body = {
            ...values,
            expected_revision: source.citation_revision,
            group: d.reason,
            owner_id: d.owner_id,
          };
          const done = await command.perform(() =>
            post(url, token, { ...body, idempotency_key: key([url, body]) }),
          );
          if (done) refresh();
          return !!done;
        }}
      />
      <Notice error={command.error} />
    </details>
  );
}
