"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { CommercialApiError } from "@/lib/api/commercial";
import { BatchSummary, migrationApi, MigrationRow } from "@/lib/api/commercial-migrations";
import { Playbook, projectApi, WorkAssignment } from "@/lib/api/commercial-project";
import { ProjectProps } from "./project-tools";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { buttonClass, canReview, Field, fieldClass, Notice, Panel, secondaryClass } from "./ui";
import { formatTime } from "./source-panels";
import { useWorkspaceNavigation, useWorkspaceUnsaved } from "./workspace-navigation";

const stateName: Record<string, string> = {
  open: "待办",
  completed: "已完成",
  done: "已完成",
  returned: "已退回",
};
function AssignmentEditor({
  row,
  verified,
  recheck,
  ...props
}: ProjectProps & { row: WorkAssignment; verified: boolean; recheck: (conflict?: boolean) => void }) {
  const isTarget = row.id === props.initialAssignmentId;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (isTarget && verified) heading.current?.focus();
  }, [isTarget, verified]);
  const canManage = canReview(props.space.role) && (
    !row.owner_id ||
    props.userId === row.owner_id ||
    props.userId === props.opportunity.owner_id ||
    props.space.role === "owner"
  );
  const [owner, setOwner] = useState(row.owner_id ?? "");
  const [title, setTitle] = useState(row.title);
  const [reason, setReason] = useState("");
  const due = row.due_at ? new Date(row.due_at) : null;
  const initialDate = due ? new Date(due.valueOf() - due.getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "";
  const [date, setDate] = useState(initialDate);
  useWorkspaceUnsaved(verified && (owner !== (row.owner_id ?? "") || title !== row.title || date !== initialDate || Boolean(reason)));
  const { busy, error, perform } = useCommercialAction(props);
  const idem = useIdempotency();
  async function change(action: string, fields: Record<string, unknown> = {}) {
    const data = { action, expected_revision: row.revision, reason: reason.trim(), ...fields };
    const res = await perform(async () => {
      try {
        return await projectApi.updateAssignment(props.token, row.id, {
          ...data,
          idempotency_key: idem({ id: row.id, ...data }),
        });
      } catch (failure) {
        if (failure instanceof CommercialApiError && [403, 404, 409, 410].includes(failure.status)) {
          recheck(true);
        }
        throw failure;
      }
    });
    if (res) recheck();
  }
  // Keep an unchanged editor's local draft mounted, but expose no stale fields during authorization.
  if (!verified) return null;
  return (
    <article className="border-b border-slate-200 py-3">
      <h3 ref={heading} tabIndex={-1} className="font-semibold">{row.title}</h3>
      <p>
        {stateName[row.status] ?? row.status} ·{" "}
        {props.assignees.find((m) => m.user_id === row.owner_id)?.name ?? (row.owner_id ? "已分派成员" : "待指派")} ·{" "}
        {formatTime(row.due_at)}
        {row.in_focus ? " · 已加入 Focus" : ""}
      </p>
      {row.weekly_decision && <p>周会决议 · {row.weekly_decision}</p>}
      <Notice error={error} />
      {canManage && (
        <details open={isTarget || undefined}>
          <summary>办理任务</summary>
          {row.status !== "completed" && (
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              <Field label="任务名称">
                <input
                  value={title}
                  className={fieldClass}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </Field>
              <Field label="任务负责人">
                <select
                  className={fieldClass}
                  value={owner}
                  onChange={(e) => setOwner(e.target.value)}
                >
                  <option value="">待指派</option>
                  {props.assignees.map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="任务期限">
                <input
                  type="datetime-local"
                  value={date}
                  className={fieldClass}
                  onChange={(e) => setDate(e.target.value)}
                />
              </Field>
              <Field label="变更理由">
                <input
                  value={reason}
                  className={fieldClass}
                  onChange={(e) => setReason(e.target.value)}
                />
              </Field>
            </div>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {row.status !== "completed" && (
              <>
                <button
                  disabled={busy || !title.trim()}
                  className={secondaryClass}
                  onClick={() =>
                    void change("edit", {
                      title: title.trim(),
                      owner_id: owner || null,
                      due_at: date ? new Date(date).toISOString() : null,
                    })
                  }
                >
                  保存修改
                </button>
                <button
                  disabled={busy}
                  className={secondaryClass}
                  onClick={() => void change("edit", { in_focus: !row.in_focus })}
                >
                  {row.in_focus ? "移出 Focus" : "加入 Focus"}
                </button>
              </>
            )}
            {!row.owner_id && row.status !== "completed" && (
              <button
                disabled={busy}
                className={secondaryClass}
                onClick={() => void change("claim")}
              >
                我来认领
              </button>
            )}
            {row.status === "open" && (
              <>
                <button
                  disabled={busy || !reason.trim()}
                  className={secondaryClass}
                  onClick={() => void change("return")}
                >
                  退回并说明
                </button>
                <button
                  disabled={busy}
                  className={buttonClass}
                  onClick={() => void change("complete")}
                >
                  完成任务
                </button>
              </>
            )}
            {row.status !== "open" && (
              <button
                disabled={busy}
                className={secondaryClass}
                onClick={() => void change("reopen")}
              >
                重开任务
              </button>
            )}
          </div>
        </details>
      )}
    </article>
  );
}
function ProjectAssignments({
  targetOnly,
  refresh,
  ...props
}: ProjectProps & { targetOnly: boolean; refresh: number }) {
  const { token, opportunity } = props;
  const { perform, error } = useCommercialAction(props);
  const [rows, setRows] = useState<WorkAssignment[]>([]);
  const [verified, setVerified] = useState(false);
  const [conflict, setConflict] = useState(false);
  const currentRead = useRef<symbol | null>(null);
  const reload = useCallback(async () => {
    const read = Symbol();
    currentRead.current = read;
    setVerified(false);
    if (document.hidden) return;
    const response = await perform(() => projectApi.assignments(token, opportunity.id));
    if (currentRead.current !== read || document.hidden) return;
    setRows(response?.value.items.filter((row) => row.opportunity_id === opportunity.id) ?? []);
    setVerified(Boolean(response));
  }, [perform, token, opportunity.id]);
  useEffect(() => {
    const revalidate = () => { void reload(); };
    revalidate();
    window.addEventListener("focus", revalidate);
    document.addEventListener("visibilitychange", revalidate);
    return () => {
      currentRead.current = null;
      window.removeEventListener("focus", revalidate);
      document.removeEventListener("visibilitychange", revalidate);
    };
  }, [reload, refresh]);
  const recheck = (changed = false) => {
    setConflict(changed);
    void reload();
  };
  const displayed = targetOnly ? rows.filter((row) => row.id === props.initialAssignmentId) : rows;
  return <>
    <Notice error={error} message={conflict ? "行动已变化或不可见，请核对当前记录。" : undefined} />
    {!verified && !error && <p role="status">正在读取分派记录…</p>}
    {displayed.map((row) => <AssignmentEditor key={row.id + ":" + row.revision} {...props}
      row={row} verified={verified} recheck={recheck} />)}
    {verified && !displayed.length && <p role="status">{targetOnly ? "当前商机中没有这项可见行动。" : "暂无已分派行动。"}</p>}
  </>;
}

export function ProjectPlaybook(props: ProjectProps) {
  const {modern,go}=useWorkspaceNavigation();
  const { space, token, opportunity: o } = props;
  const editable = canReview(space.role);
  const [plans, setPlans] = useState<Playbook[]>([]);
  const [writeRevision, setWriteRevision] = useState(0);
  const [assignmentRefresh, setAssignmentRefresh] = useState(0);
  const assignmentScope = JSON.stringify([space.space_id, token, o.id, props.userId, space.role, props.persona]);
  const targetOnly = Boolean(modern && props.initialAssignmentId);
  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [moreBatches, setMoreBatches] = useState(false);
  const [batch, setBatch] = useState("");
  const [sources, setSources] = useState<MigrationRow[]>([]);
  const [chosen, setChosen] = useState("");
  const [selectedVersion, setSelectedVersion] = useState(0);
  const [preview, setPreview] = useState<Playbook | null>(null);
  const [difference, setDifference] = useState<string[] | null>(null);
  const { busy, error, perform, message, setMessage } = useCommercialAction(props);
  const idem = useIdempotency();
  useEffect(() => {
    if (targetOnly) return;
    void perform(() =>
      Promise.all([
        projectApi.playbooks(token, o.id),
        migrationApi.batches(token, space.space_id),
      ]),
    ).then((res) => {
      if (res) {
        setPlans(res.value[0].items);
        setWriteRevision(res.value[0].current_revision ?? Math.max(0, ...res.value[0].items.map((p) => p.revision)));
        setBatches(res.value[1].items);
        setMoreBatches(res.value[1].items.length === 50);
      }
    });
  }, [perform, token, o.id, space.space_id, targetOnly]);
  const latest = Math.max(0, ...plans.map((x) => x.revision));
  const plan = plans.find((x) => x.revision === (selectedVersion || latest));
  async function loadBatch(id: string) {
    setBatch(id);
    setSources([]);
    setChosen("");
    setPreview(null);
    if (!id) return;
    const res = await perform(() => migrationApi.batch(token, id));
    if (res)
      setSources(
        res.value.items.filter((x) => x.status === "imported" && x.source_kind === "report"),
      );
  }
  async function loadMore() {
    const res = await perform(() => migrationApi.batches(token, space.space_id, batches.length));
    if (res) {
      setBatches([...batches, ...res.value.items]);
      setMoreBatches(res.value.items.length === 50);
    }
  }
  async function generate() {
    setPreview(null);
    const res = await perform(() => projectApi.preview(token, o.id, chosen));
    if (res) setPreview(res.value);
  }
  async function save() {
    const data = { expected_revision: writeRevision, migration_item_id: chosen };
    const res = await perform(() =>
      projectApi.savePlan(token, o.id, {
        ...data,
        idempotency_key: idem({ opportunity: o.id, ...data }),
      }),
    );
    if (res) {
      setPlans((prev) => [res.value, ...prev.filter((x) => x.id !== res.value.id)]);
      setWriteRevision(res.value.revision);
      setSelectedVersion(res.value.revision);
      setDifference(null);
      setPreview(null);
    }
  }
  async function compare() {
    if (!plan) return;
    const prev = plans
      .filter((p) => p.revision < plan.revision)
      .sort((a, b) => b.revision - a.revision)[0];
    if (!prev) return;
    const res = await perform(() => projectApi.compare(token, o.id, plan.revision, prev.revision));
    if (res) setDifference(res.value.changed_action_types);
  }
  async function assign(card: string) {
    if (!plan) return;
    const data = { playbook_id: plan.id, action_type: card };
    const res = await perform(() =>
      projectApi.assign(token, o.id, { ...data, idempotency_key: idem(data) }),
    );
    if (res) {
      setAssignmentRefresh((n) => n + 1);
      setMessage("已加入项目行动。");
    }
  }
  const assignments = <ProjectAssignments key={assignmentScope} {...props} targetOnly={targetOnly} refresh={assignmentRefresh} />;
  if (targetOnly) {
    return <Panel title="项目行动"><Notice error={error} message={message}/>
      {assignments}
      <button type="button" className="cu-text-action" onClick={()=>go({assignmentId:undefined})}>查看全部项目行动</button>
    </Panel>;
  }
  return (
    <div className="space-y-4">
      <Panel title="商机行动卡">
        <Notice error={error} message={message} />
        {editable && (
          <div className="space-y-3">
            <Field label="已迁入的报告批次">
              <select
                disabled={busy}
                className={fieldClass}
                value={batch}
                onChange={(e) => void loadBatch(e.target.value)}
              >
                <option value="">选择批次</option>
                {batches
                  .filter((b) => b.status === "applied")
                  .map((b) => (
                    <option key={b.id} value={b.id}>
                      {formatTime(b.created_at)} · {b.id.slice(0, 8)}
                    </option>
                  ))}
              </select>
            </Field>
            {moreBatches && (
              <button disabled={busy} className={secondaryClass} onClick={() => void loadMore()}>
                更多报告批次
              </button>
            )}
            {batch && (
              <Field label="可用报告">
                <select
                  className={fieldClass}
                  disabled={busy}
                  value={chosen}
                  onChange={(e) => {
                    setChosen(e.target.value);
                    setPreview(null);
                  }}
                >
                  <option value="">选择报告</option>
                  {sources.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.title}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            <button
              className={secondaryClass}
              disabled={busy || !chosen}
              onClick={() => void generate()}
            >
              预览行动卡
            </button>
            {preview && (
              <div>
                <p>
                  {preview.mode === "formal" ? "正式报告" : "待补证报告"} · {preview.cards.length}{" "}
                  项
                </p>
                {preview.cards.map((c) => (
                  <p key={c.action_type}>
                    {c.title} · {c.summary}
                  </p>
                ))}
                <button disabled={busy} className={buttonClass} onClick={() => void save()}>
                  保存项目行动版本
                </button>
              </div>
            )}
          </div>
        )}
        {plan && (
          <div className="mt-4 space-y-2">
            <Field label="查看已保存版本">
              <select
                className={fieldClass}
                value={plan.revision}
                onChange={(e) => {
                  setSelectedVersion(Number(e.target.value));
                  setDifference(null);
                }}
              >
                {plans.map((p) => (
                  <option key={p.id} value={p.revision}>
                    第 {p.revision} 版
                  </option>
                ))}
              </select>
            </Field>
            {plans.some((p) => p.revision < plan.revision) && (
              <button className={secondaryClass} disabled={busy} onClick={() => void compare()}>
                与上一可读版本比较
              </button>
            )}
            {difference && (
              <p>
                变更行动 ·{" "}
                {difference
                  .map((k) => plan.cards.find((c) => c.action_type === k)?.title ?? k)
                  .join("、") || "无差异"}
              </p>
            )}
            {plan.cards.map((c) => (
              <article className="border-t border-slate-200 py-3" key={c.action_type}>
                <h3 className="font-semibold">{c.title}</h3>
                <p>{c.summary}</p>
                <ul className="ml-5 list-disc">
                  {c.recommended_steps.map((s) => (
                    <li key={s}>{s}</li>
                  ))}
                </ul>
                <details>
                  <summary>报告摘录依据</summary>
                  {c.evidence.map((e) => (
                    <p key={e}>{e}</p>
                  ))}
                </details>
                {editable && (
                  <button
                    className={secondaryClass}
                    disabled={busy}
                    onClick={() => void assign(c.action_type)}
                  >
                    加入项目行动
                  </button>
                )}
              </article>
            ))}
          </div>
        )}
      </Panel>
      <Panel title="本项目行动">
        {assignments}
      </Panel>
    </div>
  );
}
