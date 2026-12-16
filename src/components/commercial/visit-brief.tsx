"use client";
import { useState } from "react";
import type { MeetingData } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { Field, fieldClass } from "./ui";
import { useWorkspaceUnsaved } from "./workspace-navigation";

const checks = {
  input: "先补一笔获准使用的样本。输入缺失时暂停验证。",
  approval: "核对审批接收人、提交时间和排队时长，先不要追加算力。",
  capacity: "对齐高峰窗口、实际并发和计时口径，再安排复现。",
  local_only: "仅在授权现场复现，先确认操作人和数据可用范围。",
  other: "约定下一次由谁接收什么结果。",
};
type Brief = {
  decision: string;
  unknown: string;
  verifier_id: string;
  rejected?: string;
  input?: string;
  receiver?: string;
  constraint?: string;
  bottleneck?: keyof typeof checks;
  partner_id?: string;
  partner_action?: string;
};
type VisitData = MeetingData & {
  brief?: Brief;
  verify_next?: string;
  assignment_id?: string;
  partner_assignment_id?: string;
};
type Members = ProjectProps["assignees"];
const captions = {
  decision: "本次要促成什么决定",
  unknown: "最缺哪条信息",
  verifier_id: "谁来核实",
  rejected: "已否定的假设",
  input: "这笔操作从什么输入开始",
  receiver: "谁接收处理结果",
  constraint: "会改变方案的限制",
  partner_id: "联访协作人",
  partner_action: "另一岗要交付的结果",
};

export function useVisitBrief(members: Members) {
  const [form, set] = useState<Partial<Brief>>({});
  const [error, warn] = useState("");
  const started = Object.values(form).some((value) => value?.trim());
  useWorkspaceUnsaved(started);
  function edit(key: keyof Brief, value: string) {
    set({ ...form, [key]: value });
    warn("");
  }
  function command(owner: string): { brief?: Brief } | null {
    if (!started) return {};
    const clean = Object.fromEntries(
      Object.entries(form)
        .filter(([, v]) => v.trim())
        .map(([k, v]) => [k, v.trim()]),
    ) as Partial<Brief>;
    const { decision, unknown, verifier_id, partner_id, partner_action } = clean;
    if (!decision || !unknown || !verifier_id) {
      warn("请同时填写决定、待核信息和核实人，或清空联访单。");
      return null;
    }
    if (!!partner_id !== !!partner_action) {
      warn("请同时填写联访协作人和另一岗要交付的结果。");
      return null;
    }
    if (partner_id === owner) {
      warn("联访协作人须与主行动负责人不同。");
      return null;
    }
    if (
      !members.some((m) => m.user_id === verifier_id) ||
      (partner_id && !members.some((m) => m.user_id === partner_id))
    ) {
      warn("成员名单已变化，请重新确认核实人和协作人。");
      return null;
    }
    return { brief: { ...clean, decision, unknown, verifier_id } };
  }

  function text(key: Exclude<keyof typeof captions, "verifier_id" | "partner_id">, limit = 500) {
    return (
      <Field label={captions[key]}>
        <input
          className={fieldClass}
          value={form[key] ?? ""}
          maxLength={limit}
          onChange={(e) => edit(key, e.target.value)}
        />
      </Field>
    );
  }
  function member(key: "verifier_id" | "partner_id") {
    return (
      <Field label={captions[key]}>
        <select
          className={fieldClass}
          value={form[key] ?? ""}
          onChange={(e) => edit(key, e.target.value)}
        >
          <option value="">请选择</option>
          {members.map((m) => (
            <option key={m.user_id} value={m.user_id}>
              {m.name}
            </option>
          ))}
        </select>
      </Field>
    );
  }
  function reset() {
    set({});
    warn("");
  }
  const fields = (
    <section aria-label="首访与联访分工" className="col-span-full space-y-2">
      <h3 className="font-semibold">会前先明确分工</h3>
      <p className="text-sm">若使用联访单，先填齐这三项。核实人不自动接收派工。</p>
      <div className="grid gap-2 lg:grid-cols-3">
        {text("decision")}
        {text("unknown")}
        {member("verifier_id")}
      </div>
      <details className="space-y-2">
        <summary>还原一笔操作，安排另一岗跟进</summary>
        <div className="grid gap-2 sm:grid-cols-2">
          {text("input")}
          {text("receiver", 240)}
          <Field label="卡在哪一步">
            <select
              value={form.bottleneck ?? ""}
              className={fieldClass}
              onChange={(e) => edit("bottleneck", e.target.value)}
            >
              <option value="">尚待确认</option>
              <option value="input">缺少输入</option>
              <option value="approval">等待审批</option>
              <option value="capacity">峰值容量</option>
              <option value="local_only">仅限现场处理</option>
              <option value="other">其他</option>
            </select>
          </Field>
          {form.bottleneck && <p role="status">{checks[form.bottleneck]}</p>}
          {text("rejected", 1000)}
          <details>
            <summary>峰值、部署或回写条件会改变方案</summary>
            {text("constraint")}
          </details>
          {member("partner_id")}
          {text("partner_action", 400)}
        </div>
        <p>另一岗有独立行动编号，沿用本次跟进期限。内部承接不代表客户已确认。</p>
      </details>
      {started && (
        <button type="button" className="underline" onClick={reset}>
          清空联访单
        </button>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  );
  return { fields, command, reset, values: form };
}

export function VisitReceipt({ data, members }: { data: VisitData; members: Members }) {
  const b = data.brief;
  if (!b && !data.assignment_id) return null;
  const name = (id: string) => members.find((m) => m.user_id === id)?.name ?? "空间成员";
  return (
    <section className="my-2 space-y-1 break-words text-sm" aria-label="本次行动回执">
      {data.assignment_id && <p>主行动编号　{data.assignment_id}</p>}
      {b && (
        <>
          <p>要促成的决定　{b.decision}</p>
          <p>
            待核信息　{b.unknown} · {name(b.verifier_id)}负责核实
          </p>
          {b.rejected && <p>已否定　{b.rejected}</p>}
          {b.input && <p>输入　{b.input}</p>}
          {b.receiver && <p>处理结果接收人　{b.receiver}</p>}
          {b.constraint && <p>限制　{b.constraint}</p>}
          {data.verify_next && <p>核实建议　{data.verify_next}</p>}
          {b.partner_id && (
            <p>
              联访行动　{name(b.partner_id)} · {b.partner_action} ·{" "}
              {data.partner_assignment_id || "等待派工回执"}
            </p>
          )}
        </>
      )}
    </section>
  );
}
