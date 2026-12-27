"use client";
import { useState, useRef } from "react";
import { decodeViews, maxViews, sameView, type DailyView } from "./daily-views";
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
  const summary = useRef<HTMLElement>(null);
  function store(next: DailyView[], feedback: string) {
    const serialized = JSON.stringify(
      next.map(({ order, category, alert }) => ({ order, category, alert })),
    );
    try {
      if (!next.length) window.sessionStorage.removeItem(storageKey);
      else window.sessionStorage.setItem(storageKey, serialized);
      setViews(next);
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
      <div className={styles.line}>
        <span>
          {t("当前", "Current")} · {describe(current)}
        </span>
        <button
          type="button"
          disabled={busy || duplicate || views.length >= maxViews}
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
              disabled={busy || sameView(v, current) || incompatible}
              onClick={() => {
                say("");
                apply(v);
              }}
            >
              {sameView(v, current) ? t("使用中", "Active") : t("切换", "Use")}
            </button>
            <button
              type="button"
              disabled={busy}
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
      <small role="status">{message}</small>
    </details>
  );
}
