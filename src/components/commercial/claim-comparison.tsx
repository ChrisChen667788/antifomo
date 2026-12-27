"use client";
import { useState } from "react";
import type { IntelligenceProps } from "./source-panels";
import { post } from "./r8-radar-ui";
import { canReview, fieldClass, Notice, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
type Project = {
  opportunity_id: string;
  project_number?: string;
  owner_name?: string;
  title: string;
  same_project: boolean;
  lots: { lot_id: string | null; eligible: boolean; changed: boolean }[];
};
type Candidate = {
  account_id: string;
  name: string;
  normalized: string;
  identifier?: string;
  match_reasons: string[];
  conflicts: string[];
  projects: Project[];
};
export type ClaimComparisonData = {
  buyer: string;
  identifier: string | null;
  project_number: string | null;
  match_candidates: Candidate[];
  lots: {
    lot_id: string | null;
    changed: boolean;
    revision: number;
    token: string;
    selection: {
      action: string;
      account_id: string;
      opportunity_id?: string;
    } | null;
  }[];
};
const labels: Record<string, string> = {
  identifier: "强标识冲突",
  branch: "总分公司关系待核",
  strong: "统一标识一致",
  source: "已关联同一信号",
  verified_alias: "别名已核实",
  legacy_alias: "旧别名待核",
  similar_name: "名称相近",
  exact_name: "名称相同",
  reuse: "已沿用客户",
  link: "已关联项目",
  verify: "已提交主体核实",
};
export function ClaimComparison({
  auth,
  data,
  path,
  refresh,
}: {
  auth: IntelligenceProps;
  data: ClaimComparisonData;
  path: string;
  refresh: () => Promise<void>;
}) {
  const [lot, select] = useState("");
  const scope = data.lots.find((l) => l.lot_id === lot) ?? data.lots[0];
  const action = useCommercialAction(auth);
  const idem = useIdempotency();
  const canWrite = canReview(auth.space.role);
  async function choose(row: Candidate, kind: string, project?: Project) {
    const payload = {
      action: kind,
      account_id: row.account_id,
      lot_id: scope.lot_id,
      expected_revision: scope.revision,
      token: scope.token,
      opportunity_id: project?.opportunity_id,
    };
    const result = await action.perform(() =>
      post(path + "/match", auth.token, {
        ...payload,
        idempotency_key: idem(payload),
      }),
    );
    if (result) await refresh();
  }
  if (!scope) return null;
  return (
    <details className="my-3 rounded border p-3">
      <summary className="cursor-pointer font-medium">
        认领前核对客户与项目
      </summary>
      <p>
        采购人 {data.buyer || "待核"} · 标识 {data.identifier || "待核"} · 项目{" "}
        {data.project_number || "编号待核"}
      </p>
      {data.lots.length > 1 && (
        <label>
          本次核对标包
          <select
            className={fieldClass}
            value={scope.lot_id ?? ""}
            onChange={(e) => select(e.target.value)}
          >
            {data.lots.map((l) => (
              <option key={l.lot_id} value={l.lot_id ?? ""}>
                {l.lot_id} 包{l.changed && " · 有变更"}
              </option>
            ))}
          </select>
        </label>
      )}
      {scope.changed && <p>本包有更正或终止公告，请先复核适用条件。</p>}
      {!data.match_candidates.length && (
        <p>未发现可复用客户。请在原文与商机中核对主体后登记。</p>
      )}
      {data.match_candidates.map((row) => (
        <section key={row.account_id} className="my-2 border-t py-2">
          <h4 className="font-medium">
            {row.name} · {row.match_reasons.map((k) => labels[k]).join("、")}
          </h4>
          <p>
            客户标识 {row.identifier ?? "待核"} · 归一化名称 {row.normalized}
          </p>
          {!!row.conflicts.length && (
            <p>
              {row.conflicts.map((k) => labels[k]).join(" · ")}
              ，暂不可直接绑定。
            </p>
          )}
          {scope.selection?.account_id === row.account_id && (
            <p role="status">{labels[scope.selection.action]}</p>
          )}
          {canWrite && (
            <div className="flex flex-wrap gap-2">
              <button
                className={secondaryClass}
                type="button"
                disabled={action.busy || !!row.conflicts.length}
                onClick={() => void choose(row, "reuse")}
              >
                沿用客户
              </button>
              <button
                className={secondaryClass}
                type="button"
                disabled={action.busy}
                onClick={() => void choose(row, "verify")}
              >
                核实主体
              </button>
            </div>
          )}
          {row.projects.map((project) => {
            const current = project.lots.find((p) => p.lot_id === scope.lot_id);
            return (
              <div
                key={project.opportunity_id}
                className="my-2 rounded border p-2"
              >
                <p>
                  {project.title} · {project.project_number ?? "项目号待核"} ·{" "}
                  {project.owner_name ?? "负责人待核"}
                </p>
                <p>
                  {!project.same_project
                    ? "项目编号或采购主体不一致"
                    : !current?.eligible
                      ? "另一个标包"
                      : current.changed
                        ? "本包有变更"
                        : "当前标包一致"}
                </p>
                {canWrite && (
                  <button
                    className={secondaryClass}
                    type="button"
                    disabled={
                      action.busy ||
                      !!row.conflicts.length ||
                      !current?.eligible
                    }
                    onClick={() => void choose(row, "link", project)}
                  >
                    关联项目
                  </button>
                )}
              </div>
            );
          })}
        </section>
      ))}
      <Notice error={action.error} />
    </details>
  );
}
