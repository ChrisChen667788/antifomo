"use client";
import { memo } from "react";
import type { Opportunity } from "@/lib/api/commercial-business";
import { stageLabels } from "./business-shared";
import { formatTime } from "./source-panels";
import { CommercialIcon } from "./icons";
import { FollowupReasons } from "./followup-priority";
import type { AuthBoundary } from "./use-commercial-action";

type Props = AuthBoundary & {
  item: Opportunity;
  group: "actionable" | "evidence_needed" | "closed";
  focused: boolean;
  modern: boolean;
  token: string;
  editable: boolean;
  onSelect: (id: string) => void;
  onOpen: (id: string) => void;
  refresh: () => Promise<void>;
};

export const TodayOpportunityRow = memo(function TodayOpportunityRow({
  item,
  group,
  focused,
  modern,
  token,
  editable,
  onSelect,
  onOpen,
  refresh,
  onExpired,
  onForbidden,
}: Props) {
  return (
    <article className="cu-task" data-selected={(modern && focused) || undefined}>
      <div className="cu-task-head">
        <div>
          <button
            className="cu-task-title"
            data-return-focus={"open-" + item.id}
            onClick={() => {
              onSelect(item.id);
              onOpen(item.id);
            }}
          >
            {item.title}
          </button>
          <p className="cu-task-action">
            <CommercialIcon name="arrow" size={14} style={{ flexShrink: 0, marginTop: 3 }} />
            {item.next_action}
          </p>
        </div>
        <span
          className={
            "cu-pill " +
            (group === "evidence_needed"
              ? "cu-pill-amber"
              : group === "actionable"
                ? "cu-pill-indigo"
                : "")
          }
        >
          {stageLabels[item.stage]}
        </span>
      </div>
      <div className="cu-task-footer">
        <span className="cu-task-date">
          <CommercialIcon name="clock" size={13} />
          {item.deadline ? "跟进 " + formatTime(item.deadline) : "跟进期限待确认"}
        </span>
        <div className="flex items-center gap-4">
          {item.priority ? (
            <span className="cu-task-score">
              <span
                className="cu-score-track"
                role="meter"
                aria-label="证据支持的优先级下界"
                aria-valuenow={item.priority.lower}
                aria-valuemin={0}
                aria-valuemax={100}
              >
                <i style={{ width: item.priority.lower + "%" }} />
              </span>
              {item.priority.lower}–{item.priority.upper} · 证据{" "}
              {Math.round(item.priority.coverage * 100)}%
            </span>
          ) : (
            <span className="cu-task-score">诊断待补齐</span>
          )}
          {modern ? (
            <button
              className="cu-text-action"
              aria-label={"查看摘要：" + item.title}
              aria-pressed={focused}
              onClick={() => onSelect(item.id)}
            >
              查看摘要
            </button>
          ) : (
            <button
              className="text-indigo-600"
              aria-label={"查看并处理商机：" + item.title}
              onClick={() => onOpen(item.id)}
            >
              <CommercialIcon name="arrow" size={16} />
            </button>
          )}
        </div>
      </div>
      <FollowupReasons
        deferContent={modern}
        item={item}
        token={token}
        editable={editable}
        refresh={refresh}
        onExpired={onExpired}
        onForbidden={onForbidden}
      />
    </article>
  );
});
