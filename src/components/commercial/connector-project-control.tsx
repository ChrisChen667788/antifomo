"use client";
import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { sendJSON } from "@/lib/api/commercial-project";
import { type AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { fieldClass, secondaryClass, Notice } from "./ui";

interface Receipt {
  memory_id: string;
  operation: string;
  status: string;
  current_binding: boolean;
  checks: null | { graph: boolean; vector: boolean; control: boolean };
}
export interface Control {
  deployment?: { processing: boolean; publish: boolean; search: boolean; profile:string;
    add_mode?: string; search_mode?: string } | null;
  revision: number;
  permit_revision: number;
  stopped: boolean;
  binding_hash: string | null;
  binding_changed: boolean;
  can_resume: boolean;
  receipts: Receipt[];
}

const statuses: Record<string, string> = {
  deleted: "已核销删除",
  cancelled: "已核销未写入",
  dispatching: "写入在途",
  deleting: "删除在途",
  delete_pending: "待删除",
  delete_unknown: "删除待核",
  unknown: "写入待核",
};
export function ProjectControl({
  base,
  token,
  provider,
  project,
  title,
  state,
  refresh,
  ...boundary
}: AuthBoundary & {
  base: string;
  token: string;
  provider: string;
  project: string;
  title: string;
  state: Control;
  refresh: () => Promise<void>;
}) {
  const { perform, busy, error } = useCommercialAction(boundary);
  const idem = useIdempotency();
  const [confirm, setConfirm] = useState(false);
  const pending = state.receipts.filter((r) => !["deleted", "cancelled"].includes(r.status));
  const action = state.stopped ? "resume" : "stop";
  const verb = state.stopped ? "恢复项目增强" : "停用项目增强";
  async function change() {
    const payload = {
      project_id: project,
      action,
      binding_hash: state.binding_hash,
      permit_revision: state.permit_revision,
      expected_revision: state.revision,
    };
    const data = await perform(() =>
      commercialRequest(
        base + "/" + provider + "/project-control",
        token,
        sendJSON({ ...payload, idempotency_key: idem(payload) }),
      ),
    );
    setConfirm(false);
    if (data) await refresh();
  }
  async function reconcile(item: Receipt, values: FormData) {
    const ids = String(values.get("ids") ?? "")
      .trim()
      .split(/[\s,，]+/)
      .filter(Boolean);
    const body = {
      reconciliation_ref: String(values.get("proof") ?? "").trim(),
      confirmed_absent: !ids.length,
      ...(ids.length ? { remote_ids: ids } : {}),
    };
    const data = await perform(() =>
      commercialRequest(
        base.replace(/\/connectors$/, "") +
          "/memories/" +
          encodeURIComponent(item.memory_id) +
          "/reconcile?project_id=" +
          encodeURIComponent(project),
        token,
        sendJSON(body),
      ),
    );
    if (data) await refresh();
  }
  return (
    <div className="grid gap-2">
      <p>
        <strong>{title}</strong> ·{" "}
        {state.stopped
          ? "增强已停用，已回本地"
          : !state.binding_hash
            ? "未配置项目绑定，使用本地经验"
            : state.binding_changed
              ? "绑定已变更，使用本地经验"
              : "按组织许可与来源权限执行"}{" "}
        · 许可第 {state.permit_revision} 版 · 待处理 {pending.length} 项
      </p>
      {state.stopped && !state.can_resume && <p>恢复前请先取得新版许可并刷新诊断。</p>}
      {state.binding_hash &&
        (confirm ? (
          <div className="grid gap-2">
            <p>
              仅变更“{title}”的 {provider} 调用。保留 {pending.length}{" "}
              项未决回执，不自动重发或删除历史副本。
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={busy}
                className={secondaryClass}
                onClick={() => void change()}
              >
                确认{verb}
              </button>
              <button
                type="button"
                disabled={busy}
                className={secondaryClass}
                onClick={() => setConfirm(false)}
              >
                取消
              </button>
            </div>
          </div>
        ) : (
          <button
            type="button"
            disabled={busy || (state.stopped && !state.can_resume)}
            onClick={() => setConfirm(true)}
            className={secondaryClass}
          >
            {verb}
          </button>
        ))}
      <Notice error={error} message="" />
      {state.receipts.map((item) => {
        const check = item.checks;
        const unknown = item.status === "unknown";
        const review = unknown || item.status === "delete_unknown";
        const ready = !check || (check.control && check.graph && check.vector);
        return (
          <details key={item.memory_id} className="border-t py-2">
            <summary className="cursor-pointer">
              {statuses[item.status] ?? "需核查"} · 操作摘要 {item.operation.slice(0, 12)}
              {!item.current_binding && " · 非当前绑定"}
            </summary>
            <p className="break-all">本地编号 {item.memory_id}</p>
            {check && (
              <p>
                图存储{check.graph ? "已核缺失" : "待核"} · 向量存储
                {check.vector ? "已核缺失" : "待核"} · 独立对照{check.control ? "完好" : "待核"}
              </p>
            )}
            {review && (
              <form
                className="grid gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  void reconcile(item, new FormData(e.currentTarget));
                }}
              >
                <p>仅向本地核对服务器已登记的凭据，不重新调用提供方。</p>
                <label>
                  核验凭据编号
                  <input name="proof" maxLength={120} className={fieldClass} required />
                </label>
                {unknown && (
                  <label>
                    已核实的远端编号，多个用逗号分隔。核验未写入时留空。
                    <input name="ids" required={!ready} className={fieldClass} />
                  </label>
                )}
                <button className={secondaryClass} disabled={busy || (!unknown && !ready)}>
                  按原操作核销
                </button>
              </form>
            )}
          </details>
        );
      })}
    </div>
  );
}
