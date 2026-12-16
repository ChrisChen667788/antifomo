"use client";
import { useCallback, useState, useEffect, useRef } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { sendJSON } from "@/lib/api/commercial-project";
import { secondaryClass, Notice } from "./ui";
import { useCommercialAction, useIdempotency, type AuthBoundary } from "./use-commercial-action";
type Candidate = {
  object_type: "account" | "opportunity";
  external_id: string;
  external_revision: number;
  name: string;
  owner: string;
  lot_id: string | null;
  difference: string;
  needs_ops: boolean;
  can_confirm: boolean;
  state: string;
  updated_at: string;
  snapshot: string;
  identifier_value?: string;
};
type Local = {
  id: string;
  name: string;
  owner: string;
  created_at: string;
  revision: number;
  identifier_value?: string;
};
type Report = {
  status: string;
  system?: string;
  items: Candidate[];
  last_checked?: string;
  local?: { account: Local; opportunity: Local; lots: string[] };
};
const labels: Record<string, string> = {
  candidate: "候选",
  occupied: "已关联其他对象",
  confirmed: "已核对",
  rejected: "已拒绝",
  recheck: "外部换版，需重核",
  same_name: "仅同名",
  similar: "名称相似",
  hierarchy: "主体层级不同",
  scheme: "标识类型不同",
  identifier_conflict: "统一标识冲突",
  lot_mismatch: "标包或客户不对应",
  exact: "标识相符",
};
const display = (s: string) => new Date(s).toLocaleString();
export function CrmMatch({
  path,
  token,
  operator,
  assignees,
  ...boundary
}: AuthBoundary & {
  path: string;
  token: string;
  operator: boolean;
  assignees: { user_id: string; name: string }[];
}) {
  const [report, setReport] = useState<Report | null>(null);
  const { busy, error, perform, setError } = useCommercialAction(boundary);
  const epoch = useRef(0);
  const idem = useIdempotency();
  const close = useCallback(() => {
    epoch.current++;
    setReport(null);
    setError("");
  }, [setError]);
  useEffect(() => {
    function hide() {
      if (document.hidden) close();
    }
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("offline", close);
    return () => {
      document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("offline", close);
    };
  }, [close]);
  useEffect(() => {
    if (report) {
      const id = setTimeout(close, 60000);
      return () => clearTimeout(id);
    }
  }, [report, close]);
  async function query() {
    close();
    const n = epoch.current;
    const result = await perform(() =>
      commercialRequest<Report>(path + "/crm-match/query", token, sendJSON({})),
    );
    if (result && epoch.current === n) setReport(result.value);
  }
  async function decide(row: Candidate, action: "confirm" | "reject") {
    const cmd = {
      action,
      external_id: row.external_id,
      object_type: row.object_type,
      snapshot: row.snapshot,
    };
    close();
    const n = epoch.current;
    const result = await perform(() =>
      commercialRequest(
        path + "/crm-match/decision",
        token,
        sendJSON({ ...cmd, idempotency_key: idem(cmd) }),
      ),
    );
    if (result && epoch.current === n) await query();
  }
  const local = report?.local;
  return (
    <section aria-label="客户与商机归属" className="grid gap-2 border-y py-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <button
          className={secondaryClass}
          disabled={busy}
          type="button"
          onClick={() => void query()}
        >
          核对 CRM
        </button>
        <span>只读候选。确认和拒绝仅保存在本地。</span>
        {(report || error) && (
          <button className={secondaryClass} type="button" onClick={close}>
            继续本地跟进
          </button>
        )}
      </div>
      <Notice error={error} />
      {report && (
        <>
          {report.last_checked && <p>上次核对 {display(report.last_checked)}</p>}
          {report.status !== "ready" ? (
            <p role="status">
              {report.status === "timeout" ? "查询超时，未使用旧候选" : "当前无可核对的授权数据"}
              ，可继续本地办理。
            </p>
          ) : (
            local && (
              <>
                {!report.items.length && <p>本轮无候选，请继续本地跟进。</p>}
                {(["account", "opportunity"] as const).map((type) => {
                  const a = local[type];
                  const items = report.items.filter((r) => r.object_type === type);
                  return (
                    <div className="grid gap-3 sm:grid-cols-2" key={type}>
                      <div className="break-words">
                        <strong>
                          本地{type === "account" ? "客户" : "商机"} · {a.name}
                        </strong>
                        <p>
                          编号 {a.id} · 第 {a.revision} 版
                        </p>
                        <p>
                          {type === "account"
                            ? "统一标识 " + (a.identifier_value ?? "待核")
                            : "标包 " + (local.lots.join("、") || "未分包")}
                        </p>
                        <p>
                          负责人 {assignees.find((m) => m.user_id === a.owner)?.name ?? "空间成员"}{" "}
                          · 建立 {display(a.created_at)}
                        </p>
                      </div>
                      <div className="grid gap-3">
                        {!items.length && <span>此项无候选</span>}
                        {items.map((row) => (
                          <article className="break-words" key={row.external_id}>
                            <strong>
                              {row.name} · {labels[row.state]}
                            </strong>
                            <p>
                              {report.system} 编号 {row.external_id} · 第 {row.external_revision} 版
                            </p>
                            <p>
                              {row.lot_id ? "标包 " + row.lot_id : (row.identifier_value ?? "")} ·
                              负责人 {row.owner}
                            </p>
                            <p>
                              更新 {display(row.updated_at)} · {labels[row.difference]}
                              {row.needs_ops && " · 转运营核对"}
                            </p>
                            <div className="flex gap-2">
                              {row.can_confirm && (!row.needs_ops || operator) && (
                                <button
                                  className={secondaryClass}
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void decide(row, "confirm")}
                                >
                                  确认本地关联
                                </button>
                              )}
                              {!["confirmed", "rejected"].includes(row.state) && (
                                <button
                                  className={secondaryClass}
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void decide(row, "reject")}
                                >
                                  拒绝此候选
                                </button>
                              )}
                            </div>
                          </article>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </>
            )
          )}
        </>
      )}
    </section>
  );
}
