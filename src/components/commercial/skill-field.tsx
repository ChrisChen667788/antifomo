"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { scopedMemoryApi, type MemoryRecord, type SkillFields } from "@/lib/api/commercial-memory";
import type { ProjectProps } from "./project-tools";
import { buttonClass, Field, fieldClass, secondaryClass } from "./ui";
import { useWorkspaceUnsaved } from "./workspace-navigation";

export type SkillRef = { memory_id: string; card_revision: number; content_digest: string };
export type SkillTarget = {
  project: Pick<ProjectProps, "token" | "space" | "userId" | "onExpired">;
  opportunity: string;
  target: string;
  field: "next_action" | "reason" | "note";
  label: string;
};

type Card = { pin: SkillRef; fields: SkillFields; deadline: number };
type Selection = {
  scope: string;
  generation: number;
  cards?: Card[];
  index?: number;
  next?: number | null;
  text: string;
  pin?: SkillRef;
  busy?: boolean;
  error?: string;
};

export function readCard(
  row: MemoryRecord & { project_id?: string },
  target: Pick<SkillTarget, "project" | "opportunity">,
  start: number,
): Card[] {
  const f = row.skill_fields;
  const ttl = row.display_ttl_ms;
  if (
    row.space_id !== target.project.space.space_id ||
    row.project_id !== target.opportunity ||
    row.kind !== "procedure" ||
    row.audience !== "project" ||
    row.status !== "approved" ||
    !row.review_ref ||
    !f ||
    ![f.role, f.steps, f.applies, f.stop, f.handoff].every((x) => typeof x === "string" && x.trim()) ||
    !row.id ||
    !Number.isInteger(row.revision) ||
    row.revision < 1 ||
    !/^[a-f0-9]{64}$/.test(row.content_digest) ||
    !ttl ||
    !Number.isFinite(ttl) ||
    ttl <= 0
  )
    return [];
  const deadline = start + Math.min(ttl, 25000);
  if (deadline <= performance.now()) return [];
  return [
    {
      pin: { memory_id: row.id, card_revision: row.revision, content_digest: row.content_digest },
      fields: f,
      deadline,
    },
  ];
}

// The user's own text stays in its original form state. Never copy a borrowed
// passage into a draft cache, including the service case sessionStorage draft.
export function useSkillField(target?: SkillTarget) {
  const scope = target
    ? JSON.stringify([
        target.project.token,
        target.project.space.space_id,
        target.project.space.role,
        target.project.userId,
        target.opportunity,
        target.target,
        target.field,
      ])
    : "";
  const [selection, set] = useState<Selection>();
  const generation = useRef(0);
  const current = selection?.scope === scope ? selection : undefined;
  if (selection && !current) set(undefined);
  const cards = current?.cards;
  const card = cards?.[current?.index ?? 0];
  const pin = current?.pin;
  const deadline = cards?.length ? Math.min(...cards.map((c) => c.deadline)) : undefined;
  const ready = Boolean(pin && card && deadline);
  const blocked = Boolean(current && !ready);

  useWorkspaceUnsaved(!!pin || !!card);
  function reset() {
    generation.current++;
    set(undefined);
  }
  function hide() {
    const version = ++generation.current;
    set((prev) =>
      prev
        ? {
            scope: prev.scope,
            generation: version,
            pin: prev.pin,
            text: prev.pin ? prev.text : "",
            error: "经验暂不可用，已隐藏带入内容。请重新核对授权或取消引用。",
          }
        : undefined,
    );
  }
  const invalidate = useCallback(() => {
    generation.current++;
  }, []);
  useEffect(() => {
    if (!scope) return;
    return invalidate;
  }, [scope, invalidate]);
  useEffect(() => {
    if (!current) return;
    function visibility() {
      if (document.hidden) hide();
    }
    window.addEventListener("offline", hide);
    window.addEventListener("pagehide", hide);
    document.addEventListener("visibilitychange", visibility);
    const timer =
      deadline === undefined
        ? undefined
        : window.setTimeout(hide, Math.max(0, deadline - performance.now()));
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("offline", hide);
      window.removeEventListener("pagehide", hide);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [current, deadline]);

  async function read(offset?: number) {
    if (!target) return;
    const version = ++generation.current;
    const { project, opportunity } = target;
    const space = project.space.space_id;
    const base = { scope, generation: version, pin, text: pin ? (current?.text ?? "") : "" };
    if (document.hidden || !navigator.onLine) {
      set({ ...base, error: "请联网后再核对本项目的岗位经验。" });
      return;
    }
    set({ ...base, busy: true });
    const start = performance.now();
    try {
      const page = pin
        ? {
            items: [
              await commercialRequest<MemoryRecord>(
                "/api/commercial/spaces/" +
                  encodeURIComponent(space) +
                  "/memories/" +
                  encodeURIComponent(pin.memory_id) +
                  "?project_id=" +
                  encodeURIComponent(opportunity),
                project.token,
              ),
            ],
            next_offset: null,
          }
        : await scopedMemoryApi(opportunity).list(project.token, space, offset);
      if (generation.current !== version) return;
      if (document.hidden || !navigator.onLine) {
        hide();
        return;
      }
      const available = page.items.flatMap((row) => readCard(row, target, start));
      const item = available[0];
      if (
        pin &&
        (!item ||
          item.pin.memory_id !== pin.memory_id ||
          item.pin.card_revision !== pin.card_revision ||
          item.pin.content_digest !== pin.content_digest)
      ) {
        hide();
        return;
      }
      set({
        ...base,
        cards: available,
        next: page.next_offset,
        text: pin ? base.text : (item?.fields.steps ?? ""),
      });
    } catch (error) {
      if (generation.current !== version) return;
      hide();
      if (error instanceof CommercialApiError && error.status === 401) project.onExpired();
    }
  }

  // Recheck the clock at the actual write boundary, including after async
  // checks of the case revision. The server verifies the pin again on commit.
  function allowSave() {
    if (!current) return true;
    if (!ready || generation.current !== current.generation) return false;
    if (!deadline || performance.now() >= deadline || !navigator.onLine || document.hidden) {
      hide();
      return false;
    }
    return true;
  }

  function controls(original: string) {
    if (!target) return null;
    if (!current)
      return (
        <button type="button" className={secondaryClass + " mt-1"} onClick={() => void read()}>
          采用到本单
        </button>
      );
    return (
      <section
        aria-label={target.label + "的岗位经验"}
        className="my-2 space-y-2 rounded-md border border-slate-200 p-3 text-sm"
      >
        <p className="font-medium">{target.label} · 仅供内部承接，不能代替客户确认或原始证明</p>
        {current.busy && <p role="status">正在核对本项目已审经验…</p>}
        {current.error && <p role="alert">{current.error}</p>}
        {cards?.length === 0 && <p>本页没有可用的已审岗位卡。可以取消后手工填写。</p>}
        {card && !pin && (
          <>
            <Field label="本项目已审岗位卡">
              <select
                className={fieldClass}
                value={current.index ?? 0}
                onChange={(e) => {
                  const index = Number(e.target.value);
                  set({ ...current, index, text: cards![index].fields.steps });
                }}
              >
                {cards!.map((c, i) => (
                  <option key={c.pin.memory_id} value={i}>
                    {c.fields.role} · {c.fields.applies} · 第 {c.pin.card_revision} 版
                  </option>
                ))}
              </select>
            </Field>
            <p>停止条件　{card.fields.stop}</p>
            <p>交接产物　{card.fields.handoff}</p>
            <p className="whitespace-pre-wrap break-words">原填写内容　{original || "未填写"}</p>
            <Field label={"拟写入" + target.label}>
              <textarea
                className={fieldClass}
                value={current.text}
                onChange={(e) => set({ ...current, text: e.target.value })}
              />
            </Field>
            <button
              type="button"
              className={buttonClass}
              disabled={!current.text.trim()}
              onClick={() => set({ ...current, pin: card.pin, cards: [card], index: 0 })}
            >
              确认带入
            </button>
            {original.trim() && (
              <button
                type="button"
                className={secondaryClass}
                onClick={() =>
                  set({ ...current, text: original, pin: card.pin, cards: [card], index: 0 })
                }
              >
                保留原文并补关联
              </button>
            )}
          </>
        )}
        {pin && ready && (
          <p role="status">
            已选第 {pin.card_revision} 版
            {current.text.trim() !== card?.fields.steps.trim() ? "，内容已调整" : ""}
            。提交本单后才会登记引用。
          </p>
        )}
        {!pin && current.next != null && (
          <button
            type="button"
            className={secondaryClass}
            onClick={() => void read(current.next ?? undefined)}
          >
            下一页岗位卡
          </button>
        )}
        {current.error && (
          <button className={secondaryClass} type="button" onClick={() => void read()}>
            重新核对授权
          </button>
        )}
        <button type="button" className={secondaryClass} onClick={reset}>
          {pin ? "取消引用并恢复原文" : "取消"}
        </button>
      </section>
    );
  }
  return {
    controls,
    blocked,
    pin,
    allowSave,
    reset,
    hide,
    masked: !!pin && !ready,
    text: pin ? (ready ? current!.text : "") : undefined,
    edit(value: string) {
      if (current && ready) set({ ...current, text: value });
    },
  };
}
