"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useCommercialRedesign } from "./workbench-edition";
import { commercialRequest } from "@/lib/api/commercial";
import { intelligenceApi, type IntelligenceApi } from "@/lib/api/intelligence";
import { secondaryClass, fieldClass } from "./ui";
import {
  useCommercialAction,
  type AuthBoundary,
} from "./use-commercial-action";

import styles from "./evidence-reader.module.css";

type Location = {
  signalId: string;
  revisionId?: string;
  spanId?: string;
  attachmentId?: string;
};
type Version = {
  id: string;
  version: number;
  title: string;
  url: string;
  time?: string;
  changes: string[];
  parts: { id: string; text: string; page?: number | null }[];
};
type FileVersion = {
  id: string;
  signal_id: string;
  filename: string;
  url: string;
  version: number;
  text: string;
  page_no?: number;
  changed_fields?: string[];
};
type ReaderProps = AuthBoundary &
  Location & {
    token: string;
    spaceId: string;
    context: string;
    label: string;
    revisionApi?: Pick<IntelligenceApi, "signalRevisions">;
  };
const changes: Record<string, string> = {
  content: "正文",
  raw_content: "原始文件",
  title: "标题",
  deadline: "截止时间",
  eligibility: "资格要求",
  attachments: "附件",
  submission: "投标截止",
  budget: "预算",
  notice_kind: "公告类型",
  qualification: "资格条款",
  published_at: "发布日期",
  opening_time: "开标时间",
  buyer: "采购单位",
  page_no: "页码",
  text: "原文",
};
export function EvidenceReader(props: ReaderProps) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const region = useId();
  const close = useCallback(() => {
    setOpen(false);
    trigger.current?.focus();
  }, []);
  return (
    <>
      <button
        type="button"
        ref={trigger}
        aria-expanded={open}
        aria-controls={open ? region : undefined}
        className={secondaryClass}
        onClick={() => (open ? close() : setOpen(true))}
      >
        {props.label}
      </button>
      {open && (
        <EvidencePassage
          key={[
            props.spaceId,
            props.token,
            props.signalId,
            props.revisionId,
            props.spanId,
            props.attachmentId,
          ].join("/")}
          {...props}
          region={region}
          close={close}
        />
      )}
    </>
  );
}
export function EvidencePassage({
  revisionApi = intelligenceApi,
  token,
  spaceId,
  signalId,
  revisionId,
  spanId,
  attachmentId,
  context,
  close,
  region,
  ...boundary
}: ReaderProps & { close: () => void; region: string }) {
  const candidate = useCommercialRedesign();
  const [versions, setVersions] = useState<Version[] | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [chosen, choose] = useState("");
  const [openedBefore, setOpenedBefore] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null),
    expandButton = useRef<HTMLButtonElement>(null);
  const generation = useRef(0);
  const { perform } = useCommercialAction(boundary);
  const refresh = useCallback(async () => {
    const request = ++generation.current;
    const res = await perform(async (): Promise<Version[]> => {
      if (attachmentId) {
        const result = await commercialRequest<{ items: FileVersion[] }>(
          "/api/intelligence/signals/" +
            encodeURIComponent(signalId) +
            "/attachments",
          token,
        );
        const pin = result.items.find(
          (v) => v.id === attachmentId && v.signal_id === signalId,
        );
        if (!pin) return [];
        return result.items
          .filter((v) => v.signal_id === signalId && v.url === pin.url)
          .map((v) => ({
            id: v.id,
            version: v.version,
            url: v.url,
            title: v.filename,
            changes: v.changed_fields ?? [],
            parts: [{ id: v.id, text: v.text, page: v.page_no }],
          }))
          .sort((a, b) => b.version - a.version);
      }
      const rows = await revisionApi.signalRevisions(token, signalId);
      return rows
        .filter((v) => v.space_id === spaceId && v.id === signalId)
        .map((v) => ({
          id: v.revision_id,
          version: v.version,
          title: v.title,
          url: v.url,
          time: v.fetched_at,
          changes: v.changed_fields ?? [],
          parts: v.spans
            .filter((s) => s.revision_id === v.revision_id)
            .map((s) => ({ id: s.id, text: s.text, page: s.page_no })),
        }))
        .sort((a, b) => b.version - a.version);
    });
    if (request !== generation.current) return;
    const rows = res?.value ?? [],
      pinned = rows.find((v) => v.id === (attachmentId ?? revisionId));
    if (!pinned || (spanId && !pinned.parts.some((s) => s.id === spanId))) {
      setVersions(null);
      setUnavailable(true);
      if (
        expandButton.current &&
        document.activeElement === expandButton.current
      )
        close();
      return;
    }
    setUnavailable(false);
    setVersions(rows);
  }, [
    revisionApi,
    token,
    spaceId,
    signalId,
    revisionId,
    spanId,
    attachmentId,
    close,
    perform,
  ]);
  useEffect(() => {
    const counter = generation;
    const lifecycle = new AbortController();
    queueMicrotask(() => {
      if (!lifecycle.signal.aborted) void refresh();
    });
    function focus() {
      setVersions(null);
      setUnavailable(false);
      void refresh();
    }
    function visibility() {
      if (document.hidden) {
        generation.current++;
        setVersions(null);
      } else focus();
    }
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("focus", focus);
    return () => {
      lifecycle.abort();
      counter.current++;
      window.removeEventListener("focus", focus);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [refresh]);
  useEffect(() => {
    if (expanded) dialog.current?.showModal?.();
  }, [expanded]);
  const pin = versions?.find((v) => v.id === (attachmentId ?? revisionId));
  const active = chosen ? versions?.find((v) => v.id === chosen) : pin;
  const anchor = spanId
    ? pin?.parts.find((s) => s.id === spanId)
    : pin?.parts[0];
  function shrink() {
    dialog.current?.close?.();
    setExpanded(false);
    if (unavailable) close();
    else expandButton.current?.focus();
  }
  const status = unavailable
    ? "原文或指定段落当前不可读，请向资料负责人核对。"
    : "正在核对原文权限…";
  return (
    <aside
      id={region}
      className={
        styles.side + " my-2 rounded-md border border-slate-200 p-4 text-sm"
      }
      aria-label="证据侧阅"
      onKeyDown={(e) => {
        if (!expanded && e.key === "Escape") {
          e.stopPropagation();
          close();
        }
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <strong>{context}</strong>
        <button type="button" className={secondaryClass} onClick={close}>
          关闭原文
        </button>
      </div>
      {pin ? (
        <>
          <p>
            {pin.title} · 第 {pin.version} 版
            {anchor?.page ? " · 第 " + anchor.page + " 页" : ""}{" "}
            {spanId &&
              anchor &&
              " · 第 " + (pin.parts.indexOf(anchor) + 1) + " 段"}
          </p>
          <blockquote className="my-2 whitespace-pre-wrap break-words border-l-2 pl-3">
            {anchor?.text || "本版暂无可读段落"}
          </blockquote>
        </>
      ) : (
        <p role="status">{status}</p>
      )}
      {(pin || (openedBefore && !unavailable)) && (
        <button
          type="button"
          ref={expandButton}
          aria-disabled={!pin}
          className={secondaryClass}
          onClick={() => {
            if (!pin) return;
            setOpenedBefore(true);
            setExpanded(true);
            setVersions(null);
            setUnavailable(false);
            void refresh();
          }}
        >
          展开全文与版本
        </button>
      )}
      {expanded && (
        <dialog
          ref={dialog}
          aria-label="全文与版本"
          onCancel={(event) => {
            event.preventDefault();
            shrink();
          }}
          className={styles.dialog}
        >
          <header className="flex items-start justify-between gap-3">
            <div>
              <h3 className="text-xl font-semibold">全文与版本</h3>
              <p>{context}</p>
            </div>
            {candidate && active && pin && (
              <button
                type="button"
                className={secondaryClass}
                onClick={() => window.print()}
              >
                打印所选修订
              </button>
            )}
            <button
              autoFocus
              type="button"
              className={secondaryClass}
              onClick={shrink}
            >
              返回条款
            </button>
          </header>
          {active && pin ? (
            <>
              <label className="mt-4 block">
                可读修订
                <select
                  className={fieldClass}
                  value={active.id}
                  onChange={(e) => choose(e.target.value)}
                >
                  {versions?.map((v) => (
                    <option key={v.id} value={v.id}>
                      第 {v.version} 版{v.id === pin.id ? " · 本次引用" : ""}
                    </option>
                  ))}
                </select>
              </label>
              <h4 className="mt-4 font-semibold">{active.title}</h4>
              <p className="break-all">{active.url}</p>
              {active.version === 1 ? (
                <p>初始公布</p>
              ) : active.changes.length ? (
                <details className="my-2">
                  <summary>查看本版变更</summary>
                  <p>
                    {Array.from(
                      new Set(
                        active.changes.map((k) => changes[k] ?? "其他公告信息"),
                      ),
                    ).join("、")}
                  </p>
                </details>
              ) : (
                <p>本版未登记变更字段</p>
              )}
              {active.id !== pin.id && (
                <details>
                  <summary>对照本次引用（第 {pin.version} 版）</summary>
                  <blockquote className="whitespace-pre-wrap">
                    {anchor?.text}
                  </blockquote>
                </details>
              )}
              {active.parts.map((s, i) => (
                <div key={s.id} className={styles.text + " my-4"}>
                  <small>
                    {s.page ? "第 " + s.page + " 页" : "第 " + (i + 1) + " 段"}
                    {s.id === anchor?.id ? " · 引用位置" : ""}
                  </small>
                  <p className="whitespace-pre-wrap break-words">{s.text}</p>
                </div>
              ))}
            </>
          ) : (
            <p role="status">
              {versions && chosen && !active
                ? "该修订已不在当前可读范围。"
                : status}
            </p>
          )}
        </dialog>
      )}
      {candidate &&
        expanded &&
        createPortal(
          <article className={styles.printEvidence} aria-label="所选修订打印件">
            {active && pin ? (
              <>
                <h1>{active.title}</h1>
                <p>{context}</p>
                <p>
                  打印版本 · 第 {active.version} 版　
                  {active.id === pin.id
                    ? "本次引用"
                    : "历史对照，本次引用第 " + pin.version + " 版"}
                </p>
                <p>来源 · {active.url}</p>
                {active.parts.map((part, i) => (
                  <section key={part.id}>
                    <h2>
                      第 {i + 1} 段
                      {part.page ? " · 第 " + part.page + " 页" : ""}
                      {part.id === anchor?.id ? " · 引用位置" : ""}
                    </h2>
                    <p>{part.text}</p>
                  </section>
                ))}
              </>
            ) : (
              <p>当前修订尚无可打印的授权正文。</p>
            )}
          </article>,
          document.body,
        )}
    </aside>
  );
}
