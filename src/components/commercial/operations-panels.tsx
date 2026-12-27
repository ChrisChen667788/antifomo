"use client";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  CommercialApi,
  CommercialRun,
  CommercialSpace,
  Membership,
  SpaceRole,
} from "@/lib/api/commercial";
import { AuthBoundary, useCommercialAction } from "./use-commercial-action";
import { CommercialIcon } from "./icons";
import { AdminReadState, AdminEmpty, focusAdminPart } from "./admin-sections";
import styles from "./operations-panels.module.css";
import { AppIcon } from "@/components/ui/app-icon";
import {
  buttonClass,
  canEdit,
  Field,
  fieldClass,
  Notice,
  Panel,
  roleLabel,
  secondaryClass,
} from "./ui";

type Props = {
  api: CommercialApi;
  token: string;
  space: CommercialSpace;
} & AuthBoundary;
export function MembersPanel(props: Props) {
  return (
    <MemberAccess
      key={props.space.space_id + "/" + props.space.role}
      {...props}
    />
  );
}
const accessNames: Record<SpaceRole, string> = {
  owner: "空间负责人",
  editor: "编辑成员",
  reviewer: "审阅成员",
  viewer: "查看成员",
};
function MemberNumber({ id, name }: { id: string; name: string }) {
  const [open, expand] = useState(false);
  const [feedback, announce] = useState("");
  const toggle = useRef<HTMLButtonElement>(null);
  const code = useRef<HTMLElement>(null);
  const attempt = useRef(0);
  function change(next: boolean) {
    attempt.current++;
    expand(next);
    announce("");
    if (!next) toggle.current?.focus();
  }
  async function copy() {
    const request = ++attempt.current;
    try {
      await navigator.clipboard.writeText(id);
      if (request === attempt.current) announce("编号已复制");
    } catch {
      if (request !== attempt.current || !code.current) return;
      if (document.activeElement === code.current.nextElementSibling) {
        const selection = window.getSelection();
        selection?.selectAllChildren?.(code.current);
      }
      announce("无法自动复制，请选取完整编号后复制。");
    }
  }
  return (
    <div
      className={styles.identifier}
      data-open={open}
      onKeyDown={(event) => {
        if (open && event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          change(false);
        }
      }}
    >
      <button
        type="button"
        ref={toggle}
        className={styles.toggle}
        aria-expanded={open}
        aria-label={(open ? "收起编号" : "查看完整编号") + " · " + name}
        onClick={() => change(!open)}
      >
        {open ? "收起编号" : "编号"}
        {!open && <code>{id}</code>}
        <CommercialIcon name="chevron" size={13} />
      </button>
      {open && (
        <>
          <code ref={code} tabIndex={0}>
            {id}
          </code>
          <button
            type="button"
            className={styles.copy}
            onClick={() => void copy()}
          >
            <CommercialIcon name="copy" size={14} />
            复制编号
          </button>
          <span role="status">{feedback}</span>
        </>
      )}
    </div>
  );
}
function MemberAccess({ api, token, space, onExpired, onForbidden }: Props) {
  const query = useRef<HTMLInputElement>(null);
  const roster = useRef<HTMLUListElement>(null);
  function resetFilter() {
    find("");
    narrow("all");
    query.current?.focus();
  }
  function restoreEntry() {
    requestAnimationFrame(() => {
      const el = entry.current;
      (el?.isConnected && !el.disabled ? el : query.current)?.focus();
    });
  }
  const [search, find] = useState("");
  const [filter, narrow] = useState<SpaceRole | "all">("all");
  const [loaded, ready] = useState(false);
  const editor = useRef<HTMLSelectElement>(null);
  const identity = useRef<HTMLInputElement>(null);
  const entry = useRef<HTMLButtonElement | null>(null);
  const keep = useRef<HTMLButtonElement>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const [members, setMembers] = useState<Membership[]>([]);
  const [user, setUser] = useState("");
  const [role, setRole] = useState<Exclude<SpaceRole, "owner">>("viewer");
  const [confirmRemove, setConfirmRemove] = useState<string | null>(null);
  const action = useCommercialAction({ onExpired, onForbidden });
  const { perform } = action;
  const load = useCallback(async () => {
    const result = await perform(() => api.members(token, space.space_id));
    setMembers(result?.value.members ?? []);
    ready(!!result);
    setConfirmRemove(null);
  }, [api, token, space.space_id, perform]);
  useEffect(() => {
    if (space.role === "owner") void Promise.resolve().then(load);
  }, [load, space.role]);
  async function save(event: FormEvent) {
    event.preventDefault();
    if (!loaded || isOwner || confirmRemove) return;
    const result = await perform(() =>
      api.setMember(token, space.space_id, user.trim(), role),
    );
    if (result) {
      setMembers((old) => [
        ...old.filter(
          (member) =>
            member.user_id.toLowerCase() !== user.trim().toLowerCase(),
        ),
        {
          user_id: user.trim(),
          role,
          name: role !== "viewer" ? active?.name : undefined,
        },
      ]);
      setUser("");
      setRole("viewer");
      action.setMessage("空间权限已更新。该成员下次请求即使用新权限。");
      restoreEntry();
    }
  }
  async function remove(userId: string) {
    const result = await perform(() =>
      api.deleteMember(token, space.space_id, userId),
    );
    if (result) {
      if (user.trim().toLowerCase() === userId.toLowerCase()) {
        setUser("");
        setRole("viewer");
      }
      setMembers((old) => old.filter((member) => member.user_id !== userId));
      setConfirmRemove(null);
      action.setMessage("已撤销该成员的空间权限。");
      requestAnimationFrame(() => query.current?.focus());
    }
  }
  const active = members.find(
    (m) => m.user_id.toLowerCase() === user.trim().toLowerCase(),
  );
  const isOwner = active?.role === "owner";
  const term = search.trim().toLowerCase();
  const rows = members.filter(
    (m) =>
      (filter === "all" || filter === m.role) &&
      (m.user_id.toLowerCase().includes(term) ||
        m.name?.toLowerCase().includes(term) ||
        accessNames[m.role].includes(term)),
  );
  // Count within the full roster so filtering never renumbers namesakes.
  const counts = new Map<string, number>();
  const identities = new Map(
    members.map((m) => {
      const key = (m.name?.trim() || accessNames[m.role]).toLowerCase();
      const ordinal = (counts.get(key) ?? 0) + 1;
      counts.set(key, ordinal);
      return [m.user_id, { key, ordinal }] as const;
    }),
  );
  function displayName(member: Membership) {
    const base = member.name?.trim() || accessNames[member.role];
    const identity = identities.get(member.user_id);
    return identity && (counts.get(identity.key) ?? 0) > 1
      ? base + " · " + identity.ordinal
      : base;
  }
  const pending = members.find((m) => m.user_id === confirmRemove);
  const back = () => {
    setConfirmRemove(null);
    requestAnimationFrame(() =>
      (trigger.current?.isConnected ? trigger.current : query.current)?.focus(),
    );
  };
  return (
    <Panel
      title="空间成员"
      description="仅调整当前空间的权限。业务岗位独立管理，新增账号请联系管理员。"
    >
      {space.role !== "owner" ? (
        <p className="text-sm text-slate-600">
          仅空间负责人可查看和修改成员权限。
        </p>
      ) : (
        <div className={styles.access}>
          {loaded ? (
            <Notice error={action.error} message={action.message} />
          ) : (
            <AdminReadState subject="成员列表" error={action.error} />
          )}
          <div className={styles.toolbar}>
            <input
              className={fieldClass}
              type="search"
              ref={query}
              aria-label="搜索成员"
              placeholder="搜索姓名、用户编号或权限"
              value={search}
              onKeyDown={(e) => {
                if (
                  e.nativeEvent.isComposing ||
                  e.metaKey ||
                  e.altKey ||
                  e.ctrlKey ||
                  e.shiftKey
                )
                  return;
                if (e.key === "Escape") {
                  e.preventDefault();
                  resetFilter();
                } else if (e.key === "ArrowDown") {
                  e.preventDefault();
                  roster.current
                    ?.querySelector<HTMLButtonElement>(
                      "[data-permissions] button:enabled",
                    )
                    ?.focus();
                }
              }}
              onChange={(e) => find(e.target.value)}
            />
            <select
              className={fieldClass}
              aria-label="筛选空间权限"
              value={filter}
              onChange={(e) => narrow(e.target.value as typeof filter)}
            >
              <option value="all">全部权限</option>
              {Object.entries(roleLabel).map(([key, title]) => (
                <option key={key} value={key}>
                  {title}
                </option>
              ))}
            </select>
            <span role="status">
              {loaded ? rows.length + " / " + members.length + " 位成员" : ""}
            </span>
            <button
              type="button"
              className={secondaryClass}
              disabled={action.busy || !!pending}
              onClick={() => void load()}
            >
              <AppIcon
                name="refresh"
                width={15}
                height={15}
                aria-hidden="true"
              />
              刷新成员
            </button>
            <button
              type="button"
              className={secondaryClass}
              disabled={!loaded || action.busy || !!pending}
              onClick={(event) => {
                entry.current = event.currentTarget;
                focusAdminPart(identity.current);
              }}
            >
              {user ? "继续设置权限" : "前往设置权限"}
            </button>
            {rows.length > 0 && (search || filter !== "all") && (
              <button
                type="button"
                className={secondaryClass}
                onClick={resetFilter}
              >
                清除筛选
              </button>
            )}
          </div>
          {loaded && !rows.length && (
            <AdminEmpty
              icon={members.length ? "search" : "members"}
              title={
                members.length ? "没有符合条件的成员。" : "当前没有成员记录。"
              }
            >
              {!members.length && "请先核对空间与账号，再设置成员权限。"}
              {members.length > 0 && (
                <button
                  className={secondaryClass}
                  type="button"
                  onClick={resetFilter}
                >
                  清除筛选
                </button>
              )}
            </AdminEmpty>
          )}
          {rows.length > 0 && (
            <ul
              className={styles.members}
              ref={roster}
              aria-label="成员与权限"
              onKeyDown={(e) => {
                if (
                  !(e.target instanceof HTMLButtonElement) ||
                  e.nativeEvent.isComposing ||
                  e.altKey ||
                  e.ctrlKey ||
                  e.metaKey ||
                  e.shiftKey
                )
                  return;
                if (e.key === "Escape") {
                  e.preventDefault();
                  query.current?.focus();
                  return;
                }
                const dir =
                  e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
                if (!dir) return;
                const buttons = Array.from(
                  e.currentTarget.querySelectorAll<HTMLButtonElement>(
                    "[data-permissions] button:enabled",
                  ),
                );
                const position = buttons.indexOf(e.target);
                if (position < 0) return;
                e.preventDefault();
                const next = position + 2 * dir;
                if (next < 0) query.current?.focus();
                else buttons[next]?.focus();
              }}
            >
              {rows.map((member) => (
                <li
                  key={member.user_id}
                  data-role={member.role}
                  data-active={member === active || member === pending}
                >
                  <div className={styles.person}>
                    <CommercialIcon
                      name={
                        (
                          {
                            owner: "quality",
                            editor: "edit",
                            reviewer: "review",
                            viewer: "peek",
                          } as const
                        )[member.role]
                      }
                      size={17}
                    />
                    <strong id={`member-${member.user_id}`}>
                      {displayName(member)}
                      {member.name && <small>{accessNames[member.role]}</small>}
                    </strong>
                    <MemberNumber
                      id={member.user_id}
                      name={displayName(member)}
                    />
                  </div>
                  {member.role !== "owner" && (
                    <div className={styles.actions} data-permissions="">
                      <button
                        type="button"
                        className={secondaryClass}
                        aria-describedby={`member-${member.user_id}`}
                        disabled={action.busy || !!pending}
                        onClick={(event) => {
                          entry.current = event.currentTarget;
                          setUser(member.user_id);
                          setRole(member.role as Exclude<SpaceRole, "owner">);
                          requestAnimationFrame(() =>
                            focusAdminPart(editor.current),
                          );
                        }}
                      >
                        修改权限
                      </button>
                      <button
                        type="button"
                        className={secondaryClass + " " + styles.danger}
                        aria-describedby={`member-${member.user_id}`}
                        disabled={action.busy || !!pending}
                        onClick={(event) => {
                          trigger.current = event.currentTarget;
                          setConfirmRemove(member.user_id);
                          requestAnimationFrame(() => keep.current?.focus());
                        }}
                      >
                        撤销权限
                      </button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
          {pending && (
            <div
              role="alertdialog"
              aria-label="确认撤销空间权限"
              aria-describedby="member-revoke-target"
              className={styles.confirm}
              onKeyDown={(e) => {
                if (e.key === "Escape" && !action.busy) back();
              }}
            >
              <strong id="member-revoke-target">
                {space.name} · {pending.name && displayName(pending) + " · "}
                {accessNames[pending.role]} <code>{pending.user_id}</code>
              </strong>
              <p>
                撤销后，该成员将无法继续读取当前空间。现有账号及其他空间权限不受影响。
              </p>
              <div className={styles.actions}>
                <button
                  type="button"
                  className={secondaryClass + " " + styles.danger}
                  disabled={action.busy}
                  onClick={() => void remove(pending.user_id)}
                >
                  确认撤销
                </button>
                <button
                  type="button"
                  className={secondaryClass}
                  ref={keep}
                  disabled={action.busy}
                  onClick={back}
                >
                  保留权限
                </button>
              </div>
            </div>
          )}
          {loaded && (
            <form className={styles.form} onSubmit={save}>
              <h3>
                {isOwner
                  ? "此处不能调整负责人权限"
                  : active
                    ? "修改成员权限" + (active.name ? " · " + active.name : "")
                    : "设置成员权限"}
              </h3>
              <Field label="成员用户编号">
                <input
                  required
                  disabled={action.busy || !!pending}
                  className={fieldClass}
                  ref={identity}
                  value={user}
                  onChange={(e) => setUser(e.target.value)}
                  placeholder="填写管理员提供的用户 UUID"
                  pattern="[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
                />
              </Field>
              <Field label="空间权限">
                <select
                  ref={editor}
                  className={fieldClass}
                  value={role}
                  disabled={action.busy || !!pending || isOwner}
                  onChange={(e) =>
                    setRole(e.target.value as Exclude<SpaceRole, "owner">)
                  }
                >
                  <option value="viewer">查看 · 读取空间资料</option>
                  <option value="reviewer">审阅 · 查看并处理审阅</option>
                  <option value="editor">编辑 · 编写草稿并提交审阅</option>
                </select>
              </Field>
              <div className={styles.actions}>
                <button
                  className={buttonClass}
                  disabled={action.busy || !!pending || !user.trim() || isOwner}
                  type="submit"
                >
                  保存成员权限
                </button>
                {user && (
                  <button
                    type="button"
                    className={secondaryClass}
                    disabled={action.busy || !!pending}
                    onClick={() => {
                      setUser("");
                      setRole("viewer");
                      restoreEntry();
                    }}
                  >
                    取消
                  </button>
                )}
              </div>
              {active && !isOwner && (
                <p className={styles.change} role="status">
                  <CommercialIcon name="members" size={16} />
                  {active.role === role
                    ? "当前权限 · " + accessNames[role]
                    : "权限变更 · " +
                      accessNames[active.role] +
                      " → " +
                      accessNames[role]}
                </p>
              )}
            </form>
          )}
        </div>
      )}
    </Panel>
  );
}

const runLabels: Record<string, string> = {
  queued: "等待处理",
  running: "运行中",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消",
  reconcile_required: "需要对账",
};
export function RunsPanel({
  api,
  token,
  space,
  onExpired,
  onForbidden,
}: Props) {
  const [runs, setRuns] = useState<CommercialRun[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [filter, setFilter] = useState("all");
  const refreshButton = useRef<HTMLButtonElement>(null);
  const cancelTrigger = useRef<HTMLButtonElement | null>(null);
  const reasonField = useRef<HTMLTextAreaElement>(null);
  const [cancelId, setCancelId] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const action = useCommercialAction({ onExpired, onForbidden });
  const { perform } = action;
  const load = useCallback(async () => {
    const result = await perform(() => api.runs(token, space.space_id));
    if (result) {
      setRuns(result.value);
      setLoaded(true);
    }
  }, [api, token, space.space_id, perform]);
  useEffect(() => {
    void perform(() => api.runs(token, space.space_id)).then((result) => {
      if (result) {
        setRuns(result.value);
        setLoaded(true);
      }
    });
  }, [api, token, space.space_id, perform]);
  async function cancel(event: FormEvent) {
    event.preventDefault();
    if (!cancelId || !reason.trim()) return;
    const result = await perform(() =>
      api.cancelRun(token, cancelId, reason.trim()),
    );
    if (result) {
      setRuns((old) =>
        old.map((run) => (run.id === result.value.id ? result.value : run)),
      );
      setCancelId(null);
      setReason("");
      action.setMessage("已记录取消请求，请以服务器返回的运行状态为准。");
      requestAnimationFrame(() => refreshButton.current?.focus());
    }
  }
  const statuses = Array.from(new Set(runs.map((run) => run.status)));
  const matches = runs.filter(
    (run) => filter === "all" || run.status === filter,
  );
  const target = runs.find((run) => run.id === cancelId);
  function keepTask() {
    setCancelId(null);
    requestAnimationFrame(() => cancelTrigger.current?.focus());
  }
  return (
    <Panel
      title="任务记录"
      description="查看任务进度与用量。任务完成后，客户验收仍需单独确认。"
    >
      <div className={styles.runTools}>
        {(statuses.length > 1 || filter !== "all") && (
          <select
            aria-label="筛选运行状态"
            className={fieldClass}
            value={filter}
            disabled={action.busy || !!cancelId}
            onChange={(event) => setFilter(event.target.value)}
          >
            <option value="all">全部状态</option>
            {Array.from(
              new Set([...statuses, ...(filter === "all" ? [] : [filter])]),
            ).map((status) => (
              <option key={status} value={status}>
                {runLabels[status] ?? status}
              </option>
            ))}
          </select>
        )}
        {runs.length > 0 && (
          <span role="status">
            {matches.length} / {runs.length} 项
          </span>
        )}
        <button
          type="button"
          className={secondaryClass}
          disabled={action.busy || !!cancelId}
          ref={refreshButton}
          onClick={() => void load()}
        >
          <AppIcon name="refresh" width={15} height={15} aria-hidden="true" />
          刷新运行状态
        </button>
      </div>
      {loaded ? (
        <Notice error={action.error} message={action.message} />
      ) : (
        <AdminReadState subject="运行记录" error={action.error} />
      )}
      {loaded && !runs.length && (
        <AdminEmpty icon="runs" title="当前空间暂无运行记录。">
          新任务启动后，可在这里查看进度、工具调用和额度使用。
        </AdminEmpty>
      )}
      {loaded && runs.length > 0 && !matches.length && (
        <AdminEmpty
          icon="filter"
          title="未找到符合条件的任务，请更换状态筛选。"
        >
          <button
            className={secondaryClass}
            onClick={() => {
              setFilter("all");
              refreshButton.current?.focus();
            }}
          >
            清除筛选
          </button>
        </AdminEmpty>
      )}
      {matches.length > 0 && (
        <ul className={styles.runs}>
          {matches.map((run) => (
            <li key={run.id} data-run={run.status}>
              <div className="flex flex-wrap justify-between gap-2">
                <h3 className="font-medium">{run.workflow_key}</h3>
                <span className={styles.badge}>
                  <CommercialIcon
                    name={
                      run.status === "succeeded"
                        ? "check"
                        : run.status === "cancelled"
                          ? "close"
                          : ["failed", "reconcile_required"].includes(
                                run.status,
                              )
                            ? "warning"
                            : run.status === "running"
                              ? "runs"
                              : "clock"
                    }
                    size={14}
                  />
                  {runLabels[run.status] ?? run.status}
                </span>
              </div>
              <p className="mt-2 break-all text-xs text-slate-500">
                运行编号 {run.id} · 第 {run.revision} 版
              </p>
              <dl className={styles.usage} aria-label="运行用量">
                <div>
                  <dt>工具调用</dt>
                  <dd>
                    {run.tool_calls_used ?? "—"} / {run.max_tool_calls ?? "—"}
                  </dd>
                </div>
                <div>
                  <dt>已用记账单位</dt>
                  <dd>{run.spent_minor_units ?? "—"}</dd>
                </div>
                <div>
                  <dt>预留记账单位</dt>
                  <dd>{run.reserved_minor_units ?? "—"}</dd>
                </div>
                <div>
                  <dt>记账上限</dt>
                  <dd>{run.budget_minor_units ?? "—"}</dd>
                </div>
              </dl>
              {run.error_code && (
                <p className="mt-2 text-sm text-amber-800">
                  异常类型：{run.error_code}
                </p>
              )}
              {canEdit(space.role) &&
                ["queued", "running"].includes(run.status) && (
                  <button
                    className={`${secondaryClass} mt-3`}
                    disabled={action.busy || !!cancelId}
                    onClick={(event) => {
                      cancelTrigger.current = event.currentTarget;
                      setCancelId(run.id);
                      setReason("");
                      requestAnimationFrame(() =>
                        focusAdminPart(reasonField.current),
                      );
                    }}
                  >
                    取消任务
                  </button>
                )}
              <details className="mt-3">
                <summary className="cursor-pointer text-sm text-slate-500">
                  查看阶段与调用记录
                </summary>
                <pre
                  tabIndex={0}
                  aria-label="阶段与调用记录"
                  role="region"
                  className="mt-2 max-h-60 overflow-auto rounded bg-slate-50 p-3 text-xs"
                >
                  {JSON.stringify(
                    { stages: run.stages, tool_calls: run.tool_calls },
                    null,
                    2,
                  )}
                </pre>
              </details>
            </li>
          ))}
        </ul>
      )}
      {cancelId && target && (
        <form
          onKeyDown={(event) => {
            if (
              event.key === "Escape" &&
              !event.nativeEvent.isComposing &&
              !action.busy
            )
              keepTask();
          }}
          onSubmit={cancel}
          className={styles.cancel}
        >
          <p className="break-all text-sm">
            即将申请取消 {target.workflow_key} · {target.id}
          </p>
          <Field label="取消原因">
            <textarea
              ref={reasonField}
              required
              maxLength={1000}
              className={fieldClass}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </Field>
          <p className="text-xs text-slate-600">
            取消不能撤销已经发生的外部效果；不明确的结果应进入对账处理。
          </p>
          <div className="flex gap-2">
            <button
              className={buttonClass}
              disabled={action.busy || !reason.trim()}
            >
              确认取消任务
            </button>
            <button
              type="button"
              className={secondaryClass}
              disabled={action.busy}
              onClick={keepTask}
            >
              继续保留
            </button>
          </div>
        </form>
      )}
    </Panel>
  );
}
