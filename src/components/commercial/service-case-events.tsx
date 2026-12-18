"use client";
import { useState, useEffect, useEffectEvent, useRef, useCallback } from "react";
import { CommercialApiError } from "@/lib/api/commercial";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { ServiceClockHistory } from "./service-clock-history";
import { useSkillField } from "./skill-field";
import { caseActions, caseStates, ServiceCase, casesApi } from "@/lib/api/commercial-service-cases";
import type { ProjectProps } from "./project-tools";
import { buttonClass, Field, fieldClass, secondaryClass } from "./ui";

export interface CaseDetailProps extends ProjectProps {
  row: ServiceCase;
  locked?: boolean;
  busy: boolean;
  save: (endpoint: string, data: Record<string, unknown>) => Promise<boolean>;
  reload: () => Promise<void>;
}
const transitionOptions: Record<string, string[]> = {
  open: ["note", "respond", "assign", "wait", "resolve"],
  waiting: ["note", "respond", "assign", "resume", "resolve"],
  verifying: ["note", "assign", "verify", "reopen"],
  closed: ["note", "reopen"],
};
type Draft = { waitTarget?: string; note: string; action: string; owner: string; revision: number };
async function limited<T>(pending: Promise<T>) {
  let timer: number | undefined;
  try {
    return await Promise.race([
      pending,
      new Promise<never>((_, reject) => {
        timer = window.setTimeout(() => reject(new Error("timeout")), 5000);
      }),
    ]);
  } finally {
    window.clearTimeout(timer);
  }
}

export function CaseEvents(props: CaseDetailProps) {
  const { token, space, userId, row } = props;
  return (
    <CaseEditor
      key={JSON.stringify([token, space.space_id, space.role, userId, row.opportunity_id, row.id])}
      {...props}
    />
  );
}

function CaseEditor(props: CaseDetailProps) {
  const { locked = false, row, token, onExpired, userId, space, assignees, busy, save, reload } = props;
  const empty = { note: "", action: "note", owner: "", revision: row.revision };
  const [draft, setDraft] = useState<Draft>(empty);
  const [feedback, setFeedback] = useState("");
  const [hidden, setHidden] = useState(false);
  const [checking, setChecking] = useState(false);
  const [unknown, setUnknown] = useState("");
  // Keep the exact command in this mounted case only. A later draft must never
  // inherit the idempotency key or receipt of a different text or action.
  const sending = useRef<{ id: string; revision: number; signature: string } | null>(null);
  const retry = useRef<typeof sending.current>(null);
  const pending = useRef<number | null>(null);
  const generation = useRef(0);
  const stale = draft.note !== "" && draft.revision !== row.revision;
  const canAct = userId === row.data.owner_id || space.role === "owner";
  const adoption = useSkillField(
    draft.action === "respond" && !stale && canAct
      ? {
          project: { token, space, userId, onExpired },
          opportunity: row.opportunity_id,
          target: row.id + "/" + row.revision,
          field: "note",
          label: "工单首响笔记",
        }
      : undefined,
  );
  const note = adoption.text ?? draft.note;
  const dirty = Boolean(note || unknown);
  useWorkspaceUnsaved(dirty);
  const epoch = useRef(0);
  const invalidate = useCallback(() => {
    generation.current++;
  }, []);

  useEffect(() => {
    if (!dirty) return;
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = true;
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function edit(change: Partial<Draft>) {
    if (unknown || checking) return;
    setDraft({ ...draft, ...change, revision: draft.note ? draft.revision : row.revision });
    setFeedback("");
  }
  function conceal(denied = false) {
    generation.current++;
    setChecking(false);
    setHidden(true);
    pending.current = null;
    if (sending.current) setUnknown(sending.current.id);
    if (denied) {
      setDraft(empty);
      setUnknown("");
      sending.current = null;
      retry.current = null;
      adoption.reset();
    } else if (adoption.pin) adoption.hide();
    setFeedback(denied ? "授权失效，内容已清除。" : "连接中断，内容已遮蔽。");
  }
  const disconnect = useEffectEvent(() => conceal());
  async function refresh(turn: number) {
    const started = Date.now();
    const result = await limited(casesApi.read(token, row.opportunity_id, row.id));
    if (
      turn !== generation.current ||
      !navigator.onLine ||
      document.visibilityState === "hidden" ||
      Date.now() - started >= 5500
    )
      return;
    if (
      result.id !== row.id ||
      result.opportunity_id !== row.opportunity_id ||
      (result.data.owner_id !== userId && space.role !== "owner")
    ) {
      conceal(true);
      await reload();
      return;
    }
    epoch.current = started;
    setHidden(false);
    if (result.revision !== row.revision) await reload();
    return result;
  }

  async function verify(action: "refresh" | "send" | "copy" | "query") {
    if (pending.current !== null || checking || !navigator.onLine || (!canAct && action !== "refresh")) return;
    if (action === "send" && (unknown || busy || !adoption.allowSave())) return;
    const turn = ++generation.current;
    if (action !== "refresh") {
      pending.current = turn;
      setChecking(true);
    }
    try {
      if (action === "query") {
        const receipt = await limited(casesApi.eventResult(token, row.opportunity_id, row.id, unknown));
        if (turn !== generation.current) return;
        if (receipt.status === "committed" && sending.current?.id === unknown
          && receipt.revision === sending.current.revision + 1) {
          adoption.reset();
          sending.current = null;
          setUnknown("");
          setDraft(empty);
          setFeedback("已提交至工单第 " + receipt.revision + " 版，无需重发。");
          await reload();
          return;
        }
        if (receipt.status !== "not_submitted") {
          setFeedback("原请求仍待核对，请勿重发。");
          return;
        }
      }
      const current = await refresh(turn);
      if (!current || turn !== generation.current) return;
      if (action === "query") {
        retry.current = sending.current;
        sending.current = null;
        setUnknown("");
        setFeedback("未找到已提交记录。请核对内容后本人确认发送。");
        return;
      }
      if (action === "refresh") return;
      if (action === "copy") {
        if (current.revision === row.revision) {
          adoption.reset();
          sending.current = null;
          setDraft({ ...draft, action: "note", owner: "", revision: current.revision });
          setFeedback("已复制到当前版本，请复核后提交。");
        }
        return;
      }
      if (current.revision !== (draft.note ? draft.revision : row.revision)) {
        setFeedback("工单已有新版本。请核对差异，再把笔记复制到当前版本。");
        return;
      }
      if (!adoption.allowSave()) return;
      const payload = {
        ...(adoption.pin ? { skill_ref: adoption.pin } : {}),
        expected_revision: current.revision,
        action: draft.action,
        note,
        ...(draft.action === "wait" ? { wait_target: draft.waitTarget ?? "customer" } : {}),
        ...(draft.action === "assign" ? { owner_id: draft.owner } : {}),
      };
      const signature = JSON.stringify(payload);
      const requestId = retry.current?.signature === signature ? retry.current.id : crypto.randomUUID();
      retry.current = null;
      sending.current = { id: requestId, revision: current.revision, signature };
      const ok = await save("events", { ...payload, idempotency_key: requestId });
      if (turn !== generation.current) return;
      if (!ok) {
        setUnknown(requestId);
        setFeedback("未收到保存确认，请先查证。");
        return;
      }
      sending.current = null;
      adoption.reset();
      setDraft(empty);
      setFeedback("已保存到工单时间线。");
    } catch (error) {
      if (turn !== generation.current) return;
      const denied = error instanceof CommercialApiError && [401, 403, 404, 410].includes(error.status);
      conceal(denied);
      if (denied || action !== "refresh") await reload();
    } finally {
      if (pending.current === turn) pending.current = null;
      if (turn === generation.current) setChecking(false);
    }
  }
  const recheck = useEffectEvent(() => {
    if (!checking && canAct && !locked) void verify("refresh");
  });
  const resume = useEffectEvent(() => {
    if (hidden && !locked && navigator.onLine) recheck();
  });
  useEffect(() => {
    epoch.current = Date.now();
    if (locked) disconnect();
    else resume();
    try {
      for (let i = sessionStorage.length - 1; i >= 0; i--) {
        const key = sessionStorage.key(i);
        if (key?.startsWith("antifomo:case-note:")) sessionStorage.removeItem(key);
      }
    } catch {}
    const offline = () => disconnect();
    const online = () => recheck();
    const visibility = () => (document.visibilityState === "hidden" ? offline() : online());
    const refreshTimer = window.setInterval(() => {
      if (!locked && navigator.onLine && document.visibilityState !== "hidden") online();
    }, 18000);
    const expireTimer = window.setInterval(() => {
      if (Date.now() - epoch.current >= 24000) offline();
    }, 1000);
    window.addEventListener("offline", offline);
    window.addEventListener("online", online);
    window.addEventListener("pagehide", offline);
    window.addEventListener("pageshow", online);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      invalidate();
      window.clearInterval(refreshTimer);
      window.clearInterval(expireTimer);
      window.removeEventListener("offline", offline);
      window.removeEventListener("online", online);
      window.removeEventListener("pagehide", offline);
      window.removeEventListener("pageshow", online);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [locked, invalidate]);
  if (hidden || locked)
    return (
      <section className="min-w-0" aria-live="polite">
        <p>
          {feedback}{" "}
          {unknown ? "结果待核，勿重复提交。" : draft.note ? "笔记未提交，刷新或关闭会丢失。" : ""}
        </p>
        <textarea aria-label="处理依据或回访笔记" disabled value="" className="hidden" readOnly />
        <button
          type="button"
          className={secondaryClass}
          disabled={checking || locked}
          onClick={() => void verify("refresh")}
        >
          重新核对权限
        </button>
      </section>
    );
  const responded = row.data.events.some(
    (e) =>
      e.action === "respond" ||
      e.action === "resolve" ||
      (e.action === "wait" && e.wait_target !== "internal"),
  );
  return (
    <section className="min-w-0 [overflow-wrap:anywhere]">
      <ServiceClockHistory key={row.revision} {...props} />
      <h3 className="font-semibold">处置时间线</h3>
      <ol className="my-2 space-y-2">
        {row.data.events.map((e, i) => (
          <li key={i} className="border-l-2 pl-3">
            <strong>{e.wait_target === "internal" ? "等待内部协作" : caseActions[e.action]}</strong> ·{" "}
            {new Date(e.at).toLocaleString()} · {caseStates[e.state]}
            <p>{e.note}</p>
          </li>
        ))}
      </ol>
      {canAct && (
        <fieldset disabled={checking || busy} className="grid min-w-0 gap-2 sm:grid-cols-2">
          {unknown ? (
            <div className="grid gap-2 sm:col-span-2" role="status">
              <p>{caseActions[draft.action]} · 请求尾号 {unknown.slice(-6)} · 仅查询回执，不会再次提交。</p>
              <button type="button" className={secondaryClass} onClick={() => void verify("query")}>
                按原请求核对结果
              </button>
            </div>
          ) : (
            <>
              <Field label="处置动作">
                <select aria-label="处置动作"
                  className={fieldClass}
                  value={draft.action}
                  onChange={(e) => {
                    adoption.reset();
                    edit({ action: e.target.value });
                  }}
                >
                  {transitionOptions[row.data.state]
                    ?.filter((k) => k !== "respond" || !responded)
                    .map((k) => (
                      <option key={k} value={k}>
                        {caseActions[k]}
                      </option>
                    ))}
                </select>
              </Field>
              {draft.action === "wait" && (
                <Field label="等待责任方">
                  <select
                    className={fieldClass}
                    value={draft.waitTarget ?? "customer"}
                    onChange={(e) => edit({ waitTarget: e.target.value })}
                  >
                    <option value="customer">客户反馈或授权</option>
                    <option value="internal">内部协作，继续计时</option>
                  </select>
                </Field>
              )}
              {draft.action === "assign" && (
                <Field label="新的工单负责人">
                  <select
                    className={fieldClass}
                    value={draft.owner}
                    onChange={(e) => edit({ owner: e.target.value })}
                  >
                    <option value="">选择成员</option>
                    {assignees.map((x) => (
                      <option key={x.user_id} value={x.user_id}>
                        {x.name}
                      </option>
                    ))}
                  </select>
                </Field>
              )}
              <Field label="处理依据或回访笔记">
                <textarea aria-label="处理依据或回访笔记"
                  className={fieldClass}
                  value={note}
                  disabled={busy || adoption.masked}
                  onChange={(e) =>
                    adoption.pin ? adoption.edit(e.target.value) : edit({ note: e.target.value })
                  }
                />
              </Field>
              <div className="sm:col-span-2">{adoption.controls(draft.note)}</div>
              {note && <p className="text-sm">未提交，仅保留在当前页面。刷新或关闭会丢失。</p>}
              {stale && <div className="sm:col-span-2" role="status">
                <strong>草稿依据第 {draft.revision} 版，工单已到第 {row.revision} 版。</strong>
                <p>请核对时间线。复制只带入文字，处置动作将重置为普通笔记，需要你再次确认。</p>
              </div>}
              <div className="sticky bottom-1 self-end">
                {stale ? (
                  <button
                    className={secondaryClass}
                    disabled={busy}
                    onClick={() => void verify("copy")}
                  >
                    将旧草稿复制到当前版本
                  </button>
                ) : (
                  <button
                    className={buttonClass}
                    disabled={
                      busy ||
                      adoption.blocked ||
                      !note.trim() ||
                      (draft.action === "assign" && !draft.owner)
                    }
                    onClick={() => void verify("send")}
                  >
                    提交处置记录
                  </button>
                )}
              </div>
            </>
          )}
          {feedback && <p role="status">{feedback}</p>}
        </fieldset>
      )}
    </section>
  );
}
