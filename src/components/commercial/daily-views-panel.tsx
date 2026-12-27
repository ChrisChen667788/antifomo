"use client";
import { useState, useRef, useCallback, useEffect } from "react";
import {
  decodeViews,
  maxViews,
  sameView,
  type DailyView,
  type ScopeDelta,
} from "./daily-views";
import styles from "./daily-views.module.css";
type Props = {
  lang: "zh" | "en";
  storageKey: string;
  current: DailyView;
  busy: boolean;
  adjustable: boolean;
  alerts: string[];
  describe: (view: DailyView) => string;
  apply: (view: DailyView) => void;
  preview: (
    view: DailyView,
    signal: AbortSignal,
  ) => ScopeDelta | Promise<ScopeDelta>;
  basis: string;
};
export function DailyViews({
  lang,
  storageKey,
  current,
  busy,
  adjustable,
  alerts,
  describe,
  apply,
  preview,
  basis,
}: Props) {
  const t = (zh: string, en: string) => (lang === "en" ? en : zh);
  const [views, setViews] = useState<DailyView[]>(() => {
    try {
      return decodeViews(window.sessionStorage.getItem(storageKey), alerts);
    } catch {
      return [];
    }
  });
  const [message, say] = useState("");
  // An explicit transfer, never shared storage. A received view is inert until accepted.
  const channel = useRef<BroadcastChannel | null>(null);
  const [received, receive] = useState<{ key: string; payload: string }>();
  const incoming =
    received?.key === storageKey ? decodeViews(received.payload, alerts) : [];
  const additions = incoming.filter(
    (view) => !views.some((existing) => sameView(existing, view)),
  );
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    let bus: BroadcastChannel;
    try {
      bus = new BroadcastChannel(storageKey);
    } catch {
      return;
    }
    channel.current = bus;
    bus.onmessage = (event) => {
      if (
        typeof event.data === "string" &&
        event.data.length <= 2048 &&
        channel.current === bus
      )
        receive({ key: storageKey, payload: event.data });
    };
    return () => {
      channel.current = null;
      bus.onmessage = null;
      bus.close();
    };
  }, [storageKey]);
  function broadcast() {
    try {
      if (!channel.current) throw new Error();
      channel.current.postMessage(JSON.stringify(views));
      say(
        t(
          "已发送给同一浏览器中正在查看本队列的标签页。",
          "Sent to other tabs showing this queue in this browser.",
        ),
      );
    } catch {
      say(
        t(
          "浏览器不支持跨标签页传递，视图仍保留在此处。",
          "Tab transfer is unavailable. Your views remain here.",
        ),
      );
    }
  }
  const summary = useRef<HTMLElement>(null);
  const request = useRef<AbortController | null>(null);
  const focusCancel = useCallback(
    (button: HTMLButtonElement | null) => button?.focus(),
    [],
  );
  useEffect(() => () => request.current?.abort(), [basis]);
  const [target, setTarget] = useState<{
    basis: string;
    view: DailyView;
    diff?: ScopeDelta;
    failed?: boolean;
  }>();
  // Invalidate the preview permanently on a scope change. An earlier fetch
  // can finish after abort, and returning to the same filters reuses the basis.
  if (target && target.basis !== basis) setTarget(undefined);
  const active = target?.basis === basis ? target : undefined;
  function cancel() {
    request.current?.abort();
    setTarget(undefined);
    summary.current?.focus();
  }
  function inspect(view: DailyView) {
    say("");
    const next = { basis, view };
    setTarget(next);
    const accept = (diff: ScopeDelta) =>
      setTarget((old) => (old === next ? { ...next, diff } : old));
    const fail = () =>
      setTarget((old) => (old === next ? { ...next, failed: true } : old));
    try {
      request.current?.abort();
      request.current = new AbortController();
      const diff = preview(view, request.current.signal);
      if (diff instanceof Promise) void diff.then(accept, fail);
      else accept(diff);
    } catch {
      fail();
    }
  }
  function store(next: DailyView[], feedback: string) {
    const serialized = JSON.stringify(
      next.map(({ order, category, alert }) => ({ order, category, alert })),
    );
    try {
      if (!next.length) window.sessionStorage.removeItem(storageKey);
      else window.sessionStorage.setItem(storageKey, serialized);
      setViews(next);
      receive(undefined);
      say(feedback);
    } catch {
      say(
        t(
          "浏览器不允许保存，本次操作未生效。",
          "Browser storage is unavailable. No changes saved.",
        ),
      );
    }
  }
  const duplicate = views.some((v) => sameView(v, current));
  return (
    <details
      className={styles.views}
      onKeyDown={(e) => {
        if (e.key === "Escape" && !e.nativeEvent.isComposing) {
          e.preventDefault();
          e.stopPropagation();
          if (active) {
            cancel();
            return;
          }
          e.currentTarget.open = false;
          summary.current?.focus();
        }
      }}
    >
      <summary ref={summary}>
        {t("个人视图", "Personal views")} · {views.length}/{maxViews}
      </summary>
      <small>
        {t(
          "仅在本标签页保存排序、本页分类与提醒类型。切换排序从首页开始。",
          "Only order, page category and alert are saved in this tab. Changing order starts on page one.",
        )}
      </small>
      {views.length > 0 && (
        <button type="button" disabled={busy || !!active} onClick={broadcast}>
          {t("发送视图给其他标签页", "Send views to other tabs")}
        </button>
      )}
      {additions.length > 0 && (
        <div className={styles.line}>
          <span role="status">
            {t("其他标签页发来", "From another tab")} ·{" "}
            {additions.map(describe).join(" / ")}
          </span>
          {additions.length + views.length <= maxViews ? (
            <button
              type="button"
              disabled={busy || !!active}
              onClick={() =>
                store(
                  [...views, ...additions],
                  t(
                    "已合并，当前筛选不变。",
                    "Merged. The active filters have not changed.",
                  ),
                )
              }
            >
              {t("合并视图", "Merge views")}
            </button>
          ) : (
            <small>
              {t(
                "视图超过六组，未合并。请精简后重新发送。",
                "More than six views. Reduce the selection and send again.",
              )}
            </small>
          )}
          <button type="button" onClick={() => receive(undefined)}>
            {t("忽略", "Ignore")}
          </button>
        </div>
      )}
      <div className={styles.line}>
        <span>
          {t("当前", "Current")} · {describe(current)}
        </span>
        <button
          type="button"
          disabled={busy || !!active || duplicate || views.length >= maxViews}
          onClick={() =>
            store([...views, current], t("视图已保存", "View saved"))
          }
        >
          {duplicate
            ? t("已保存", "Saved")
            : views.length >= maxViews
              ? t("已达上限", "Limit reached")
              : t("保存当前视图", "Save current view")}
        </button>
      </div>
      {views.map((v) => {
        const name = describe(v);
        const incompatible = !adjustable && v.order !== current.order;
        return (
          <div className={styles.line} key={JSON.stringify(v)}>
            <span>
              {name}
              {incompatible && (
                <small>
                  {t("当前范围不支持此排序", "Order unavailable in this range")}
                </small>
              )}
            </span>
            <button
              type="button"
              aria-label={t("切换到", "Use") + " " + name}
              disabled={
                busy || !!active || sameView(v, current) || incompatible
              }
              onClick={() => inspect(v)}
            >
              {sameView(v, current) ? t("使用中", "Active") : t("切换", "Use")}
            </button>
            <button
              type="button"
              disabled={busy || !!active}
              aria-label={t("移除视图", "Remove view") + " " + name}
              onClick={() => {
                store(
                  views.filter((x) => x !== v),
                  t(
                    "已移除视图，当前结果未变。",
                    "View removed. Results unchanged.",
                  ),
                );
                summary.current?.focus();
              }}
            >
              {t("移除", "Remove")}
            </button>
          </div>
        );
      })}
      {active && (
        <div
          role="group"
          aria-label={t("视图变更预览", "View preview")}
          className={styles.preview}
        >
          <strong>
            {describe(current)} → {describe(active.view)}
          </strong>
          <p role="status">
            {active.failed
              ? t(
                  "无法核对，已保留原视图。",
                  "Preview unavailable. Current view kept.",
                )
              : !active.diff
                ? t("正在核对视图…", "Checking view…")
                : t(
                    "新增 " +
                      active.diff.added +
                      " · 移除 " +
                      active.diff.removed +
                      " · 共同项目相对位置改变 " +
                      active.diff.moved,
                    "Added " +
                      active.diff.added +
                      " · Removed " +
                      active.diff.removed +
                      " · Reordered among shared projects " +
                      active.diff.moved,
                  )}
          </p>
          {active.diff && (
            <small>
              {current.order === active.view.order
                ? t("仅比较当前页。", "Current page only.")
                : t(
                    "比较当前页与新排序的第一页，应用时重新核对。",
                    "Current page vs the new first page. Checked again on apply.",
                  )}{" "}
              {active.diff.partial && t("结果不完整。", "Partial results.")}
            </small>
          )}
          <div className={styles.line}>
            <button ref={focusCancel} type="button" onClick={cancel}>
              {t("取消预览", "Cancel preview")}
            </button>
            {active.diff && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  cancel();
                  apply(active.view);
                }}
              >
                {t("应用视图", "Apply view")}
              </button>
            )}
          </div>
        </div>
      )}
      <small role="status">{message}</small>
    </details>
  );
}
