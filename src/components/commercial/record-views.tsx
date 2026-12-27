"use client";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { stageLabels } from "./business-shared";
import { CommercialIcon } from "./icons";
import styles from "./record-views.module.css";

const times = {
  all: "全部期限",
  overdue: "已过跟进时间",
  soon: "未来 24 小时",
  week: "未来 7 天",
  unset: "未定时间",
};
export type WindowFilter = keyof typeof times;
export function inWindow(when: number, due: WindowFilter, now: number) {
  if (due === "all") return true;
  if (!Number.isFinite(when)) return due === "unset";
  if (due === "unset") return false;
  if (due === "overdue") return when < now;
  return when >= now && when <= now + (due === "soon" ? 1 : 7) * 86400000;
}
export function useFilterClock(enabled: boolean) {
  const [now, set] = useState(() => Date.now());
  useEffect(() => {
    if (!enabled) return;
    const check = () => set(Date.now());
    const timer = window.setInterval(check, 30000);
    const first = window.setTimeout(check, 0);
    document.addEventListener("visibilitychange", check);
    return () => {
      clearInterval(timer);
      clearTimeout(first);
      document.removeEventListener("visibilitychange", check);
    };
  }, [enabled]);
  return now;
}
const identities = {
  strong: "有强标识",
  candidate: "待核对",
  merged: "已合并",
};
const orders = { due: "跟进时间升序", client: "客户名称" };
type Filter = {
  mine: boolean;
  due: WindowFilter;
  stage: string;
  order: string;
  compact: boolean;
};
const canonical = (f: Filter) =>
  JSON.stringify([f.mine, f.due, f.stage, f.order, f.compact]);
function parse(raw: string, customers: boolean): Filter | undefined {
  try {
    const values: unknown = JSON.parse(raw);
    if (!Array.isArray(values) || values.length !== 5) return;
    const [mine, due, stage, order, compact] = values;
    if (
      typeof mine !== "boolean" ||
      typeof compact !== "boolean" ||
      typeof due !== "string" ||
      !Object.hasOwn(times, due) ||
      typeof stage !== "string" ||
      (stage !== "" &&
        !Object.hasOwn(customers ? identities : stageLabels, stage)) ||
      typeof order !== "string" ||
      (order !== "" && !Object.hasOwn(orders, order)) ||
      (customers && (due !== "all" || order !== ""))
    )
      return;
    return { mine, due: due as WindowFilter, stage, order, compact };
  } catch {
    return;
  }
}
function describe(f: Filter, customers: boolean) {
  const labels: Record<string, string> = customers ? identities : stageLabels;
  return [
    f.mine ? "由我负责" : "所有负责人",
    labels[f.stage],
    f.due !== "all" && times[f.due],
    orders[f.order as keyof typeof orders],
    f.compact && "紧凑行",
  ]
    .filter(Boolean)
    .join(" · ");
}
const event = "antifomo:records:pins";
function subscribe(cb: () => void) {
  window.addEventListener("storage", cb);
  window.addEventListener(event, cb);
  return () => {
    window.removeEventListener("storage", cb);
    window.removeEventListener(event, cb);
  };
}
// One immutable key per combination. No queries, customer IDs, free text or records.
function snapshot(prefix: string) {
  try {
    return JSON.stringify(
      Object.keys(window.localStorage)
        .filter(
          (k) =>
            k.startsWith(prefix) &&
            k.length <= prefix.length + 96 &&
            localStorage.getItem(k) === "1",
        )
        .map((k) => k.slice(prefix.length))
        .sort(),
    );
  } catch {
    return null;
  }
}
export function RecordViews({
  space,
  user,
  customers,
  filter,
  query,
  apply,
  setMine,
  setDue,
}: {
  space: string;
  user: string;
  customers: boolean;
  filter: Filter;
  query: string;
  apply: (f: Filter) => void;
  setMine: (mine: boolean) => void;
  setDue: (due: WindowFilter) => void;
}) {
  const prefix =
    "antifomo:records:v1:" +
    [space, user, customers ? "clients" : "deals"]
      .map(encodeURIComponent)
      .join(":") +
    ":";
  const stored = useSyncExternalStore(
    subscribe,
    () => snapshot(prefix),
    () => null,
  );
  const list: string[] = stored === null ? [] : JSON.parse(stored);
  const pinned = list
    .map((raw) => parse(raw, customers))
    .filter(
      (entry): entry is Filter => !!entry && list.includes(canonical(entry)),
    );
  const matches = pinned.some((f) => canonical(f) === canonical(filter));
  const [message, setMessage] = useState("");
  const summary = useRef<HTMLElement>(null);
  function update(f: Filter, remove: boolean) {
    const key = prefix + canonical(f);
    if (!space || !user || !parse(canonical(f), customers)) return;
    try {
      if (remove) localStorage.removeItem(key);
      else localStorage.setItem(key, "1");
      window.dispatchEvent(new Event(event));
      setMessage(
        remove
          ? "已取消固定，当前筛选保持不变。"
          : "已固定在本机，搜索词仅本次有效。",
      );
      if (remove) summary.current?.focus();
    } catch {
      setMessage("浏览器禁止保存或空间已满，当前筛选仍可使用。");
    }
  }
  return (
    <div className={styles.line}>
      <button
        type="button"
        aria-pressed={filter.mine}
        onClick={() => setMine(!filter.mine)}
      >
        由我负责
      </button>
      {!customers && (
        <select
          aria-label="跟进时间范围"
          className="cu-field"
          value={filter.due}
          onChange={(e) => setDue(e.target.value as WindowFilter)}
        >
          {Object.entries(times).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      )}
      <details className={styles.menu} onToggle={() => setMessage("")}>
        <summary ref={summary}>
          <CommercialIcon name="filter" size={15} />
          我的视图{pinned.length > 0 && " (" + pinned.length + ")"}
        </summary>
        <div className={styles.panel}>
          <div className={styles.row}>
            <span>{describe(filter, customers)}</span>
            <button
              type="button"
              disabled={matches || stored === null}
              onClick={() => update(filter, false)}
            >
              {matches ? "已固定" : "固定当前条件"}
            </button>
          </div>
          <small>
            只在此浏览器为当前账号和空间保存筛选、排序与行距。搜索词不保存，应用视图时会清空搜索。
          </small>
          {pinned.map((f) => (
            <div className={styles.row} key={canonical(f)}>
              <button
                type="button"
                onClick={() => {
                  apply(f);
                  setMessage("已应用固定条件。");
                }}
              >
                {describe(f, customers)}
              </button>
              <button
                type="button"
                aria-label={"取消固定 " + describe(f, customers)}
                onClick={() => update(f, true)}
              >
                取消固定
              </button>
            </div>
          ))}
          <small aria-live="polite">
            {stored === null ? "无法访问浏览器存储，仍可临时筛选。" : message}
          </small>
        </div>
      </details>
      {pinned.length > 0 && (
        <small>
          {matches && !query
            ? "已固定的条件"
            : matches
              ? "临时搜索 · 固定条件未变"
              : "临时筛选 · 未覆盖固定视图"}
        </small>
      )}
    </div>
  );
}
