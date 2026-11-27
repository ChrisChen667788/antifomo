"use client";
import { memo, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { Opportunity } from "@/lib/api/commercial-business";
import { sendJSON } from "@/lib/api/commercial-project";
import { stageLabels } from "./business-shared";
import { ProjectForm } from "./project-form";
import { AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { Notice } from "./ui";
import { formatTime } from "./source-panels";

const fact: Record<string, string> = {
  yes: "有依据支持",
  no: "未满足",
  unknown: "待核实",
};
const noticeLabels: Record<string, string> = {
  invitation: "采购公告",
  intention: "采购意向",
  correction: "更正",
  result: "采购结果",
  termination: "终止",
};
const preference = {
  normal: "按系统排序",
  first: "本组优先跟进",
  later: "本组稍后跟进",
};

type Props = AuthBoundary & {
  item: Opportunity;
  token: string;
  editable: boolean;
  refresh: () => Promise<void>;
  deferContent?: boolean;
  defaultOpen?: boolean;
};

export const FollowupReasons = memo(function FollowupReasons(props: Props) {
  const [opened, setOpened] = useState(false);
  const summary = useRef<HTMLElement>(null);
  function focusResult() {
    requestAnimationFrame(() => {
      const target =
        summary.current ??
        document.querySelector<HTMLElement>('.cu-list-tabs button[aria-pressed="true"]');
      target?.focus({ preventScroll: true });
    });
  }
  const view = props.item.followup_priority;
  if (!view) return null;
  return (
    <details open={props.defaultOpen}
      className="mt-2 text-sm"
      onToggle={(event) => {
        if (event.currentTarget.open) setOpened(true);
      }}
    >
      <summary
        ref={summary}
        data-return-focus={"priority-" + props.item.id}
        className="cursor-pointer"
      >
        跟进依据与排序
      </summary>
      {(!props.deferContent || opened) && (
        <FollowupDetails {...props} view={view} focusResult={focusResult} />
      )}
    </details>
  );
});
function FollowupDetails({
  item,
  token,
  editable,
  refresh,
  view,
  focusResult,
  ...auth
}: Props & { view: NonNullable<Opportunity["followup_priority"]>; focusResult: () => void }) {
  const { perform, busy, error } = useCommercialAction(auth);
  const idem = useIdempotency();
  const [notice, setNotice] = useState("");
  return (
    <>
      <dl className="my-2 grid gap-1">
        <div>
          <dt className="inline">客户需求与能力匹配</dt> ·{" "}
          <dd className="inline">{fact[view.customer_fit]}</dd>
        </div>
        <div>
          <dt className="inline">当前商机阶段</dt> ·{" "}
          <dd className="inline">{stageLabels[item.stage]}</dd>
        </div>
        {view.source_type === "procurement" && (
          <div>
            <dt className="inline">采购阶段</dt> ·{" "}
            <dd className="inline">{noticeLabels[view.source_stage ?? ""] ?? "待核实"}</dd>
          </div>
        )}
        <div>
          <dt className="inline">投标截止</dt> ·{" "}
          <dd className="inline">
            {view.submission
              ? formatTime(view.submission)
              : view.deadline_status === "ended"
                ? "已结束"
                : "待确认"}
          </dd>
        </div>
        <div>
          <dt className="inline">硬资格</dt> ·{" "}
          <dd className="inline">
            {fact[view.qualification]} {view.qualification_gap}
          </dd>
        </div>
        <div>
          <dt className="inline">来源</dt> · <dd className="inline">{view.source_title}</dd>
        </div>
      </dl>
      {[...view.fit_evidence, ...view.qualification_evidence].map((ref, i) => (
        <blockquote key={i}>{ref.quote}</blockquote>
      ))}
      {view.requires_review && <p>商机或来源已变更，请重新核对排序。</p>}
      {view.reason && (
        <p>
          {preference[view.preference]} · {view.reason}
        </p>
      )}
      {editable && view.can_edit && (
        <ProjectForm
          key={view.revision + view.basis}
          fields={[
            {
              key: "preference",
              label: "在本组的顺序",
              options: Object.entries(preference),
              initial: view.preference,
              required: true,
            },
            { key: "reason", label: "调整原因", required: true },
          ]}
          submit="保存排序判断"
          busy={busy}
          send={async (d) => {
            const body = {
              expected_revision: view.revision,
              basis: view.basis,
              ...d,
            };
            const res = await perform(() =>
              commercialRequest(
                "/api/commercial/opportunities/" + item.id + "/followup-priority",
                token,
                sendJSON({
                  ...body,
                  idempotency_key: idem({ id: item.id, body }),
                }),
              ),
            );
            if (!res) return false;
            await refresh();
            setNotice("已记录排序判断。");
            focusResult();
            return true;
          }}
        />
      )}
      <Notice error={error} message={notice} />
    </>
  );
}
