"use client";

import { ProjectControl, type Control } from "./connector-project-control";
import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { businessApi } from "@/lib/api/commercial-business";
import { type AuthBoundary, useCommercialAction } from "./use-commercial-action";
import { secondaryClass, fieldClass, Notice } from "./ui";

const modes: Record<string, string> = {
  lexical: "关键词",
  vector: "向量",
  hybrid: "混合",
  hybrid_degraded: "混合已降级",
  empty_vector: "空向量",
};
const outcomes: Record<string, string> = {
  timeout: "超时",
  wrong_cube: "返回库不符",
  permission_changed: "许可变化",
  no_registered_result: "无已登记命中",
  empty_vector: "空向量",
  hybrid_degraded: "混合已降级",
  transport_error: "请求失败",
  invalid_receipt: "无效回执",
};
type Report = {
  last_registered_at?: string | null;
  control?: Control;
  latest: {
    at: string;
    operation: string;
    actual_mode: string;
    ms: number;
    fallback_reason: string | null;
    request_id: string;
  } | null;
  explicit: number;
  transport_ok: number;
  registered: number;
  assessed: number;
  top_correct: number;
  fallback: number;
  timeouts: number;
  confirmed_tasks: number;
  valid_writes: number;
  local_total: number;
  pending: Record<string, number>;
  window: number;
};

export function ConnectorDiagnostics({
  base,
  token,
  provider,
  spaceId,
  ...boundary
}: AuthBoundary & { base: string; token: string; provider: string; spaceId: string }) {
  const { perform, busy, error } = useCommercialAction(boundary);
  const [projects, setProjects] = useState<{ id: string; title: string }[] | null>(null);
  const [project, setProject] = useState("");
  const [report, setReport] = useState<Report | null>(null);
  async function load() {
    setReport(null);
    const query = new URLSearchParams({ provider });
    if (project) query.append("project_id", project);
    const data = await perform(() =>
      commercialRequest<Report>(base + "/diagnostics?" + query.toString(), token),
    );
    if (data) setReport(data.value);
  }
  const last = report?.latest;
  const counts = report?.pending ?? {};
  return (
    <section aria-label="连接器诊断" className="space-y-2 border-y py-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <strong>调用诊断</strong>
        {projects ? (
          <select
            className={fieldClass}
            aria-label="诊断项目"
            value={project}
            disabled={busy}
            onChange={(e) => {
              setProject(e.target.value);
              setReport(null);
            }}
          >
            <option value="">未关联项目</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        ) : (
          <button
            type="button"
            className={secondaryClass}
            disabled={busy}
            onClick={async () => {
              const data = await perform(() => businessApi.opportunities(token, spaceId));
              if (data) setProjects(data.value.map(({ id, title }) => ({ id, title })));
            }}
          >
            选择项目
          </button>
        )}
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => void load()}
        >
          刷新诊断
        </button>
      </div>
      <p>仅查本地回执。未选项目时只看未关联项目的记录。</p>
      <Notice error={error} message="" />
      {report && (
        <>
          {last ? (
            <p>
              最近{last.operation === "write" ? "写入" : "检索"} ·{" "}
              {new Date(last.at).toLocaleString()} · {last.ms} 毫秒 · 实际模式{" "}
              {modes[last.actual_mode] ?? "未知"}
              {last.fallback_reason && " · " + (outcomes[last.fallback_reason] ?? "待核")}
            </p>
          ) : (
            <p>暂无外查或写入回执，本地经验可独立使用。</p>
          )}
          <p>
            最近 {report.window} 条外部回执 · 显式检索 {report.explicit} 次 · 请求成功{" "}
            {report.transport_ok} 次 · 登记命中 {report.registered} 次 · 超时 {report.timeouts} 次 ·
            回退 {report.fallback} 次 · 有效写入 {report.valid_writes} 次
          </p>
          <p>
            首项正确 {report.assessed ? report.top_correct + " / " + report.assessed : "未评审"} ·
            累计本地检索 {report.local_total} 次 · 该渠道经验已确认采用 {report.confirmed_tasks}{" "}
            项任务
          </p>
          <p>
            在途或待核写入 {(counts.dispatching ?? 0) + (counts.unknown ?? 0)} · 待删除或核销{" "}
            {(counts.delete_pending ?? 0) + (counts.deleting ?? 0) + (counts.delete_unknown ?? 0)}
          </p>
          {provider==="memos" && project && <>
            {report.control?.deployment ? <p>
              部署配置 {report.control.deployment.profile.slice(0,10)} · 处理许可 {report.control.deployment.processing?"已取得":"未取得"}
              {" · "}主动发布 {report.control.deployment.publish?"逐条核权":"关闭"}（{report.control.deployment.add_mode??"兼容模式"}）
              {" · "}查找 {report.control.deployment.search?"按需核权":"关闭"}（{report.control.deployment.search_mode??"兼容模式"}）
            </p> : <p>此项目未启用独立绑定，使用本地经验。</p>}
            <p>本窗口最后一次已登记命中 {report.last_registered_at?new Date(report.last_registered_at).toLocaleString():"暂无"} · 核销时须同时核实图、向量与保留对照。</p>
          </>}
          {report.control && project && (
            <ProjectControl
              base={base}
              token={token}
              provider={provider}
              project={project}
              title={projects?.find((p) => p.id === project)?.title ?? "当前项目"}
              state={report.control}
              refresh={load}
              {...boundary}
            />
          )}
          {last && <small className="break-all">请求号 {last.request_id}</small>}
        </>
      )}
    </section>
  );
}
