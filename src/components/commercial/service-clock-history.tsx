"use client";

import { useState } from "react";
import type { CaseInterval } from "@/lib/api/commercial-service-cases";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath } from "@/lib/api/commercial-project";
import { ProjectForm } from "./project-form";
import { canReview, secondaryClass } from "./ui";
import { useCommercialAction } from "./use-commercial-action";
import type { CaseDetailProps } from "./service-case-events";
import type { Board } from "./r11-delivery-fields";

const reason: Record<string, string> = {
  closed: "已关闭",
  verification: "复核（已计入处理）",
  working: "处理",
  internal: "内部等待计时",
  customer: "客户等待计时",
  paused: "约定暂停",
  review: "等待批复待核",
  off_shift: "非工作时段",
};
const stamp = (s: string) =>
  new Date(s).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false });
function Breakdown({ items }: { items: CaseInterval[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption>北京时间 · 起点计入，终点不计入</caption>
        <thead>
          <tr>
            {["起止", "日历版本", "依据", "首响秒数", "处理秒数"].map((name) => (
              <th key={name} scope="col">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((s, i) => (
            <tr key={i}>
              <td>
                {stamp(s.start)} — {stamp(s.end)}
              </td>
              <td>{s.calendar_rev ?? "未登记"}</td>
              <td>{reason[s.reason] ?? s.reason}</td>
              <td>{Number(s.response_seconds.toFixed(3))}</td>
              <td>{Number(s.charged_seconds.toFixed(3))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function ServiceClockHistory(props: CaseDetailProps) {
  const { row, space, userId, token, save } = props;
  const { data, clocks } = row;
  const [sources, setSources] = useState<Board["receipt_files"]>();
  const { perform, error, busy: loading } = useCommercialAction(props);
  if (!clocks?.segments || !data.contract) return null;
  const busy = props.busy || loading;
  const canAct = canReview(space.role) && (userId === data.owner_id || space.role === "owner");
  const current = data.contract;
  async function load() {
    const response = await perform(() =>
      commercialRequest<Board>(projectPath(row.opportunity_id) + "/acceptance-ledger", token),
    );
    setSources(response?.value.receipt_files);
  }
  const wait = data.events.filter((e) => e.action === "wait").at(-1);
  return (
    <details className="my-3 rounded-md border p-3">
      <summary>
        合同计时明细 ·{" "}
        {clocks.pending_review
          ? "依据待核"
          : clocks.paused
            ? "按约暂停"
            : "已计 " + clocks.charged_minutes + " 分钟"}
      </summary>
      {clocks.pending_review && <p role="status">等待条件或生效时间待核，暂不判断超时或生成提醒。</p>}
      {clocks.due_at && <p>处理截止 · {stamp(clocks.due_at)}</p>}
      <Breakdown items={clocks.segments} />
      {data.clock_revisions?.map((snapshot) => (
        <details key={snapshot.case_revision}>
          <summary>
            补充条款起效 {stamp(snapshot.effective_at)} · 原 {snapshot.original.charged_minutes} → 新{" "}
            {snapshot.updated.charged_minutes} 分钟
          </summary>
          <p>
            工单第 {snapshot.case_revision} 版 · 复算时间 {stamp(snapshot.updated.as_of)}
          </p>
          <p>原计入值</p>
          <Breakdown items={snapshot.original.segments} />
          <p>新计入值</p>
          <Breakdown items={snapshot.updated.segments} />
        </details>
      ))}
      {data.clock_alerts?.map((item) => (
        <p key={item.key}>
          内部提醒 · {item.kind === "response" ? "首响" : "处理"}已达 {item.threshold_minutes} 分钟 ·{" "}
          {stamp(item.at)} · 未向客户发送
        </p>
      ))}
      {canAct && (
        <>
          <ProjectForm
            fields={[{ key: "note", label: "核对补充条款及起效时间的依据", required: true }]}
            disclosure={"核对合同第 " + (current.revision + 1) + " 版"}
            busy={busy}
            submit="按补充条款起效时间重算"
            send={(f) =>
              save("events", {
                ...f,
                action: "amend_terms",
                contract_pin: { id: current.id, revision: current.revision + 1 },
              })
            }
          />
          {data.state === "waiting" &&
            wait?.wait_target === "customer" &&
            data.pause_while_waiting &&
            data.contract_terms?.pause_rule === "approval" && (
              <>
                <button
                  className={secondaryClass}
                  type="button"
                  onClick={() => void load()}
                  disabled={busy}
                >
                  选择项目暂停批复
                </button>
                {error && <p role="alert">{error}</p>}
                {sources && (
                  <>
                    <p>
                      归档审批原文单列“合同 {data.contract_ref} 同意暂停 年-月-日 时:分 至 年-月-日
                      时:分”，使用北京时间。以下时间按本机时区填写。
                    </p>
                    <ProjectForm
                      busy={busy}
                      fields={[
                        {
                          key: "approval_id",
                          label: "暂停批准原件",
                          required: true,
                          options: sources.map((a) => [
                            a.id,
                            a.filename + " · 第 " + a.version + " 版 · " + a.sha256.slice(0, 8),
                          ]),
                        },
                        {
                          key: "approved_at",
                          label: "实际批准时间",
                          kind: "datetime-local",
                          required: true,
                        },
                        { key: "until", label: "允许暂停至", kind: "datetime-local", required: true },
                      ]}
                      submit="核对并登记暂停"
                      send={(f) =>
                        save("events", {
                          action: "approve_pause",
                          note: "按项目审批核对暂停区间",
                          pause_window: {
                            ...f,
                            approved_at: new Date(f.approved_at).toISOString(),
                            until: new Date(f.until).toISOString(),
                          },
                        })
                      }
                    />
                  </>
                )}
              </>
            )}
          {data.state !== "closed" && !clocks.pending_review && (
            <ProjectForm
              disclosure="登记内部提醒"
              busy={busy}
              fields={[
                {
                  key: "clock_kind",
                  label: "提醒时钟",
                  options: [
                    ["response", "首响"],
                    ["processing", "处理"],
                  ],
                  required: true,
                },
                {
                  key: "threshold_minutes",
                  label: "已计入分钟阈值",
                  kind: "number",
                  min: 1,
                  step: 1,
                  required: true,
                },
              ]}
              submit="记录内部提醒"
              send={(f) =>
                save("events", {
                  note: "内部提醒",
                  action: "clock_warning",
                  warning: { ...f, threshold_minutes: Number(f.threshold_minutes) },
                })
              }
            />
          )}
        </>
      )}
    </details>
  );
}
