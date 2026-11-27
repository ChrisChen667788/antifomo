"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import type { ProjectProps } from "./project-tools";
import { EvidenceReader } from "./evidence-reader";
import {
  buttonClass,
  canReview,
  Field,
  fieldClass,
  Notice,
  secondaryClass,
} from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

type Advice = {
  id: string;
  revision: number;
  quote: string | null;
  can_adopt: boolean;
  data: {
    role: string;
    status: "pending" | "cancelled" | "adopted";
    action_title: string;
    max_steps: number;
    external_cost_fen: number;
    steps: { tool: "opportunity" | "role_clause"; status: string }[];
    reference: {
      signal_id: string;
      revision_id: string;
      span_id: string;
    } | null;
    assignment_id?: string;
    reason?: string;
    due_at?: string;
  };
};
const labels: Record<string, string> = {
  sales: "销售",
  sa: "售前",
  service: "服务",
  delivery: "交付",
  product: "商业化产品",
};
const states = {
  pending: "待本人决定",
  adopted: "已登记跟进",
  cancelled: "已取消",
};

export function AdviceRuns(props: ProjectProps) {
  const [open, setOpen] = useState(false);
  return (
    <details className="mt-4" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>岗位建议任务</summary>
      {open && (
        <AdviceForm
          key={[props.token, props.space.space_id, props.opportunity.id].join(
            "/",
          )}
          {...props}
        />
      )}
    </details>
  );
}

function AdviceForm(props: ProjectProps) {
  const { token, opportunity, space, persona } = props;
  const { perform, error, busy } = useCommercialAction(props);
  const [rows, setRows] = useState<Advice[] | null>(null);
  const [budget, setBudget] = useState("2");
  const [current, setCurrent] = useState("");
  const [reason, setReason] = useState("");
  const [due, setDue] = useState("");
  const sequence = useRef<symbol | null>(null);
  const newKey = useRef("");
  const decisionKey = useIdempotency();
  const base =
    "/api/commercial/opportunities/" +
    encodeURIComponent(opportunity.id) +
    "/advice-runs";
  const load = useCallback(async () => {
    const request = Symbol();
    sequence.current = request;
    setRows(null);
    const result = await perform(() =>
      commercialRequest<{ items: Advice[] }>(base, token),
    );
    if (sequence.current === request) setRows(result?.value.items ?? null);
  }, [base, token, perform]);
  useEffect(() => {
    let mounted = true;
    void Promise.resolve().then(() => {
      if (mounted) void load();
    });
    function refresh() {
      sequence.current = null;
      setRows(null);
      if (!document.hidden) void load();
    }
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      mounted = false;
      sequence.current = null;
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [load]);
  const row = rows?.find((x) => x.id === current) ?? rows?.[0];
  const clear = () => {
    setReason("");
    setDue("");
  };
  async function start() {
    if (!newKey.current) newKey.current = crypto.randomUUID();
    const result = await perform(() =>
      commercialRequest<Advice>(base, token, {
        method: "POST",
        body: JSON.stringify({
          role: persona,
          max_steps: Number(budget),
          idempotency_key: newKey.current,
        }),
      }),
    );
    if (result) {
      newKey.current = "";
      clear();
      setCurrent(result.value.id);
      await load();
    }
  }
  async function decide(action: "cancel" | "adopt") {
    if (!row) return;
    const body = {
      expected_revision: row.revision,
      action,
      reason,
      due_at: action === "adopt" && due ? due + ":00+08:00" : null,
    };
    const result = await perform(() =>
      commercialRequest<Advice>(base + "/" + row.id + "/decision", token, {
        method: "POST",
        body: JSON.stringify({
          ...body,
          idempotency_key: decisionKey({ id: row.id, ...body }),
        }),
      }),
    );
    if (result) {
      clear();
      await load();
    }
  }
  return (
    <section className="mt-3 space-y-3" aria-label="商机岗位建议">
      <p>当前岗位 · {labels[persona ?? ""] || "待确认"}</p>
      <Field label="允许的工具步数">
        <select
          className={fieldClass}
          value={budget}
          onChange={(e) => {
            setBudget(e.target.value);
            newKey.current = "";
          }}
        >
          <option value="1">1 步 · 读取本商机</option>
          <option value="2">2 步 · 读取商机并核对岗位条款</option>
        </select>
      </Field>
      <button
        className={buttonClass}
        disabled={busy || !canReview(space.role) || !labels[persona ?? ""]}
        onClick={start}
      >
        执行并预览建议
      </button>
      <Notice error={error} />
      {rows && rows.length > 0 && (
        <Field label="本人建议任务">
          <select
            className={fieldClass}
            value={row?.id ?? ""}
            onChange={(e) => {
              clear();
              setCurrent(e.target.value);
            }}
          >
            {rows.map((r, i) => (
              <option key={r.id} value={r.id}>
                {states[r.data.status]} · {r.data.max_steps} 步 · 记录{" "}
                {rows.length - i}
              </option>
            ))}
          </select>
        </Field>
      )}
      {row && (
        <article>
          <h4>{row.data.action_title}</h4>
          <p>
            {states[row.data.status]} · 本地执行 · 外部费用{" "}
            {row.data.external_cost_fen} 分
          </p>
          <ol>
            {row.data.steps.map((s) => (
              <li key={s.tool}>
                {s.tool === "opportunity" ? "读取当前商机" : "核对岗位相关条款"}{" "}
                · {s.status === "no_match" ? "无匹配条款" : "已执行"}
              </li>
            ))}
          </ol>
          {row.quote && row.data.reference && (
            <>
              <blockquote>{row.quote}</blockquote>
              <EvidenceReader
                {...props}
                spaceId={space.space_id}
                signalId={row.data.reference.signal_id}
                revisionId={row.data.reference.revision_id}
                spanId={row.data.reference.span_id}
                label="查阅建议所引段落"
                context="岗位建议"
              />
            </>
          )}
          {row.data.status === "pending" && (
            <>
              {!row.can_adopt && (
                <p>商机或原文尚待核实。可取消此任务，补齐依据后重新运行。</p>
              )}
              <Field label="处置理由">
                <input
                  className={fieldClass}
                  value={reason}
                  maxLength={400}
                  onChange={(e) => setReason(e.target.value)}
                />
              </Field>
              <Field label="本人跟进期限（北京时间）">
                <input
                  className={fieldClass}
                  type="datetime-local"
                  value={due}
                  onChange={(e) => setDue(e.target.value)}
                />
              </Field>
              <button
                className={buttonClass}
                disabled={busy || !reason.trim() || !due || !row.can_adopt}
                onClick={() => decide("adopt")}
              >
                本人采纳并登记跟进
              </button>
              <button
                className={secondaryClass}
                disabled={busy || !reason.trim()}
                onClick={() => decide("cancel")}
              >
                取消本次建议
              </button>
            </>
          )}
          {row.data.reason && <p>处置记录 · {row.data.reason}</p>}
          {row.data.due_at && (
            <p>
              跟进期限（北京时间） ·{" "}
              <time dateTime={row.data.due_at}>
                {new Date(row.data.due_at).toLocaleString("zh-CN", {
                  timeZone: "Asia/Shanghai",
                })}
              </time>
            </p>
          )}
          {row.data.assignment_id && (
            <p>商机跟进事项编号 · {row.data.assignment_id}</p>
          )}
        </article>
      )}
    </section>
  );
}
