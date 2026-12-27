"use client";
import { useState, useEffect, useLayoutEffect, useRef } from "react";
import { commercialRequest, type CommercialSpace } from "@/lib/api/commercial";
import { sendJSON } from "@/lib/api/commercial-project";
import type { IntelligenceSignal } from "@/lib/api/intelligence";
import asset from "./asset-workspace.module.css";
import { ProjectForm } from "./project-form";
import { type AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { Notice, secondaryClass, canEdit } from "./ui";
const roles = { sales: "销售", sa: "售前", delivery: "交付", service: "服务" };
type Copy = {
  copy_id: string;
  revision: number;
  status: string;
  title?: string;
  steps?: Record<string, string>;
  stop?: string;
  questions?: string[];
  expires_at?: string;
};
type Package = { items: Copy[]; uses: { receipt: string; task: string; status: string }[] };
export function MethodCopies(
  props: AuthBoundary & { space: CommercialSpace; token: string; signals: IntelligenceSignal[] },
) {
  const { space, token, signals } = props;
  const path = "/api/commercial/spaces/" + space.space_id + "/memories/methods";
  const action = useCommercialAction(props),
    idem = useIdempotency();
  const [data, set] = useState<Package>(),
    [reply, show] = useState("");
  const [selected, choose] = useState("");
  const options = signals.flatMap((s) =>
    s.spans.map((x) => ({
      signal_id: s.id,
      revision_id: s.revision_id,
      span_id: x.id,
      quote: x.text,
      title: s.title,
    })),
  );
  const original = options.find((x) => x.span_id === selected);
  const edit = canEdit(space.role);
  // Listen before the first read. Losing the view invalidates any response
  // still in flight, even if the user returns before the request resolves.
  const generation = useRef(0);
  useLayoutEffect(() => {
    const invalidate = () => { generation.current += 1; };
    const hide = () => {
      invalidate();
      set(undefined);
      show("");
      choose("");
    };
    const visibility = () => {
      if (document.hidden) hide();
    };
    window.addEventListener("blur", hide);
    window.addEventListener("pagehide", hide);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      invalidate();
      window.removeEventListener("blur", hide);
      window.removeEventListener("pagehide", hide);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [token, space.space_id, space.role]);
  useEffect(() => {
    if (!data && !reply) return;
    const clear = () => {
      set(undefined);
      show("");
    };
    const t = setTimeout(
      clear,
      Math.max(
        0,
        Math.min(
          Date.now() + 25000,
          ...(data?.items ?? []).map((x) => Date.parse(x.expires_at || "") || Infinity),
        ) - Date.now(),
      ),
    );
    return () => clearTimeout(t);
  }, [data, reply]);
  async function read() {
    const view = generation.current;
    set(undefined);
    show("");
    const result = await action.perform(() =>
      commercialRequest<Package>(path + (edit ? "?review=true" : ""), token),
    );
    if (result && view === generation.current && !document.hidden) set(result.value);
  }
  async function send(suffix: string, body: Record<string, unknown>) {
    const view = generation.current;
    show("");
    const result = await action.perform(() =>
      commercialRequest<{ step?: string; stop?: string }>(
        path + suffix,
        token,
        sendJSON({ ...body, idempotency_key: idem({ path, suffix, ...body }) }),
      ),
    );
    if (view !== generation.current || document.hidden) return false;
    if (!result) {
      set(undefined);
      return false;
    }
    await read();
    if (view !== generation.current || document.hidden) return false;
    show(
      result.value.step
        ? result.value.step + " · " + result.value.stop
        : suffix
          ? "已提交复核"
          : "已送接收方复核",
    );
    return true;
  }
  return (
    <details className={asset.methods}>
      <summary>跨团队方法 · 只传通用步骤</summary>
      <p>本团队编号 {space.space_id}。内部带教专用，不能作为项目证明。</p>
      <button className={secondaryClass} type="button" onClick={read} disabled={action.busy}>
        核对方法与引用
      </button>
      <Notice error={action.error} message={reply} />
      {space.role === "owner" && (
        <details>
          <summary>审阅材料并提供方法</summary>
          <label className={asset.methodSource}>
            在本团队核对原文
            <select className="cu-field" value={selected} onChange={(e) => choose(e.target.value)}>
              <option value="">请选择</option>
              {options.map((x) => (
                <option key={x.span_id} value={x.span_id}>
                  {x.title} · {x.quote.slice(0, 24)}
                </option>
              ))}
            </select>
          </label>
          {original && (
            <>
              <div className="grid gap-2 md:grid-cols-2">
                <blockquote>
                  <strong>{original.title}</strong>
                  <p>{original.quote}</p>
                </blockquote>
                <p>
                  移除原文、地址、识别信息和指令。仅传下选通用方法及失效日。请先核对原件授权和对方团队编号。
                </p>
              </div>
              <ProjectForm
                key={selected}
                fields={[
                  {
                    key: "channel",
                    label: "材料类型",
                    required: true,
                    options: [
                      ["web", "网页"],
                      ["upload", "上传件"],
                      ["digest", "订阅简报"],
                      ["transcript", "转录"],
                      ["skill", "技能文本（只读）"],
                    ],
                  },
                  {
                    key: "method",
                    label: "通用方法",
                    required: true,
                    options: [
                      ["visit", "首次接洽"],
                      ["validation", "可比验证"],
                      ["handover", "变更交接"],
                      ["service", "接班核查"],
                    ],
                  },
                  { key: "target", label: "接收团队编号", required: true },
                  { key: "expires_at", label: "授权到期", kind: "datetime-local", required: true },
                ]}
                busy={action.busy}
                submit="确认授权并送审脱敏方法"
                send={(f) =>
                  send("", {
                    ...f,
                    purpose: "approved_internal_training",
                    expires_at: new Date(f.expires_at).toISOString(),
                    evidence: {
                      signal_id: original.signal_id,
                      revision_id: original.revision_id,
                      span_id: selected,
                      quote: original.quote,
                    },
                  })
                }
              />
            </>
          )}
        </details>
      )}
      {data?.uses
        .filter((u) => u.status === "recheck")
        .map((x) => (
          <p key={x.receipt}>任务 {x.task} · 引用已停用，需重新核实</p>
        ))}
      {data?.items.map((x) => (
        <article key={x.copy_id + ":" + x.revision} className="my-3 space-y-2 border-t pt-3">
          {!x.steps ? (
            <p>方法已失效，原引用须重新复核。</p>
          ) : (
            <>
              <strong>
                {x.title} ·{" "}
                {x.status === "approve" ? "内部可用" : x.status === "return" ? "已退回" : "待独立复核"}
              </strong>
              {Object.entries(x.steps).map(([r, v]) => (
                <p key={r}>
                  {roles[r as keyof typeof roles]} · {v}
                </p>
              ))}
              <p>停止条件 · {x.stop}</p>
              {edit && x.status !== "approve" && (
                <ProjectForm
                  fields={(x.questions ?? []).map((q, i) => ({
                    label: q,
                    key: String(i),
                    required: true,
                    options: [
                      ["proceed", "按方法推进"],
                      ["hold", "停止并补证"],
                    ],
                  }))}
                  submit="确认两个情境"
                  busy={action.busy}
                  send={(f) =>
                    send("/" + x.copy_id + "/audit", {
                      expected_revision: x.revision,
                      outcome: "approve",
                      answers: [f[0], f[1]],
                    })
                  }
                />
              )}
              {edit && x.status !== "return" && (
                <button
                  type="button"
                  disabled={action.busy}
                  className={secondaryClass}
                  onClick={() =>
                    send("/" + x.copy_id + "/audit", { expected_revision: x.revision, outcome: "return" })
                  }
                >
                  退回补反例
                </button>
              )}
              {x.status === "approve" && (
                <ProjectForm
                  fields={[
                    { key: "task", label: "任务编号", required: true },
                    { key: "role", label: "当前岗位", required: true, options: Object.entries(roles) },
                  ]}
                  submit="核权后引用本岗步骤"
                  busy={action.busy}
                  send={(f) =>
                    send("/use", { ...f, action: "apply", copy_id: x.copy_id, revision: x.revision })
                  }
                />
              )}
            </>
          )}
        </article>
      ))}
    </details>
  );
}
