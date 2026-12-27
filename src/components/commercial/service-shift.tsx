"use client";

import { activeWait, pausedForCustomer, serviceState } from "./r22-service-wait";
import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath } from "@/lib/api/commercial-project";
import { type ProjectField, ProjectForm } from "./project-form";
import { canReview, secondaryClass } from "./ui";
import type { CaseDetailProps } from "./service-case-events";
import { useCommercialAction } from "./use-commercial-action";
import { type Board } from "./r11-delivery-fields";

type Contract = { id: string; revision: number; data: { contract_ref: string } };
const local = (s: string) => new Date(s).toLocaleString("zh-CN");
const pin = (s: string) => {
  const [id, n] = s.split("/");
  return { id, revision: Number(n) };
};
const schedule: ProjectField[] = [
  ["window_start", "批复开始"],
  ["window_end", "批复结束"],
  ["first_inspection", "首次巡检"],
  ["observe_until", "观察期至"],
  ["next_visit_at", "下一次回访"],
].map(([key, label]) => ({ key, label, kind: "datetime-local", required: true }));

export function CaseShift(p: CaseDetailProps) {
  const { row, space, userId, token } = p;
  return row.handover ? (
    <ShiftDetail key={JSON.stringify([space.space_id, userId, token, row.id, row.revision])} {...p} />
  ) : null;
}

function ShiftDetail(props: CaseDetailProps) {
  const { row, space, userId, assignees, token, save } = props;
  const { handover: h, data: d, baseline } = row;
  const [sources, setSources] = useState<{ contracts: Contract[]; board: Board }>();
  const { perform, busy: loading, error } = useCommercialAction(props);
  const busy = props.busy || loading;
  if (!h) return null;
  const acting =
    canReview(space.role) && d.state !== "closed" && (d.owner_id === userId || space.role === "owner");
  const member = (id: string) => assignees.find((a) => a.user_id === id)?.name ?? "已分派成员";
  const prior = d.shift?.readback;
  const contracts =
    sources?.contracts.filter(
      () => !d.contract,
    ) ?? [];
  const lots =
    sources?.board.items.filter((c) => {
      const scope = c.data.scope;
      return (
        c.data.state === "operating" &&
        !c.data.history_only &&
        scope.delivery_id === d.delivery_id &&
        scope.revision === d.delivery_revision &&
        scope.item_id === d.item_id &&
        scope.purpose === d.purpose
      );
    }) ?? [];
  async function load() {
    const base = projectPath(row.opportunity_id);
    setSources(undefined);
    const result = await perform(() =>
      Promise.all([
        commercialRequest<{ items: Contract[] }>(base + "/service-contracts", token),
        commercialRequest<Board>(base + "/acceptance-ledger", token),
      ]),
    );
    if (result) setSources({ contracts: result.value[0].items, board: result.value[1] });
  }
  const pending = h.state !== "accepted";
  const wait = activeWait(d);
  const clocks = row.clocks;
  const previousVisit = prior?.next_visit_at;
  const elapsed = previousVisit && clocks?.as_of && Date.parse(previousVisit) < Date.parse(clocks.as_of);
  const visit = d.r7_followup?.status === "pending" ? d.r7_followup.due_on : undefined;
  const clock = d.contract_terms;
  return (
    <section className="space-y-2 rounded-md border p-3" aria-label="交接核对">
      <h4 className="font-semibold">
        {pending ? "待接管 · 临时值守" : "正式值守"} · {member(h.on_duty)}
      </h4>
      <p>
        {h.can_promise
          ? "登记合同 · " +
            d.contract_ref +
            " · 第 " +
            d.contract?.revision +
            " 版 · " +
            (clock?.calendar === "custom" ? clock.opens + "–" + clock.closes : "全天")
          : (d.contract ? "登记合同版本或生效时间待核" : d.contract_ref ? "手录条款待复核" : "未登记合同") + " · 已受理，不能承诺服务时限"}
      </p>
      {baseline.open_issues?.length ? (
        <p>冻结时未签收 · {baseline.open_issues.map((item) => item.title).join("、")}</p>
      ) : null}
      {pending && h.on_duty !== d.owner_id && (
        <p>待接班 · {member(d.owner_id)}。正式接管前仍由 {member(h.on_duty)} 值守。</p>
      )}
      {d.state === "waiting" && (
        <p>
          当前等待 · {serviceState(d)} ·{" "}
          {!clocks || clocks.pending_review || clocks.remaining_minutes == null
            ? "计时待核"
            : pausedForCustomer(d, clocks)
              ? "处理已暂停"
              : "按合同日历继续计时"}
          {wait?.note && " · " + wait.note}
        </p>
      )}
      {prior && <p>接班时登记的等待事项 · {prior.waiting_for}</p>}
      {previousVisit && (
        <p>接班约定回访 · {local(previousVisit)}{elapsed && " · 约定时间已过，请核实回访记录"}</p>
      )}
      {(visit || !previousVisit) && (
        <p>下次回访 · {visit ?? "待安排"}{visit && row.next_visit_status === "overdue" && " · 回访逾期"}</p>
      )}
      {prior && (
        <>
          <p>
            联系人 · {prior.contact} · 升级路径 {prior.escalation}
          </p>
          <p>
            已读工单第 {d.shift?.case_revision} 版 · 接管批次第 {prior.lot.revision} 版
          </p>
          <p>
            维护窗口 {local(prior.window_start)} 至 {local(prior.window_end)}
          </p>
          <p>
            首检 {local(prior.first_inspection)} · 观察至 {local(prior.observe_until)}
          </p>
        </>
      )}
      {pending && (
        <p role="status">
          {h.missing.join(" · ")}
          {d.proof_owner_id && " · 补证人 " + member(d.proof_owner_id)}
        </p>
      )}
      {acting && pending && (
        <>
          <details>
            <summary>指定补证人</summary>
            <ProjectForm
              busy={busy}
              fields={[
                {
                  key: "proof_owner_id",
                  label: "由谁补证",
                  required: true,
                  options: assignees.map((a) => [a.user_id, a.name]),
                },
                { key: "note", label: "缺少的凭据及回访安排", required: true },
              ]}
              submit="退回补证"
              send={(f) => save("events", { ...f, action: "return_shift" })}
            />
          </details>
          <button type="button" disabled={busy} onClick={() => void load()} className={secondaryClass}>
            核对本商机合同与签收批次
          </button>
          {error && <p role="alert">{error}</p>}
          {sources && (
            <>
              {contracts.length > 0 && (
                <ProjectForm
                  busy={busy}
                  fields={[
                    {
                      key: "agreement",
                      label: "关联登记合同",
                      options: contracts.map((c) => [
                        c.id + "/" + c.revision,
                        c.data.contract_ref + " · 第 " + c.revision + " 版",
                      ]),
                      required: true,
                    },
                  ]}
                  submit="核对合同并关联"
                  send={(f) =>
                    save("events", {
                      action: "link_contract",
                      contract_pin: pin(f.agreement),
                      note: "核对本项目登记合同",
                    })
                  }
                />
              )}
              {!d.contract ? (
                <p>请先登记本项目合同，再办理正式接管。</p>
              ) : !lots.length ? (
                <p>尚缺同一交付项已核签收、回退演练就绪及服务接管记录。请回到验收台账核对。</p>
              ) : userId === d.owner_id && props.persona === "service" ? (
                <>
                  <p>
                    请在项目来源上传批复。按北京时间写明“合同 {d.contract_ref} 同意维护 年-月-日 时:分
                    至 年-月-日 时:分”，另起一行注明“允许回退”或“禁止回退”。输入按本机时间。
                  </p>
                  <ProjectForm
                    busy={busy}
                    fields={[
                      {
                        key: "lot",
                        label: "签收及演练已核的批次",
                        required: true,
                        options: lots.map((l) => [
                          l.id + "/" + l.revision,
                          l.data.title + " · 第 " + l.revision + " 版",
                        ]),
                      },
                      {
                        key: "window_attachment_id",
                        label: "维护审批原件",
                        required: true,
                        options: (sources.board.receipt_files ?? []).map((a) => [
                          a.id,
                          a.filename + " · 第 " + a.version + " 版 · " + a.sha256.slice(0, 8),
                        ]),
                      },
                      {
                        key: "rollback_allowed",
                        label: "本人已核实回退权限",
                        required: true,
                        options: [
                          ["yes", "已有权限"],
                          ["no", "尚未获得"],
                        ],
                      },
                      ...schedule,
                      { key: "contact", label: "联系人", required: true },
                      { key: "waiting_for", label: "等待对象或无需等待", required: true },
                      { key: "escalation", label: "临时升级路径", required: true },
                    ]}
                    submit={"本人核对第 " + row.revision + " 版并接班"}
                    send={(f) =>
                      save("events", {
                        action: "accept_shift",
                        note: "接班人逐项核对",
                        readback: {
                          ...f,
                          contract: d.contract,
                          delivery_revision: d.delivery_revision,
                          lot: pin(f.lot),
                          rollback_allowed: f.rollback_allowed === "yes",
                          ...Object.fromEntries(
                            schedule.map((k) => [k.key, new Date(f[k.key]).toISOString()]),
                          ),
                        },
                      })
                    }
                  />
                </>
              ) : (
                <p>请由已分派的服务人员本人核对接班。</p>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
