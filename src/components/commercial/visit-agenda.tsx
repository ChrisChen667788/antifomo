"use client";
import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import {
  projectPath,
  type MeetingData,
  type VisitRole,
} from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { useCommercialAction } from "./use-commercial-action";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { fieldClass, Notice, secondaryClass } from "./ui";
import styles from "./visit-agenda.module.css";

type Choice = {
  opportunity_id: string;
  opportunity_revision: number;
  account_id: string;
  account: string;
  project_number?: string;
  lots: string[];
  basis: string;
  plan_revision?: number;
  cards: { action_type: string; title: string; summary: string }[];
  questions: Record<VisitRole, string[]>;
};
type Brief = {
  input?: string;
  partner_id?: string;
  partner_action?: string;
  unknown?: string;
  decision?: string;
  constraint?: string;
};
type Sheet = {
  lot_id?: string;
  cards: string[];
  plan_revision: number;
  account_id: string;
  requires_sample: boolean;
  original_owner_id: string;
};
type Pin = { basis: string; lot_id: string | null; cards: string[] };

export function useVisitAgenda(
  project: ProjectProps,
  role: VisitRole,
  brief: Brief,
) {
  const [choice, setChoice] = useState<Choice | null>(null);
  const [lot, setLot] = useState("");
  const [cards, setCards] = useState<string[]>([]);
  const [preview, setPreview] = useState<Record<string, string> | null>(null);
  const action = useCommercialAction(project);
  useWorkspaceUnsaved(cards.length > 0 || !!lot);
  function clear() {
    setLot("");
    setCards([]);
    setPreview(null);
    setChoice(null);
    action.setError("");
  }
  const name = (id?: string) =>
    project.assignees.find((member) => member.user_id === id)?.name || "待指定";
  async function open() {
    clear();
    const result = await action.perform(() =>
      commercialRequest<Choice>(
        projectPath(project.opportunity.id) + "/meetings?agenda=true",
        project.token,
      ),
    );
    if (!result) return;
    const scope = result.value;
    if (
      scope.opportunity_id !== project.opportunity.id ||
      scope.opportunity_revision !== project.opportunity.revision ||
      scope.account_id !== project.opportunity.account_id
    ) {
      action.setError("客户或商机已变化，请刷新商机后重试。");
      return;
    }
    setChoice(scope);
  }
  function command(): Pin | null | undefined {
    if (!choice || !choice.cards.length) return undefined;
    if (!cards.length || (choice.lots.length && !lot)) {
      action.setError("请选择本次标包和至少一个议题，或切回手工填写。");
      return null;
    }
    if (!brief.partner_id || !brief.partner_action?.trim()) {
      action.setError("请在分工中指定另一岗协作人和交付结果。");
      return null;
    }
    return { basis: choice.basis, cards, lot_id: lot || null };
  }
  const fields = (
    <section className={styles.agenda} aria-label="六卡联访">
      <button
        type="button"
        className={secondaryClass}
        disabled={action.busy}
        onClick={choice ? clear : open}
      >
        {choice ? "切回手工填写" : "用六卡准备联访"}
      </button>
      <Notice error={action.error} />
      {choice && (
        <>
          <p>
            {choice.account} · 客户 {choice.account_id.slice(0, 8)} · 项目{" "}
            {choice.project_number || "编号待核"}
          </p>
          {!choice.cards.length ? (
            <p role="status">
              缺少可用的正式调研报告或六卡计划，请补调研输入。仍可手工记录首访。
            </p>
          ) : (
            <>
              {choice.lots.length > 0 ? (
                <label>
                  本次标包
                  <select
                    className={fieldClass}
                    value={lot}
                    onChange={(e) => {
                      setLot(e.target.value);
                      setPreview(null);
                    }}
                  >
                    <option value="">请先核对包号</option>
                    {choice.lots.map((id) => (
                      <option key={id}>{id}</option>
                    ))}
                  </select>
                </label>
              ) : (
                <p>原文未明确标包，仅记录商机级联访。</p>
              )}
              <p>选择本次议题 · 行动计划第 {choice.plan_revision} 版</p>
              <div className={styles.grid}>
                {choice.cards.map((c) => (
                  <label key={c.action_type}>
                    <input
                      type="checkbox"
                      checked={cards.includes(c.action_type)}
                      onChange={(e) => {
                        setCards(
                          e.target.checked
                            ? [...cards, c.action_type]
                            : cards.filter((t) => t !== c.action_type),
                        );
                        setPreview(null);
                      }}
                    />{" "}
                    {c.title}
                    <small className="block">{c.summary}</small>
                  </label>
                ))}
              </div>
              <button
                className={secondaryClass}
                type="button"
                disabled={!cards.length || !!(choice.lots.length && !lot)}
                onClick={(e) => {
                  const form = e.currentTarget.form;
                  if (form)
                    setPreview(
                      Object.fromEntries(
                        [...new FormData(form)].map(([k, v]) => [k, String(v)]),
                      ),
                    );
                }}
              >
                {preview ? "刷新本次预览" : "生成一页联访单"}
              </button>
              {preview && (
                <article className={styles.sheet} aria-label="本次联访单预览">
                  <h3>
                    {project.opportunity.title} ·{" "}
                    {lot ? "包号 " + lot : "未分包"}
                  </h3>
                  <p>
                    {choice.cards
                      .filter((c) => cards.includes(c.action_type))
                      .map((c) => c.title)
                      .join(" / ")}
                  </p>
                  <p>
                    决定　{brief.decision || "待明确"} · 前提　
                    {brief.constraint || "待确认"}
                  </p>
                  <div className={styles.grid}>
                    {(["sales", "sa"] as const).map((key) => (
                      <section key={key}>
                        <strong>
                          {key === "sales" ? "销售" : "售前"} ·{" "}
                          {name(
                            key === role ? preview.owner_id : brief.partner_id,
                          )}
                        </strong>
                        <ol>
                          {choice.questions[key].map((q) => (
                            <li key={q}>{q}</li>
                          ))}
                        </ol>
                        <p>
                          下一步　
                          {(key === role
                            ? preview.next_action
                            : brief.partner_action) || "待安排"}
                        </p>
                      </section>
                    ))}
                  </div>
                  <p>客户原话　{preview.customer_facts || "尚未记录"}</p>
                  <p>团队判断　{preview.unconfirmed || "尚无判断"}</p>
                  <p>未核事项　{brief.unknown || "待填写"}</p>
                  <p>输入样本　{brief.input || "缺少获准样本，暂停验证"}</p>
                  <p>
                    回复期限　{preview.due_at?.replace("T", " ") || "待约定"}
                    （北京时间）
                  </p>
                  <small>
                    预览不派工。修改下方记录后请刷新，以实际提交内容为准。
                  </small>
                </article>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
  return { fields, command, clear };
}
export function AgendaReceipt({
  data,
  project,
}: {
  data: MeetingData & { visit_sheet?: Sheet; brief?: Brief };
  project: ProjectProps;
}) {
  const sheet = data.visit_sheet;
  if (!sheet) return null;
  const person = (id?: string) =>
    project.assignees.find((m) => m.user_id === id)?.name || "成员待核";
  return (
    <article className={styles.sheet} aria-label="已保存联访单">
      <h4>
        客户 {sheet.account_id.slice(0, 8)} ·{" "}
        {sheet.lot_id ? "包号 " + sheet.lot_id : "商机级"} · 六卡第{" "}
        {sheet.plan_revision} 版
      </h4>
      <p>议题编号　{sheet.cards.join(" / ")}</p>
      <p>客户原话　{data.customer_facts}</p>
      <p>团队判断　{data.unconfirmed || "未记录"}</p>
      <p>
        前提　{data.brief?.constraint || "待确认"} · 未核事项　
        {data.brief?.unknown}
      </p>
      <p>
        {data.role === "sales" ? "销售" : "售前"} · {person(data.owner_id)}　
        {data.next_action}
      </p>
      <p>
        {data.role === "sales" ? "售前" : "销售"} ·{" "}
        {person(data.brief?.partner_id)}　{data.brief?.partner_action}
      </p>
      {sheet.requires_sample && <p>样本未核实，暂停验证。</p>}
      <p>
        跟进期限　
        {data.due_at &&
          new Date(data.due_at).toLocaleString("zh-CN", {
            timeZone: "Asia/Shanghai",
          })}
        （北京时间）
      </p>
      <p>未接手行动可退回原负责人 {person(sheet.original_owner_id)}。</p>
    </article>
  );
}
