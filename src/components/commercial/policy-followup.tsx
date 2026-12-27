"use client";
import { useState } from "react";
import type { EvidenceRef } from "@/lib/api/commercial-business";
import { commercialRequest } from "@/lib/api/commercial";
import { intelligenceApi } from "@/lib/api/intelligence";
import type { ProjectProps } from "./project-tools";
import { buttonClass, canReview, Field, fieldClass, Notice, secondaryClass } from "./ui";
import { useCommercialAction } from "./use-commercial-action";

const categories = {
  support: "政策支持额",
  intent: "意向金额",
  budget: "已核预算",
  forecast: "预计收入",
  won: "成交额",
} as const;
type Kind = keyof typeof categories;
const names = {
  pending: "待接收",
  active: "办理中",
  supplement: "待补证",
  completed: "已回访",
  abandoned: "已放弃",
};
type Document = { title: string; ref: EvidenceRef; intent: boolean; support: boolean };
type Chain = {
  items: { tracked: boolean; intent: { revision_id: string; buyer: string | null } }[];
};
export interface DueSummary {
  due: number;
  on_time: number;
  late: number;
  abandoned: number;
  supplement: number;
  pending: number;
}
export interface PolicyTicket {
  assignment_id: string;
  action_kind: string;
  owner_id: string;
  due_on: string;
  question: string;
  status: keyof typeof names;
  accepted_at?: string;
  intent?: { buyer: string; ref: EvidenceRef };
  budget_state: string;
  amounts: Record<Kind, { value: string; currency: string; source: EvidenceRef } | null>;
  events: {
    at: string;
    step: string;
    reason: string;
    reply?: EvidenceRef;
    budget_counter?: EvidenceRef;
  }[];
}
type Props = {
  props: ProjectProps;
  ticket?: PolicyTicket;
  busy: boolean;
  save: (data: object) => Promise<boolean>;
  item: {
    check_id: string;
    check_revision?: number;
    decision_revision: number;
    status: string;
    subject: string;
    revision_id?: string;
  };
};
const kinds = Object.keys(categories) as Kind[];

export function PolicyFollowup({ props, ticket, busy, save, item }: Props) {
  const action = useCommercialAction(props);
  const [owner, setOwner] = useState(ticket?.owner_id ?? "");
  const [kind, setKind] = useState("qualification");
  const [day, setDay] = useState("");
  const [note, setNote] = useState(
    ticket ? "" : "客户本期有采购计划吗？请确认采购人、预算归口及下一次沟通时间。",
  );
  const [docs, setDocs] = useState<Document[] | null>(null);
  const [pins, setPins] = useState<Record<string, string>>({});
  const [operation, setOperation] = useState("complete");
  const receiver = props.assignees.find((p) => p.user_id === owner);
  const closed = ["closed", "ineligible", "recheck"].includes(item.status);
  const pending = ticket?.status === "pending";
  const final = ticket && ["completed", "abandoned"].includes(ticket.status);
  const step = !ticket ? "assign" : closed ? "abandon" : pending ? "accept" : operation;
  const noteRequired = step !== "accept";
  const canAct =
    canReview(props.space.role) && !final && (!ticket ? !closed : ticket.owner_id === props.userId);
  const pick = (key: string) => docs?.find((d) => d.ref.span_id === pins[key]);
  async function load() {
    setPins({});
    setDocs(null);
    const result = await action.perform(() =>
      Promise.all([
        intelligenceApi.signals(props.token, props.space.space_id),
        commercialRequest<Chain>(
          "/api/commercial/spaces/" + props.space.space_id + "/radar-operations/intent-links",
          props.token,
        ),
      ]),
    );
    if (!result) return;
    const [signals, chain] = result.value;
    const tracked = new Set(
      chain.items
        .filter((x) => x.tracked && x.intent.buyer === item.subject)
        .map((x) => x.intent.revision_id),
    );
    setDocs(
      signals.flatMap((s) => {
        const support = s.revision_id === item.revision_id;
        const intent = tracked.has(s.revision_id);
        if (
          !support &&
          !intent &&
          (!["company", "procurement"].includes(s.kind) ||
            s.notice_kind === "intention" ||
            !s.spans.some((line) => line.text.includes(item.subject)))
        )
          return [];
        return s.spans
          .filter((line) => line.text.length <= 2000)
          .map((line) => ({
            title: s.title,
            support,
            intent,
            ref: {
              signal_id: s.id,
              revision_id: s.revision_id,
              span_id: line.id,
              quote: line.text,
            },
          }));
      }),
    );
  }
  function picker(key: string, label: string, filter: (doc: Document) => boolean) {
    return (
      <Field label={label} key={key}>
        <select
          className={fieldClass}
          value={pins[key] ?? ""}
          onChange={(e) => setPins({ ...pins, [key]: e.target.value })}
        >
          <option value="">未核实</option>
          {docs?.filter(filter).map((d) => (
            <option key={d.ref.span_id} value={d.ref.span_id}>
              {d.title} · {d.ref.quote.slice(0, 120)}
            </option>
          ))}
        </select>
      </Field>
    );
  }
  async function submit() {
    const intent = pick("notice");
    if (!owner || (!ticket && !day) || (noteRequired && !note.trim())) {
      action.setError("请核对接收人、回访日期和办理说明。");
      return;
    }
    if (step === "assign" && kind === "procurement" && !intent) {
      action.setError("请选取该主体已跟踪的采购意向。");
      return;
    }
    if (step === "complete" && !pick("reply")) {
      action.setError("请附客户回复原段后完成回访。");
      return;
    }
    const amounts = [];
    if (step !== "abandon" && step !== "accept") {
      for (const category of kinds) {
        const d = pick("amount-" + category);
        if (!d) continue;
        const hits = Array.from(d.ref.quote.matchAll(/(\d+(?:\.\d{1,2})?)\s*(万元|元)/g));
        if (hits.length !== 1) {
          action.setError(categories[category] + "请选择只含一笔金额的原段。");
          return;
        }
        const value = Number(hits[0][1]) * (hits[0][2] === "万元" ? 10000 : 1);
        if (!Number.isSafeInteger(Math.round(value * 100))) {
          action.setError("金额过大，请先核实。");
          return;
        }
        amounts.push({ kind: category, value: value.toFixed(2), currency: "CNY", source: d.ref });
      }
    }
    await save({
      check_id: item.check_id,
      check_revision: item.check_revision,
      owner_id: owner,
      expected_revision: item.decision_revision,
      step,
      disposition: step === "abandon" ? "archive" : "investigate",
      next_step: step === "accept" ? "销售已签收" : note.trim(),
      ...(step === "assign" ? { due_on: day, action_kind: kind } : {}),
      ...(step !== "abandon" && step !== "accept"
        ? {
            intent_ref: intent?.ref,
            reply: pick("reply")?.ref,
            budget_counter: step === "supplement" ? pick("counter")?.ref : undefined,
            amounts,
          }
        : {}),
    });
  }
  return (
    <section className="space-y-3 border-t border-slate-200 pt-3" aria-label="销售回访">
      <h4 className="font-semibold">销售回访 · {ticket ? names[ticket.status] : "待派发"}</h4>
      <Notice error={action.error} />
      {ticket && (
        <>
          <p>
            {receiver?.name ?? "已指定"} · {ticket.due_on} 前 · {ticket.question}
          </p>
          {ticket.accepted_at && (
            <p>已签收 · {new Date(ticket.accepted_at).toLocaleString("zh-CN")}</p>
          )}
          {ticket.intent && (
            <p>
              采购意向 · {ticket.intent.buyer} · {ticket.intent.ref.quote}
            </p>
          )}
          {ticket.events.map((e, index) => (
            <div key={index} className="text-sm">
              <p>{e.reason}</p>
              {e.reply && <blockquote>客户回复 · {e.reply.quote}</blockquote>}
              {e.budget_counter && <blockquote>预算反证 · {e.budget_counter.quote}</blockquote>}
            </div>
          ))}
        </>
      )}
      <dl className="grid gap-2 sm:grid-cols-2">
        {kinds.map((k) => {
          const row = ticket?.amounts[k];
          return (
            <div key={k}>
              <dt>{categories[k]}</dt>
              <dd>
                {row ? (
                  <details>
                    <summary>
                      {row.value} {row.currency}
                    </summary>
                    {row.source.quote}
                  </details>
                ) : k === "budget" && ticket?.budget_state === "needs_verification" ? (
                  "待补证"
                ) : (
                  "未核实"
                )}
              </dd>
            </div>
          );
        })}
      </dl>
      {closed && <p>资格或窗口已失效，请重新核对或停止跟进。</p>}
      {canAct && (
        <fieldset disabled={busy || action.busy} className="space-y-3">
          {!ticket && (
            <>
              <Field label="回访类型">
                <select
                  className={fieldClass}
                  value={kind}
                  onChange={(e) => {
                    setKind(e.target.value);
                    setPins({});
                  }}
                >
                  <option value="qualification">资格补件核实</option>
                  <option value="procurement">采购意向回访</option>
                </select>
              </Field>
              <Field label="销售接收人">
                <select
                  className={fieldClass}
                  value={owner}
                  onChange={(e) => setOwner(e.target.value)}
                >
                  <option value="">选择接收人</option>
                  {props.assignees.map((p) => (
                    <option key={p.user_id} value={p.user_id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="回访日">
                <input
                  className={fieldClass}
                  type="date"
                  value={day}
                  onChange={(e) => setDay(e.target.value)}
                />
              </Field>
            </>
          )}
          {ticket && !pending && !closed && (
            <Field label="回访结论">
              <select
                className={fieldClass}
                value={operation}
                onChange={(e) => {
                  setOperation(e.target.value);
                  setPins({});
                }}
              >
                <option value="complete">完成回访</option>
                <option value="supplement">待补证</option>
                <option value="abandon">明确放弃</option>
              </select>
            </Field>
          )}
          {noteRequired && (
            <Field label={ticket ? "办理说明" : "首访问题"}>
              <textarea
                className={fieldClass}
                value={note}
                maxLength={400}
                onChange={(e) => setNote(e.target.value)}
              />
            </Field>
          )}
          {noteRequired && step !== "abandon" && (
            <>
              <button type="button" className={secondaryClass} onClick={load}>
                选择意向、客户回复或金额原件
              </button>
              {docs && (
                <>
                  {(ticket || kind === "procurement") &&
                    !ticket?.intent &&
                    picker("notice", "已跟踪采购意向", (d) => d.intent)}
                  {ticket && picker("reply", "客户回复原段", (d) => !d.support && !d.intent)}
                  {step === "supplement" &&
                    picker("counter", "预算反证原段", (d) => !d.support && !d.intent)}
                  {kinds.map((k) =>
                    picker("amount-" + k, categories[k] + "原段", (d) =>
                      k === "support"
                        ? d.support
                        : k === "intent"
                          ? d.intent
                          : !d.intent && !d.support,
                    ),
                  )}
                </>
              )}
            </>
          )}
          {!ticket && (
            <p>
              派发预览 · {receiver?.name ?? "待选接收人"} · {day || "待选日期"} · {note}
            </p>
          )}
          <button type="button" className={buttonClass} onClick={submit}>
            {step === "assign"
              ? "派发销售回访"
              : step === "accept"
                ? "签收回访"
                : step === "abandon"
                  ? "停止跟进"
                  : "登记回访"}
          </button>
        </fieldset>
      )}
    </section>
  );
}
