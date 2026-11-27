"use client";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { CommercialApi, CommercialRun, CommercialSpace, Membership, SpaceRole } from "@/lib/api/commercial";
import { AuthBoundary, useCommercialAction } from "./use-commercial-action";
import { buttonClass, canEdit, Field, fieldClass, Notice, Panel, roleLabel, secondaryClass } from "./ui";

type Props = { api: CommercialApi; token: string; space: CommercialSpace } & AuthBoundary;
export function MembersPanel({ api, token, space, onExpired, onForbidden }: Props) {
  const [members, setMembers] = useState<Membership[]>([]);
  const [user, setUser] = useState("");
  const [role, setRole] = useState<Exclude<SpaceRole, "owner">>("viewer");
  const [confirmRemove, setConfirmRemove] = useState<string | null>(null);
  const action = useCommercialAction({ onExpired, onForbidden });
  const { perform } = action;
  const load = useCallback(async () => {
    const result = await perform(() => api.members(token, space.space_id));
    if (result) setMembers(result.value.members);
  }, [api, token, space.space_id, perform]);
  useEffect(() => {
    if (space.role === "owner") void perform(() => api.members(token, space.space_id)).then((result) => { if (result) setMembers(result.value.members); });
  }, [api, token, space.space_id, space.role, perform]);
  async function save(event: FormEvent) {
    event.preventDefault();
    const result = await perform(() => api.setMember(token, space.space_id, user.trim(), role));
    if (result) { setMembers((old) => [...old.filter((member) => member.user_id !== user.trim()), { user_id: user.trim(), role }]); setUser(""); action.setMessage("空间权限已更新。该成员下次请求即使用新权限。"); }
  }
  async function remove(userId: string) {
    const result = await perform(() => api.deleteMember(token, space.space_id, userId));
    if (result) { setMembers((old) => old.filter((member) => member.user_id !== userId)); setConfirmRemove(null); action.setMessage("已撤销该成员的空间权限。"); }
  }
  return <Panel title="空间成员" description="权限仅适用于当前空间，业务身份与授权角色分别管理。账号由管理员离线创建，此处不会创建新账号。">
    {space.role !== "owner" ? <p className="text-sm text-slate-600">仅空间负责人可查看和修改成员权限。</p> : <>
      <Notice error={action.error} message={action.message} />
      <button className={secondaryClass} disabled={action.busy} onClick={() => void load()}>刷新成员</button>
      <ul className="my-4 divide-y divide-slate-100">{members.map((member) => <li key={member.user_id} className="flex flex-wrap items-center justify-between gap-3 py-3"><div><p className="break-all font-mono text-xs text-slate-600">{member.user_id}</p><p className="text-sm font-medium">{roleLabel[member.role]}</p></div>{member.role !== "owner" && <div className="flex gap-2"><button className={secondaryClass} disabled={action.busy} onClick={() => { setUser(member.user_id); setRole(member.role as Exclude<SpaceRole, "owner">); }}>修改权限</button><button className={secondaryClass} disabled={action.busy} onClick={() => setConfirmRemove(member.user_id)}>撤销权限</button></div>}</li>)}</ul>
      {confirmRemove && <div role="alertdialog" aria-label="确认撤销空间权限" className="my-4 rounded-lg border border-amber-200 bg-amber-50 p-4"><p className="text-sm">撤销后，该成员将无法继续读取当前空间。现有账号及其他空间权限不受影响。</p><div className="mt-3 flex gap-2"><button className={buttonClass} disabled={action.busy} onClick={() => void remove(confirmRemove)}>确认撤销</button><button className={secondaryClass} onClick={() => setConfirmRemove(null)}>保留权限</button></div></div>}
      <form className="space-y-3 border-t border-slate-200 pt-4" onSubmit={save}><Field label="成员用户编号"><input required className={fieldClass} value={user} onChange={(e) => setUser(e.target.value)} placeholder="填写管理员提供的用户UUID" pattern="[0-9a-fA-F-]{36}" /></Field><Field label="空间权限"><select className={fieldClass} value={role} onChange={(e) => setRole(e.target.value as Exclude<SpaceRole, "owner">)}><option value="viewer">查看：读取当前空间资料</option><option value="reviewer">审阅：查看并处理审阅</option><option value="editor">编辑：编写草稿并提交审阅</option></select></Field><button className={buttonClass} disabled={action.busy} type="submit">保存成员权限</button></form>
    </>}
  </Panel>;
}

const runLabels: Record<string, string> = { queued: "等待处理", running: "运行中", succeeded: "已完成", failed: "失败", cancelled: "已取消", reconcile_required: "需要对账" };
export function RunsPanel({ api, token, space, onExpired, onForbidden }: Props) {
  const [runs, setRuns] = useState<CommercialRun[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [cancelId, setCancelId] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const action = useCommercialAction({ onExpired, onForbidden });
  const { perform } = action;
  const load = useCallback(async () => {
    const result = await perform(() => api.runs(token, space.space_id));
    if (result) { setRuns(result.value); setLoaded(true); }
  }, [api, token, space.space_id, perform]);
  useEffect(() => {
    void perform(() => api.runs(token, space.space_id)).then((result) => { if (result) { setRuns(result.value); setLoaded(true); } });
  }, [api, token, space.space_id, perform]);
  async function cancel(event: FormEvent) {
    event.preventDefault();
    if (!cancelId || !reason.trim()) return;
    const result = await perform(() => api.cancelRun(token, cancelId, reason.trim()));
    if (result) { setRuns((old) => old.map((run) => run.id === result.value.id ? result.value : run)); setCancelId(null); setReason(""); action.setMessage("已记录取消请求，请以服务器返回的运行状态为准。"); }
  }
  return <Panel title="运行状态" description="查看持久化的任务状态与额度；运行完成不等于客户验收。此页不启动未治理的旧任务，也不执行对外写入。">
    <button className={secondaryClass} disabled={action.busy} onClick={() => void load()}>刷新运行状态</button><Notice error={action.error} message={action.message} />
    {loaded && !runs.length && <p className="py-6 text-sm text-slate-500">当前空间暂无运行记录。</p>}
    <ul className="mt-4 space-y-3">{runs.map((run) => <li key={run.id} className="rounded-xl border border-slate-200 p-4"><div className="flex flex-wrap justify-between gap-2"><h3 className="font-medium">{run.workflow_key}</h3><span className="rounded-full bg-slate-100 px-3 py-1 text-xs">{runLabels[run.status] ?? run.status}</span></div><p className="mt-2 break-all text-xs text-slate-500">运行编号 {run.id} · 第 {run.revision} 版</p><p className="mt-2 text-sm text-slate-600">工具调用 {run.tool_calls_used} / {run.max_tool_calls} · 预算记账单位：已用 {run.spent_minor_units}，预留 {run.reserved_minor_units}，上限 {run.budget_minor_units}</p>{run.error_code && <p className="mt-2 text-sm text-amber-800">异常类型：{run.error_code}</p>}{canEdit(space.role) && ["queued", "running"].includes(run.status) && <button className={`${secondaryClass} mt-3`} disabled={action.busy} onClick={() => { setCancelId(run.id); setReason(""); }}>取消任务</button>}<details className="mt-3"><summary className="cursor-pointer text-sm text-slate-500">查看阶段与调用记录</summary><pre className="mt-2 max-h-60 overflow-auto rounded bg-slate-50 p-3 text-xs">{JSON.stringify({ stages: run.stages, tool_calls: run.tool_calls }, null, 2)}</pre></details></li>)}</ul>
    {cancelId && <form onSubmit={cancel} className="mt-4 space-y-3 rounded-lg border border-amber-200 bg-amber-50 p-4"><Field label="取消原因"><textarea required maxLength={1000} className={fieldClass} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><p className="text-xs text-slate-600">取消不能撤销已经发生的外部效果；不明确的结果应进入对账处理。</p><div className="flex gap-2"><button className={buttonClass} disabled={action.busy || !reason.trim()}>确认取消任务</button><button type="button" className={secondaryClass} onClick={() => setCancelId(null)}>继续保留</button></div></form>}
  </Panel>;
}
