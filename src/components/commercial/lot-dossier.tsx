"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { WorkAssignment } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import type { BidSummary, BidSource } from "./r7-radar";
import { businessTime } from "./compact-work-queue";
import { EvidencePassage } from "./evidence-reader";
import { gapFor, packageName, statusFor } from "./lot-status";
import { Notice } from "./ui";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { stageLabels } from "./business-shared";
import "./compact-work.css";

type Row = BidSummary["rows"][number];
type Props = ProjectProps & {
  data: { bids: BidSummary[]; tasks: WorkAssignment[] } | null;
  owner: (id?: string | null) => string;
  error: string;
  refresh: () => Promise<void>;
};
function citation(row?: Row) {
  if (row?.requirement_source || row?.requirement_ref)
    return row.requirement_source || row.requirement_ref;
  if (row?.attachment_id && row.attachment_signal_id)
    return {
      signal_id: row.attachment_signal_id,
      attachment_id: row.attachment_id,
    };
}
function labelFor(source: Partial<BidSource>, fallback: string) {
  return [
    source.title || fallback,
    source.version && "第 " + source.version + " 版",
    source.paragraph && "第 " + source.paragraph + " 段",
  ]
    .filter(Boolean)
    .join(" · ");
}
function readOnly(bid: BidSummary) {
  return (
    bid.terminated ||
    bid.deadline_status === "ended" ||
    (bid.decision_current && bid.decision?.data.outcome === "decline")
  );
}
export function LotDossier(props: Props) {
  const { opportunity, data, owner, error, refresh } = props;
  const nav = useWorkspaceNavigation();
  const { route, go, canBack, back } = nav;
  const scoped = data?.bids.find((b) => b.bid_id === route.bidId);
  const scopedRow = route.rowId
    ? scoped?.rows.find((row) => row.id === route.rowId)
    : undefined;
  const source =
    scoped && (route.rowId ? citation(scopedRow) : scoped.termination_source);
  const visibleEvidence = Boolean(route.bidId);
  const heading = useRef<HTMLHeadingElement>(null);
  const loaded = Boolean(data);
  const [returnedBid, setReturnedBid] = useState("");
  useEffect(() => {
    if (visibleEvidence) heading.current?.focus({ preventScroll: true });
  }, [visibleEvidence, route.bidId, route.rowId, loaded]);
  const close = useCallback(() => {
    if (canBack) back();
    else {
      const bid = route.bidId;
      setReturnedBid(bid ?? "");
      go(
        {
          section: "overview",
          tool: undefined,
          bidId: undefined,
          rowId: undefined,
        },
        "replace",
      );
      if (bid)
        requestAnimationFrame(() =>
          document
            .querySelector<HTMLButtonElement>(
              '[data-return-focus="cite-' + bid + '"]',
            )
            ?.focus(),
        );
    }
  }, [canBack, back, go, route.bidId]);
  const ordered = [...(data?.bids ?? [])].sort(
    (a, b) =>
      Number(readOnly(a)) - Number(readOnly(b)) ||
      a.package_key.localeCompare(b.package_key, "zh-CN", { numeric: true }) ||
      a.bid_id.localeCompare(b.bid_id),
  );
  const history = [...opportunity.stage_events].sort((a, b) =>
    b.created_at.localeCompare(a.created_at),
  );
  return (
    <div
      className={"cu-dossier" + (visibleEvidence ? " cu-with-evidence" : "")}
    >
      <div className="cu-dossier-work">
        <header className="cu-desk-head">
          <h2>标包核查{data && <small>{data.bids.length}</small>}</h2>
          <small>待办理在前</small>
        </header>
        <Notice error={error} />
        {error && (
          <button className="cu-text-action" onClick={() => void refresh()}>
            重新读取
          </button>
        )}
        {!data && !error && <p role="status">正在读取标包与项目行动…</p>}
        {data && !ordered.length && <p>当前商机没有可见标包。</p>}
        {ordered.length > 0 && (
          <table className="cu-ledger cu-lots" aria-label="标包核查">
            <thead>
              <tr>
                <th scope="col">标包与依据</th>
                <th scope="col">资格与时点</th>
                <th scope="col">条款经办</th>
                <th scope="col">办理</th>
              </tr>
            </thead>
            <tbody>
              {ordered.map((bid) => {
                const state = statusFor(bid);
                const row = gapFor(bid) || bid.rows[0];
                const closed = readOnly(bid);
                const cite = bid.terminated
                  ? bid.termination_source
                  : citation(row);
                const refRow = bid.terminated ? undefined : row?.id;
                const gap = bid.terminated
                  ? bid.termination_source?.quote || "本包已停止响应"
                  : closed
                    ? state.label
                    : row?.gap ||
                      (row && row.state !== "met"
                        ? row.label +
                          (row.state === "failed"
                            ? " · 条件不符"
                            : " · 证明材料待核")
                        : bid.blockers[0]);
                const when = bid.terminated
                  ? bid.termination_source?.published_at
                  : bid.deadline;
                const date = when
                  ? (bid.terminated ? "终止公告 " : "投标截止 ") +
                    businessTime(when)
                  : bid.terminated
                    ? "公告日期待核"
                    : bid.deadline_status === "ended"
                      ? "窗口已结束"
                      : "投标日期待核";
                const canPrepare =
                  !closed &&
                  !!row &&
                  (row.state === "gap" || row.state === "failed");
                const name = packageName(bid);
                return (
                  <tr
                    key={bid.bid_id}
                    data-selected={
                      (scoped?.bid_id ?? returnedBid) === bid.bid_id ||
                      undefined
                    }
                  >
                    <th scope="row">
                      <span className="cu-lot-key">{name}</span> {bid.title}
                      {gap && <small>{gap}</small>}
                      {cite ? (
                        <button
                          className="cu-citation"
                          aria-label={
                            "核对 " +
                            name +
                            " " +
                            (bid.terminated ? "终止依据" : row?.label) +
                            "原文"
                          }
                          data-return-focus={"cite-" + bid.bid_id}
                          onClick={() =>
                            go(
                              {
                                section: "overview",
                                tool: undefined,
                                bidId: bid.bid_id,
                                rowId: refRow,
                              },
                              visibleEvidence ? "replace" : "push",
                            )
                          }
                        >
                          {labelFor(
                            cite,
                            bid.terminated ? "终止公告" : "条款原文",
                          )}
                        </button>
                      ) : (
                        <small>
                          {bid.terminated ? "终止原件待核" : "原文位置待核"}
                        </small>
                      )}
                    </th>
                    <td data-label="资格与时点">
                      <span className="cu-state" data-tone={state.tone}>
                        {state.label}
                      </span>
                      <small>{date}</small>
                    </td>
                    <td data-label="条款经办">{owner(row?.owner_id)}</td>
                    <td data-label="办理">
                      <button
                        className={canPrepare ? "cu-button" : "cu-text-action"}
                        data-return-focus={"lot-" + bid.bid_id}
                        aria-label={
                          canPrepare
                            ? "准备 " + name + "首访"
                            : "查看 " + name + "决定"
                        }
                        onClick={() =>
                          go({
                            section: "presales",
                            tool: canPrepare ? "coaching" : "bid",
                            bidId: bid.bid_id,
                            rowId: canPrepare ? row.id : undefined,
                          })
                        }
                      >
                        {canPrepare ? "准备首访" : "查看决定"}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        <section className="cu-desk-section">
          <h3>跟进事项</h3>
          <ul>
            <li>
              <strong>{opportunity.next_action || "下一步待商定"}</strong>
              <small>
                商机主责 · {owner(opportunity.owner_id)} ·{" "}
                {businessTime(opportunity.deadline)}
              </small>
            </li>
            {data?.tasks.map((task) => (
              <li key={task.id}>
                <button
                  className="cu-text-action"
                  data-return-focus={"assignment-" + task.id}
                  onClick={() =>
                    go({
                      section: "overview",
                      tool: "plan",
                      assignmentId: task.id,
                      bidId: undefined,
                      rowId: undefined,
                    })
                  }
                >
                  {task.title}
                </button>
                <small>我的待办 · {businessTime(task.due_at)}</small>
              </li>
            ))}
          </ul>
        </section>
        {!!history.length && (
          <section className="cu-desk-section">
            <h3>近期办理记录</h3>
            <ol>
              {history.slice(0, 3).map((e) => (
                <li key={e.id}>
                  <time>{businessTime(e.created_at)}</time>
                  <strong>
                    {stageLabels[e.to_stage as keyof typeof stageLabels] ||
                      e.to_stage}
                  </strong>
                  <span>{e.reason}</span>
                </li>
              ))}
            </ol>
          </section>
        )}
      </div>
      <aside
        className="cu-dossier-side"
        onKeyDown={(event) => {
          if (
            visibleEvidence &&
            event.key === "Escape" &&
            !(event.target as HTMLElement).closest("dialog")
          ) {
            event.stopPropagation();
            close();
          }
        }}
        aria-label={visibleEvidence ? "标包依据" : "商机资料"}
      >
        {visibleEvidence ? (
          <>
            <h3 tabIndex={-1} ref={heading}>
              {scoped ? packageName(scoped) + " · 办理依据" : "办理依据"}
            </h3>
            {source && scoped ? (
              <EvidencePassage
                {...props}
                key={[
                  scoped.bid_id,
                  route.rowId,
                  source.signal_id,
                  "revision_id" in source
                    ? source.revision_id
                    : source.attachment_id,
                ].join("/")}
                region="lot-evidence-passage"
                spaceId={props.space.space_id}
                context={scopedRow?.label || "标包终止依据"}
                label="核对原文"
                signalId={source.signal_id}
                revisionId={
                  "revision_id" in source ? source.revision_id : undefined
                }
                spanId={"span_id" in source ? source.span_id : undefined}
                attachmentId={
                  "attachment_id" in source ? source.attachment_id : undefined
                }
                close={close}
              />
            ) : (
              <>
                <p role="status">
                  {!data && !error
                    ? "正在读取依据…"
                    : "此包或指定依据当前不可用。"}
                </p>
                <button className="cu-text-action" onClick={close}>
                  返回标包
                </button>
              </>
            )}
          </>
        ) : (
          <>
            <h3>商机资料</h3>
            <dl>
              <dt>商机主责</dt>
              <dd>{owner(opportunity.owner_id)}</dd>
              <dt>跟进日期</dt>
              <dd>{businessTime(opportunity.deadline)}</dd>
              <dt>记录版本</dt>
              <dd>第 {opportunity.revision} 版</dd>
            </dl>
            <h3>项目办理</h3>
            <button
              className="cu-text-action"
              data-return-focus="overview-plan"
              onClick={() => go({ section: "overview", tool: "plan" })}
            >
              六卡与行动
            </button>
            <button
              className="cu-text-action"
              data-return-focus="overview-bids"
              onClick={() => go({ section: "presales", tool: "bid" })}
            >
              标包资格与投标响应
            </button>
            <button
              className="cu-text-action"
              data-return-focus="overview-coaching"
              onClick={() => go({ section: "presales", tool: "coaching" })}
            >
              新人首访准备
            </button>
          </>
        )}
      </aside>
    </div>
  );
}
