"use client";
import { useEffect, useState } from "react";
import type { CommercialSpace } from "@/lib/api/commercial";
import {
  casesApi,
  caseStates,
  serviceDuration,
  type ServiceCase,
} from "@/lib/api/commercial-service-cases";
import { AuthBoundary, useCommercialAction } from "./use-commercial-action";
import { CommercialIcon } from "./icons";
import { AppIcon } from "@/components/ui/app-icon";
import queue from "./service-queue.module.css";
import { Notice, secondaryClass, WorkStatus } from "./ui";
import { useCommercialRedesign } from "./workbench-edition";
import { ReadStatus } from "./r18-coordination";
import { ResponseTiming } from "./r17-dispatch";
import { ContractClock, NextVisit } from "./fulfillment-record";
import styles from "./fulfillment-record.module.css";
import { useReturnState } from "./workspace-navigation";

export function CaseClock({
  data,
  clocks,
}: Pick<ServiceCase, "data" | "clocks">) {
  const candidate = useCommercialRedesign();
  if (candidate) return <ContractClock data={data} clocks={clocks} />;
  const remaining = clocks.remaining_minutes;
  const paused =
    clocks.paused ??
    (data.contract && data.state === "waiting" && data.pause_while_waiting);
  const waitNote =
    paused &&
    data.events?.filter((event) => event.action === "wait").at(-1)?.note;
  const duration =
    remaining == null ? null : serviceDuration(Math.abs(remaining));
  const clockLabel = clocks.overdue ? "已超时 " : "剩余 ";
  const label =
    duration === null
      ? "时限待核"
      : (data.state === "closed" ? "关闭时" : "") + clockLabel + duration;
  return (
    <div className="cu-clock">
      {!data.contract ? (
        <>
          <WorkStatus tone="attention">合同计时待核</WorkStatus>
          {duration !== null && <span>人工登记 · {label}</span>}
        </>
      ) : (
        <WorkStatus
          tone={clocks.overdue ? "terminal" : paused ? "attention" : "active"}
        >
          {label}
        </WorkStatus>
      )}
      {paused && (
        <span>暂停 · 等待客户反馈{waitNote ? " · " + waitNote : ""}</span>
      )}
    </div>
  );
}

const filters = {
  mine: "我的未结工单",
  team: "团队未结",
  coordination: "待我协办",
  escalate: "协办超期",
  redo: "待我重派",
  overdue: "已超期",
  response_due: "团队待首响",
  first_hour: "首响一小时内到期或已过期",
  visit_due: "今日应访及逾期",
  closed: "已关闭",
  sales: "待我领取的续约或扩展",
};
type Filter = keyof typeof filters;
const groups = [
  { name: "工单归属", icon: "ticket", keys: ["mine", "team", "closed"] },
  {
    name: "时限提醒",
    icon: "clock",
    keys: ["response_due", "first_hour", "overdue"],
  },
  {
    name: "协办分工",
    icon: "people",
    keys: ["coordination", "escalate", "redo"],
  },
  { name: "回访跟进", icon: "handoff", keys: ["visit_due", "sales"] },
] as const;
type Props = AuthBoundary & {
  token: string;
  space: CommercialSpace;
  userId: string;
  onOpen: (project: string, ticket: string) => void;
};

export function ServiceQueue({ token, space, userId, onOpen, ...auth }: Props) {
  const candidate = useCommercialRedesign();
  const [filter, setFilter] = useReturnState<Filter>("service-filter", "mine");

  const [pages, setPages] = useReturnState<string[]>("service-pages", [""]);
  const [selected, setSelected] = useReturnState("service-selected", "");
  const cursor = pages[pages.length - 1];
  const [refresh, setRefresh] = useState(0);
  const { perform, busy, error } = useCommercialAction(auth);
  const [response, setResponse] = useState<{
    scope: string;
    items: ServiceCase[];
    next: string | null;
  } | null>(null);
  const scope = JSON.stringify([
    space.space_id,
    userId,
    token,
    refresh,
    filter,
    cursor,
    candidate,
  ]);
  const loaded = response?.scope === scope;
  const items = loaded ? response.items : [];
  const next = loaded ? response.next : null;
  useEffect(() => {
    let active = true;
    void perform(() =>
      casesApi.queue(token, space.space_id, {
        view: filter === "overdue" && candidate ? "contract_overdue" : filter,
        limit: 25,
        cursor,
      }),
    ).then((result) => {
      if (active) {
        setResponse(
          result
            ? {
                scope,
                items: result.value.items,
                next: result.value.next_cursor ?? null,
              }
            : null,
        );
      }
    });
    return () => {
      active = false;
    };
  }, [
    perform,
    token,
    space.space_id,
    refresh,
    filter,
    cursor,
    scope,
    candidate,
  ]);
  const rows = items.filter(({ data, clocks, coordination: c }) => {
    if (filter === "coordination")
      return c?.state === "request" && c.assigned_to_me;
    if (filter === "escalate") return c?.overdue;
    if (filter === "redo")
      return (
        data.owner_id === userId &&
        (c?.state === "return" || c?.state === "stale")
      );
    if (filter === "visit_due") return data.r7_followup?.status === "pending";
    if (filter === "first_hour")
      return (
        data.state !== "closed" &&
        ["due", "late"].includes(clocks.response_status ?? "")
      );
    if (filter === "response_due")
      return data.state !== "closed" && clocks.first_response_minutes == null;
    if (filter === "sales")
      return data.expansions?.some(
        (x) => x.status === "proposed" && x.owner_id === userId,
      );
    if (filter === "closed") return data.state === "closed";
    return (
      data.state !== "closed" &&
      (filter === "team" ||
        (filter === "overdue"
          ? clocks.overdue === true && (!candidate || Boolean(data.contract))
          : data.owner_id === userId))
    );
  });
  function switchTo(view: Filter) {
    setPages([""]);
    setFilter(view);
    setSelected("");
  }
  return (
    <section
      aria-label="跨项目服务队列"
      className={"cu-queue-surface " + queue.panel}
    >
      <div className={queue.toolbar}>
        <h2>服务工单</h2>
        <span role="status">{loaded ? "本页 " + rows.length + " 条" : ""}</span>
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => {
            setPages([""]);
            setRefresh((n) => n + 1);
          }}
        >
          <AppIcon name="refresh" width={15} height={15} aria-hidden="true" />
          刷新工单
        </button>
      </div>
      <div
        className={"cu-filter-bar " + queue.groups}
        role="group"
        aria-label="工单范围"
      >
        {groups.map((group) => (
          <div
            key={group.name}
            className={queue.group}
            role="group"
            aria-label={group.name}
          >
            <strong>
              <CommercialIcon name={group.icon} size={16} />
              {group.name}
            </strong>
            <div>
              {group.keys.map((key) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={filter === key}
                  onClick={() => switchTo(key)}
                >
                  {filters[key]}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
      {["coordination", "escalate", "redo"].includes(filter) && (
        <p className="cu-state-line">
          按查询时点核对内部协办。点击工单标题查看原请求，协办期限独立于合同计时。
        </p>
      )}
      {["first_hour", "response_due", "visit_due"].includes(filter) && (
        <p className="cu-state-line">
          {filter === "visit_due"
            ? "按上海日期，含已关闭工单的未完成回访。"
            : "按查询时点计算，刷新可更新。仅登记合同且计时有效的工单进入临期筛选。"}
        </p>
      )}
      <Notice error={error} />
      {!loaded && !error && (
        <p role="status" className="cu-state-line">
          正在读取工单…
        </p>
      )}
      {loaded && !rows.length && (
        <div className={queue.empty}>
          <div aria-hidden="true">
            <CommercialIcon name="ticket" size={24} />
          </div>
          <p>当前筛选下没有工单。</p>
          <span>
            {next
              ? "本页没有匹配结果，可以继续查看下一页。"
              : "已查看「" + filters[filter] + "」，可切换其他范围或稍后刷新。"}
          </span>
          {filter !== "team" && (
            <button
              type="button"
              className={secondaryClass}
              onClick={() => switchTo("team")}
            >
              查看团队未结工单
            </button>
          )}
        </div>
      )}
      {loaded && selected && !rows.some((r) => r.id === selected) && (
        <p role="status" className="cu-state-line">
          之前查看的工单已不在当前列表。
        </p>
      )}
      {candidate && rows.length > 0 && (
        <table className={styles.table} aria-label="服务工单">
          <thead>
            <tr>
              {["工单与项目", "处理状态", "合同计时", "下次回访"].map(
                (label) => (
                  <th scope="col" key={label}>
                    {label}
                  </th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} aria-current={selected === row.id || undefined}>
                <td>
                  <button
                    type="button"
                    data-return-focus={"case-" + row.id}
                    onClick={() => {
                      setSelected(row.id);
                      onOpen(row.opportunity_id, row.id);
                    }}
                  >
                    {row.data.title}
                  </button>
                  <small className={styles.muted}>
                    {row.opportunity_title} · {row.baseline.item} 第{" "}
                    {row.baseline.revision} 版
                  </small>
                </td>
                <td data-label="处理状态">
                  {caseStates[row.data.state] ?? "状态待核"}
                  <ReadStatus value={row.coordination} />
                </td>
                <td data-label="合同计时">
                  <ContractClock {...row} />
                  <ResponseTiming clocks={row.clocks} />
                </td>
                <td data-label="下次回访">
                  <NextVisit
                    data={row.data}
                    overdue={row.next_visit_status === "overdue"}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {!candidate && rows.length > 0 && (
        <div className="cu-case-columns" aria-hidden="true">
          <span>工单与交付依据</span>
          <span>处理状态</span>
          <span>合同时钟</span>
        </div>
      )}
      {!candidate && (
        <ul className="cu-case-list">
          {rows.map(
            ({
              id,
              data,
              baseline,
              clocks,
              opportunity_id,
              opportunity_title,
              coordination,
            }) => (
              <li key={id} data-selected={selected === id}>
                <div className="cu-case-object">
                  <button
                    className="cu-object-link text-left font-semibold underline"
                    data-return-focus={"case-" + id}
                    onClick={() => {
                      setSelected(id);
                      onOpen(opportunity_id, id);
                    }}
                  >
                    {data.title}
                  </button>
                  <p>
                    {opportunity_title} · {baseline.item}（第{" "}
                    {baseline.revision} 版）
                  </p>
                </div>
                <div>
                  <WorkStatus
                    tone={data.state === "closed" ? "confirmed" : "neutral"}
                  >
                    {caseStates[data.state] ?? "状态待核"}
                  </WorkStatus>
                  <ReadStatus value={coordination} />
                  <p>
                    处理 {serviceDuration(clocks.work_minutes)} · 等待{" "}
                    {serviceDuration(clocks.waiting_minutes)}
                  </p>
                </div>
                <div>
                  <CaseClock data={data} clocks={clocks} />
                  <ResponseTiming clocks={clocks} />
                </div>
              </li>
            ),
          )}
        </ul>
      )}
      {(next || pages.length > 1) && (
        <nav aria-label="工单分页" className="cu-pager">
          <button
            className={secondaryClass}
            disabled={busy || pages.length === 1}
            onClick={() => setPages((prev) => prev.slice(0, -1))}
          >
            上一页
          </button>
          <span>第 {pages.length} 页</span>
          <button
            className={secondaryClass}
            disabled={busy || !next}
            onClick={() => next && setPages((prev) => [...prev, next])}
          >
            下一页
          </button>
        </nav>
      )}
    </section>
  );
}
