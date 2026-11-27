"use client";
import { useState } from "react";
import {
  caseActions,
  caseStates,
  ServiceCase,
  casesApi,
} from "@/lib/api/commercial-service-cases";
import type { ProjectProps } from "./project-tools";
import { buttonClass, Field, fieldClass, secondaryClass } from "./ui";

export interface CaseDetailProps extends ProjectProps {
  row: ServiceCase;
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
type Draft = { note: string; action: string; owner: string; revision: number };
export function CaseEvents({
  row,
  token,
  userId,
  space,
  assignees,
  busy,
  save,
  reload,
}: CaseDetailProps) {
  const key =
    "antifomo:case-note:" + [space.space_id, userId, row.id].join(":");
  const empty = { note: "", action: "note", owner: "", revision: row.revision };
  const [draft, setDraft] = useState<Draft>(() => {
    try {
      const raw = sessionStorage.getItem(key);
      if (raw) {
        const value = JSON.parse(raw);
        if (typeof value.note === "string" && Number.isInteger(value.revision))
          return value;
      }
    } catch {}
    return empty;
  });
  const [feedback, setFeedback] = useState("");
  const stale = draft.note !== "" && draft.revision !== row.revision;
  function edit(change: Partial<Draft>) {
    const next = {
      ...draft,
      ...change,
      revision: draft.note ? draft.revision : row.revision,
    };
    setDraft(next);
    try {
      if (next.note) sessionStorage.setItem(key, JSON.stringify(next));
      else sessionStorage.removeItem(key);
      setFeedback(next.note ? "草稿已存本标签页，尚未提交。" : "");
    } catch {
      setFeedback("此浏览器无法保存本地草稿，请先复制笔记。");
    }
  }
  async function send() {
    if (!navigator.onLine) {
      setFeedback("当前离线，笔记已留在本标签页。");
      return;
    }
    try {
      const current = await casesApi.read(token, row.opportunity_id, row.id);
      if (current.revision !== draft.revision) {
        await reload();
        setFeedback("工单已有新版本。请核对差异，再把笔记复制到当前版本。");
        return;
      }
    } catch {
      await reload();
      setFeedback("未能核实工单权限或版本，笔记尚未提交。");
      return;
    }
    const ok = await save("events", {
      expected_revision: draft.revision,
      action: draft.action,
      note: draft.note,
      ...(draft.action === "assign" ? { owner_id: draft.owner } : {}),
    });
    if (ok) {
      setDraft(empty);
      try {
        sessionStorage.removeItem(key);
      } catch {}
      setFeedback("已保存到工单时间线。");
    }
  }
  async function copyToCurrent() {
    // Revalidate the frozen scope and current revision before reusing an old unsent note.
    try {
      const current = await casesApi.read(token, row.opportunity_id, row.id);
      if (current.revision !== row.revision) {
        await reload();
        return;
      }
      const next = {
        ...draft,
        action: "note",
        owner: "",
        revision: current.revision,
      };
      setDraft(next);
      sessionStorage.setItem(key, JSON.stringify(next));
      setFeedback("已复制到当前版本，请复核后提交。");
    } catch {
      await reload();
      setFeedback("请重新核对工单权限与版本。");
    }
  }
  const canAct = userId === row.data.owner_id || space.role === "owner";
  return (
    <section>
      <h3 className="font-semibold">处置时间线</h3>
      <ol className="my-2 space-y-2">
        {row.data.events.map((e, i) => (
          <li key={i} className="border-l-2 pl-3">
            <strong>{caseActions[e.action]}</strong> ·{" "}
            {new Date(e.at).toLocaleString()} · {caseStates[e.state]}
            <p>{e.note}</p>
          </li>
        ))}
      </ol>
      {canAct && (
        <div className="grid gap-2 sm:grid-cols-2">
          <Field label="处置动作">
            <select
              className={fieldClass}
              value={draft.action}
              onChange={(e) => edit({ action: e.target.value })}
            >
              {transitionOptions[row.data.state]?.map((k) => (
                <option key={k} value={k}>
                  {caseActions[k]}
                </option>
              ))}
            </select>
          </Field>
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
            <textarea
              className={fieldClass}
              value={draft.note}
              onChange={(e) => edit({ note: e.target.value })}
            />
          </Field>
          <div className="self-end">
            {stale ? (
              <button
                className={secondaryClass}
                disabled={busy}
                onClick={() => void copyToCurrent()}
              >
                将旧草稿复制到当前版本
              </button>
            ) : (
              <button
                className={buttonClass}
                disabled={
                  busy ||
                  !draft.note.trim() ||
                  (draft.action === "assign" && !draft.owner)
                }
                onClick={() => void send()}
              >
                提交处置记录
              </button>
            )}
          </div>
          {feedback && <p role="status">{feedback}</p>}
        </div>
      )}
    </section>
  );
}
