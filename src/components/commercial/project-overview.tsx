"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectApi, projectPath, WorkAssignment } from "@/lib/api/commercial-project";
import { stageLabels } from "./business-shared";
import { formatTime } from "./source-panels";
import type { OpportunityStage } from "@/lib/api/commercial-business";
import type { ProjectProps } from "./project-tools";
import type { BidSummary } from "./r7-radar";
import { CommercialIcon } from "./icons";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { useCommercialAction } from "./use-commercial-action";
import { Notice } from "./ui";
import { useCommercialRedesign } from "./workbench-edition";
import { GlobalHandoff } from "./r20-handoff";
import { LotDossier } from "./lot-dossier";

import { gapFor, packageName, statusFor } from "./lot-status";
export function ProjectOverview(props: ProjectProps) {
  const redesign = useCommercialRedesign();
  const { opportunity, token, userId, assignees } = props;
  const { go } = useWorkspaceNavigation();
  const { perform, error } = useCommercialAction(props);
  const [data, setData] = useState<{ bids: BidSummary[]; tasks: WorkAssignment[] } | null>(null);
  const revision = useRef<symbol | null>(null);
  const read = useCallback(async () => {
    const version = Symbol();
    revision.current = version;
    // A decision can disappear on a successful, filtered 200. Its old labels,
    // actions and evidence references cannot remain visible while the reads run.
    setData(null);
    const value = await perform(() =>
      Promise.all([
        commercialRequest<{ items: BidSummary[] }>(
          projectPath(opportunity.id) + "/bid-qualification-decisions",
          token,
        ),
        projectApi.assignments(token, opportunity.id),
      ]),
    );
    if (revision.current !== version) return;
    setData(
      value
        ? {
            bids: value.value[0].items,
            tasks: value.value[1].items
              .filter(
                (row) =>
                  row.opportunity_id === opportunity.id &&
                  row.owner_id === userId &&
                  row.status === "open",
              )
              .sort(
                (a, b) =>
                  (a.due_at ?? "\uffff").localeCompare(b.due_at ?? "\uffff") ||
                  a.id.localeCompare(b.id),
              ),
          }
        : null,
    );
  }, [opportunity.id, token, userId, perform]);
  useEffect(() => {
    let alive = true;
    const refresh = () => {
      if (!alive) return;
      if (document.hidden) {
        revision.current = null;
        setData(null);
      } else void read();
    };
    void Promise.resolve().then(() => {
      if (alive) void read();
    });
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      alive = false;
      revision.current = null;
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [read]);
  const owner = (id?: string | null) =>
    !id
      ? "待分派"
      : (assignees.find((member) => member.user_id === id)?.name ??
        (id === userId ? "本人" : "空间成员"));
  const openBid = (bid: BidSummary, rowId?: string) =>
    go({ section: "presales", tool: "bid", bidId: bid.bid_id, rowId });
  const blocked = data?.bids.find((bid) => statusFor(bid).tone === "warning");
  const gap = blocked && gapFor(blocked);
  const events = [...opportunity.stage_events].sort((a, b) =>
    b.created_at.localeCompare(a.created_at),
  );
  const handoff = data && !error && (
    <GlobalHandoff
      key={opportunity.id + "/" + opportunity.revision}
      opportunity={opportunity}
      bids={data.bids}
    />
  );
  if (redesign) return (
    <>
      {handoff}
      <LotDossier {...props} data={data} owner={owner} error={error} refresh={read} />
    </>
  );
  const overview = (
    <div className="cu-project-overview">
      <div className="cu-project-main">
        {blocked && (
          <section className="cu-project-blocker" aria-label="待核事项">
            <div>
              <CommercialIcon name="warning" size={18} />
              <strong>
                {packageName(blocked)} · {gap?.label ?? "核实投标条件"}
              </strong>
            </div>
            <p>{gap?.gap || blocked.blockers[0] || "硬资格条款需要复核。"}</p>
            <button
              type="button"
              className="cu-text-action"
              data-return-focus={"blocker-" + blocked.bid_id}
              onClick={() => openBid(blocked, gap?.id)}
            >
              查看条款与证据 <span aria-hidden="true">→</span>
            </button>
          </section>
        )}
        <section className="cu-project-card" aria-labelledby="project-lots-title">
          <header>
            <h2 id="project-lots-title">标包资格</h2>
            {data && <small>{data.bids.length} 个标包</small>}
          </header>
          <Notice error={error} />
          {!data && !error && <p role="status">正在读取标包与项目行动…</p>}
          {!data && error && (
            <button type="button" className="cu-text-action" onClick={() => void read()}>
              重新读取
            </button>
          )}
          {data?.bids.length === 0 && <p>当前商机还没有可见的标包记录。</p>}
          {!!data?.bids.length && (
            <div className="cu-project-table-wrap">
              <table className="cu-project-table">
                <thead>
                  <tr>
                    <th scope="col">包号与名称</th>
                    <th scope="col">资格状态</th>
                    <th scope="col">经办人</th>
                    <th scope="col">办理</th>
                  </tr>
                </thead>
                <tbody>
                  {data.bids.map((bid) => {
                    const state = statusFor(bid),
                      row = gapFor(bid),
                      actionable = state.tone === "warning";
                    return (
                      <tr key={bid.bid_id}>
                        <th scope="row">
                          <strong>{packageName(bid)}</strong>
                          <small>
                            {bid.title} · 第 {bid.bid_revision} 版
                          </small>
                        </th>
                        <td>
                          <span className="cu-project-status" data-tone={state.tone}>
                            {state.label}
                          </span>
                        </td>
                        <td>{owner(row?.owner_id ?? bid.decision?.data.owner_id)}</td>
                        <td>
                          <button
                            type="button"
                            className="cu-text-action"
                            data-return-focus={"lot-" + bid.bid_id}
                            aria-label={(actionable ? "核查 " : "查看 ") + packageName(bid)}
                            onClick={() => openBid(bid, actionable ? row?.id : undefined)}
                          >
                            {actionable ? "核查条款" : "查看记录"}
                          </button>
                          {row && !bid.terminated && bid.deadline_status !== "ended" && (
                            <button type="button" className="cu-text-action"
                              data-return-focus={"visit-" + bid.bid_id}
                              aria-label={"填写 " + packageName(bid) + " 首访单"}
                              onClick={() => go({section:"presales", tool:"firstVisit", bidId:bid.bid_id, rowId:row.id})}>
                              填写首访单
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
        <section className="cu-project-card">
          <header>
            <h2>我的待办</h2>
            <button
              type="button"
              className="cu-text-action"
              data-return-focus="overview-plan"
              onClick={() => go({ section: "overview", tool: "plan" })}
            >
              六卡与行动
            </button>
          </header>
          {data &&
            (data.tasks.length ? (
              <ul className="cu-project-records">
                {data.tasks.map((task) => (
                  <li key={task.id}>
                    <button
                      type="button"
                      className="cu-text-action"
                      data-return-focus={"assignment-" + task.id}
                      onClick={() =>
                        go({ section: "overview", tool: "plan", assignmentId: task.id })
                      }
                    >
                      {task.title}
                    </button>
                    <small>{task.due_at ? "到期 " + formatTime(task.due_at) : "期限待确认"}</small>
                  </li>
                ))}
              </ul>
            ) : (
              <p>当前没有分派给我的待办。</p>
            ))}
        </section>
      </div>
      <aside className="cu-project-side">
        <section className="cu-project-card">
          <header>
            <h2>下一步跟进</h2>
          </header>
          <strong>{opportunity.next_action || "待商定下一步"}</strong>
          <p>
            {owner(opportunity.owner_id)} ·{" "}
            {opportunity.deadline ? formatTime(opportunity.deadline) : "期限待确认"}
          </p>
          <button
            type="button"
            className="cu-text-action"
            data-return-focus="overview-coaching"
            onClick={() => go({ section: "presales", tool: "coaching" })}
          >
            新人首访准备 <span aria-hidden="true">→</span>
          </button>
        </section>
        <section className="cu-project-card">
          <header>
            <h2>最近阶段变更</h2>
          </header>
          {events.length ? (
            <ol className="cu-project-events">
              {events.slice(0, 3).map((event) => (
                <li key={event.id}>
                  <strong>
                    {stageLabels[event.to_stage as OpportunityStage] ?? event.to_stage}
                  </strong>
                  {event.reason && <p>{event.reason}</p>}
                  <small>
                    {formatTime(event.created_at)} · {owner(event.actor_id)}
                  </small>
                </li>
              ))}
            </ol>
          ) : (
            <p>暂无阶段变更记录。</p>
          )}
        </section>
      </aside>
    </div>
  );
  return <>{handoff}{overview}</>;
}

export function ProjectHistory({ opportunity, assignees, userId }: ProjectProps) {
  const events = [...opportunity.stage_events].sort((a, b) =>
    b.created_at.localeCompare(a.created_at),
  );
  const actions = [...opportunity.actions].sort(
    (a, b) => b.opportunity_revision - a.opportunity_revision,
  );
  const owner = (id: string) =>
    assignees.find((member) => member.user_id === id)?.name ??
    (id === userId ? "本人" : "空间成员");
  return (
    <section className="cu-project-card">
      <header>
        <h2>阶段与跟进记录</h2>
      </header>
      {!events.length && !actions.length && <p>当前没有可见的阶段或跟进记录。</p>}
      {!!events.length && (
        <ol className="cu-project-events" aria-label="阶段记录">
          {events.map((event) => (
            <li key={event.id}>
              <strong>{stageLabels[event.to_stage as OpportunityStage] ?? event.to_stage}</strong>
              <p>{event.reason}</p>
              <small>
                {formatTime(event.created_at)} · {owner(event.actor_id)}
              </small>
            </li>
          ))}
        </ol>
      )}
      {!!actions.length && (
        <ul className="cu-project-events" aria-label="行动记录">
          {actions.map((action) => (
            <li key={action.id}>
              <strong>{action.summary}</strong>
              <small>
                {action.current ? "当前跟进" : "历史跟进"} · 第 {action.opportunity_revision} 版 ·{" "}
                {owner(action.owner_id)}
              </small>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
