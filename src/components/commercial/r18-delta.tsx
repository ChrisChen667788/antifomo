"use client";
import { useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import {
  useCommercialAction,
  type AuthBoundary,
} from "./use-commercial-action";
import { secondaryClass } from "./ui";
import styles from "./r17-delivery.module.css";

const reasons = {
  scope: "范围",
  assignment: "责任与排期",
  criteria: "验收口径",
  source: "依据",
  progress: "状态与实测",
  confirmation: "验收记录",
  visible: "本次可见",
  revision: "条目版次",
};
const actions = {
  scope: "核对范围",
  measure: "补测或核对口径",
  receipt: "核实签收",
  checked: "当前已核",
};
type Next = keyof typeof actions;
type Summary = {
  previous: number;
  current: number;
  totals: Record<Next | "visible" | "changed", number>;
};
type Report = Summary & {
  rows: { id: string; changes: (keyof typeof reasons)[]; next: Next }[];
};

export function summaryFile({ previous, current, totals: t }: Summary) {
  return [
    "交付复核数量摘要 · 仅当前可见条目",
    "第 " + previous + " 版 → 第 " + current + " 版",
    "本次可见 " + t.visible + " 项，变化或首次可见 " + t.changed + " 项",
    ...Object.entries(actions).map(
      ([key, value]) => value + " " + t[key as Next] + " 项",
    ),
    "按导出时的权限重新计算。内部复核使用，不能用于证明客户验收。",
  ].join("\n");
}

type Props = AuthBoundary & {
  base: string;
  token: string;
  revision: number;
  items: { id: string; title: string }[];
  jump: (id: string) => void;
};
export function RevisionCheck({
  base,
  token,
  revision,
  items,
  jump,
  ...auth
}: Props) {
  const { busy, error, perform } = useCommercialAction(auth);
  const [prior, select] = useState(String(revision - 1)),
    [report, show] = useState<Report | null>(null);
  const [filter, choose] = useState("changes"),
    [notice, say] = useState("");
  const epoch = useRef(0);
  useEffect(() => {
    const invalidate = () => {
      epoch.current += 1;
    };
    const hide = () => {
      invalidate();
      show(null);
      say("");
    };
    window.addEventListener("blur", hide);
    return () => {
      invalidate();
      window.removeEventListener("blur", hide);
    };
  }, [base, token, revision]);
  if (revision < 2 || !items.length) return null;
  const valid = /^[1-9]\d*$/.test(prior) && Number(prior) < revision;
  async function load(download: boolean) {
    if (!valid || busy) return;
    const id = ++epoch.current;
    const prev = Number(prior);
    say("");
    show(null);
    const path =
      base +
      "/review-delta?previous=" +
      prev +
      "&expected=" +
      revision +
      "&summary_only=" +
      download;
    const response = await perform(() =>
      commercialRequest<Report>(path, token),
    );
    if (epoch.current !== id || !response) return;
    const data = response.value;
    if (data.current !== revision || data.previous !== prev) {
      say("版本不匹配，请刷新项目。");
      return;
    }
    if (!data.totals.visible) {
      say("当前无可复核条目，请核对权限与来源。");
      return;
    }
    if (!download) {
      show(data);
      return;
    }
    const link = document.createElement("a");
    const url = URL.createObjectURL(
      new Blob([summaryFile(data)], { type: "text/plain;charset=utf-8" }),
    );
    link.href = url;
    link.download = "delivery-review-" + prev + "-" + revision + ".txt";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    say("已按最新可见范围导出数量。再次比较可查看明细。");
  }
  const visible = report?.rows.filter(
    (r) =>
      filter === "all" ||
      (filter === "changes" ? !!r.changes.length : r.next === filter),
  );
  return (
    <details className={styles.panel}>
      <summary>交付差异复核 · 当前第 {revision} 版</summary>
      <div className={styles.bar}>
        <label>
          对照版次{" "}
          <input
            className={styles.selector}
            type="number"
            min={1}
            max={revision - 1}
            value={prior}
            disabled={busy}
            onChange={(e) => {
              select(e.target.value);
              show(null);
              say("");
            }}
          />
        </label>
        <button
          className={secondaryClass}
          type="button"
          disabled={!valid || busy}
          onClick={() => void load(false)}
        >
          比较两版
        </button>
        <button
          className={styles.action}
          type="button"
          disabled={!valid || busy}
          onClick={() => void load(true)}
        >
          重新核验并导出数量
        </button>
      </div>
      <p className={styles.muted}>
        仅比较当前可见条目。首次可见也可能源于权限变化，导出不含标题、原文和人员信息。
      </p>
      {!valid && (
        <p className={styles.late}>请输入 1 到 {revision - 1} 之间的整数。</p>
      )}
      {error && (
        <p role="alert" className={styles.late}>
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {report && (
        <>
          <div className={styles.options}>
            {Object.entries({ changes: "有差异", ...actions, all: "全部" }).map(
              ([key, label]) => (
                <button
                  type="button"
                  aria-pressed={filter === key}
                  key={key}
                  onClick={() => choose(key)}
                >
                  {label}{" "}
                  {key === "changes"
                    ? report.totals.changed
                    : key === "all"
                      ? report.totals.visible
                      : report.totals[key as Next]}
                </button>
              ),
            )}
          </div>
          {!visible?.length && (
            <p className={styles.muted}>本组没有待查看条目。</p>
          )}
          {visible?.map((r) => {
            const item = items.find((i) => i.id === r.id);
            return item ? (
              <div className={styles.line} key={r.id}>
                <div className={styles.bar}>
                  <button
                    type="button"
                    className={styles.action}
                    onClick={() => jump(r.id)}
                  >
                    {item.title}
                  </button>
                  <span>{actions[r.next]}</span>
                </div>
                <div className={styles.muted}>
                  {r.changes.map((k) => reasons[k]).join("、") || "未见差异"}
                </div>
              </div>
            ) : (
              <p key={r.id}>可见范围变化，请刷新项目。</p>
            );
          })}
        </>
      )}
    </details>
  );
}
