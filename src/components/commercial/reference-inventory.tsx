"use client";

import { useEffect, useId, useRef, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { Board } from "./r22-bids-data";
import type { TeamPanelProps } from "./r21-shared";
import styles from "./reference-inventory.module.css";

type Props = Pick<TeamPanelProps, "token" | "lang"> & {
  oid: string;
  board: Board;
  dirty: boolean;
  invalidate: (status: number, code?: string) => void;
};
const sources = ["notice", "formal"] as const;
type Source = (typeof sources)[number];
const reasons = ["missing", "conflict", "unsupported"] as const;
type Reason = (typeof reasons)[number];
type Plan = {
  source: Source;
  revision: number;
  basis: string;
  plan_id: string;
  mapped: number;
  eligible: number;
  blocked: number;
  reasons: Partial<Record<Reason, number>>;
};
type Inventory = Plan & { references: string[] };
const digest = (v: unknown) =>
  typeof v === "string" && /^[0-9a-f]{64}$/.test(v);
const count = (v: number) => Number.isSafeInteger(v) && v >= 0;

function valid(result: Inventory, source: Source, board: Board) {
  return (
    result &&
    result.source === source &&
    count(result.revision) &&
    result.revision === board.revision &&
    digest(result.basis) &&
    result.basis === board.basis &&
    digest(result.plan_id) &&
    [result.eligible, result.mapped, result.blocked].every(count) &&
    result.mapped <= result.eligible &&
    !!result.reasons &&
    typeof result.reasons === "object" &&
    !Array.isArray(result.reasons) &&
    Object.entries(result.reasons).every(
      ([key, n]) => reasons.includes(key as Reason) && count(n),
    ) &&
    Object.values(result.reasons).reduce((total, n) => total + n, 0) ===
      result.blocked &&
    Array.isArray(result.references) &&
    result.references.length === result.mapped &&
    result.references.every(digest) &&
    new Set(result.references).size === result.mapped
  );
}

// The owner-only parent unmounts this view on account, board, visibility or edit changes.
export function ReferenceInventory({
  oid,
  board,
  token,
  lang,
  dirty,
  invalidate,
}: Props) {
  const t = (cn: string, en: string) => (lang === "en" ? en : cn);
  const labels = {
    notice: t("公告与附件", "Notices and attachments"),
    formal: t("正式响应", "Formal responses"),
  };
  const issues = {
    missing: t("资料缺失", "Missing"),
    conflict: t("内容冲突", "Conflicting"),
    unsupported: t("暂不支持", "Unsupported"),
  };
  const section = useRef<HTMLElement>(null);
  const current = useRef<AbortController | null>(null);
  const note = useId();
  const [source, setSource] = useState<Source>();
  const [plan, setPlan] = useState<Plan>();
  const [confirmed, setConfirmed] = useState(false);
  const [phase, setPhase] = useState<
    "idle" | "loading" | "saving" | "saved" | "error"
  >("idle");
  const busy = phase === "loading" || phase === "saving";
  useEffect(() => () => current.current?.abort(), []);
  const visible = () =>
    !document.hidden && section.current?.closest("details")?.open;
  async function check(kind: Source, write = false) {
    if (current.current || !visible()) return;
    if (
      write &&
      (!confirmed ||
        dirty ||
        !plan ||
        kind !== plan.source ||
        plan.mapped >= plan.eligible)
    )
      return;
    const controller = new AbortController();
    current.current = controller;
    const live = () => !controller.signal.aborted && visible();
    // The action row disappears during a write. Keep keyboard focus in this source.
    if (write)
      section.current
        ?.querySelector<HTMLButtonElement>('button[aria-pressed="true"]')
        ?.focus();
    setSource(kind);
    setPlan(undefined);
    setConfirmed(false);
    setPhase(write ? "saving" : "loading");
    try {
      const result = await commercialRequest<Inventory>(
        projectPath(oid) + "/reference-inventory?source=" + kind,
        token,
        {
          cache: "no-store",
          signal: controller.signal,
          ...(write && plan
            ? sendJSON({
                plan_id: plan.plan_id,
                expected_revision: plan.revision,
              })
            : { method: "GET" }),
        },
      );
      if (!live()) return;
      if (!valid(result, kind, board))
        throw new CommercialApiError(409, { code: "reference_changed" });
      const {
        source,
        revision,
        basis,
        plan_id,
        mapped,
        eligible,
        blocked,
        reasons,
      } = result;
      setPlan({
        source,
        revision,
        basis,
        plan_id,
        mapped,
        eligible,
        blocked,
        reasons,
      });
      setPhase(write ? "saved" : "idle");
    } catch (err) {
      if (!live()) return;
      setPhase("error");
      if (
        err instanceof CommercialApiError &&
        [401, 403, 404, 409, 410].includes(err.status)
      )
        invalidate(err.status, err.code);
    } finally {
      if (current.current === controller) current.current = null;
    }
  }
  const left = plan ? plan.eligible - plan.mapped : 0;
  const title = t("复核其他引用来源", "Review other reference sources");
  return (
    <section
      ref={section}
      className={styles.inventory}
      aria-label={title}
      aria-busy={busy}
    >
      <strong>{title}</strong>
      <div className={styles.sources}>
        {sources.map((kind) => (
          <button
            key={kind}
            type="button"
            aria-pressed={source === kind}
            aria-disabled={busy}
            onClick={() => void check(kind)}
          >
            {labels[kind]}
          </button>
        ))}
      </div>
      {busy && (
        <p role="status">
          {phase === "saving"
            ? t("正在写入测试映射…", "Saving test mappings…")
            : t("正在核对来源…", "Checking source…")}
        </p>
      )}
      {phase === "error" && (
        <p role="alert">
          {t(
            "无法确认结果，请重新选择来源核对。",
            "Result unavailable. Select the source again to check.",
          )}
        </p>
      )}
      {plan && (
        <>
          <p role="status">
            {labels[plan.source]} ·{" "}
            {phase === "saved"
              ? t(
                  "测试映射已复核，正式数据未变。",
                  "Test mappings checked. Live data is unchanged.",
                )
              : plan.eligible + plan.blocked === 0
                ? t("暂无可核对的引用。", "No references to review.")
                : t("复核完成", "Review complete")}
          </p>
          <dl className={styles.totals}>
            {(
              [
                [t("已映射", "Mapped"), plan.mapped],
                [t("可新增", "Unmapped"), left],
                [t("待核", "Needs review"), plan.blocked],
              ] as const
            ).map(([title, n]) => (
              <div key={title}>
                <dt>{title}</dt>
                <dd>{n}</dd>
              </div>
            ))}
          </dl>
          {plan.blocked > 0 && (
            <p className={styles.issues}>
              {reasons
                .filter((key) => plan.reasons[key])
                .map((key) => issues[key] + " " + plan.reasons[key])
                .join(" · ")}
              {t("。", ". ")}
              {t(
                "请在来源处核实，待核条目将跳过。",
                "Check the source. Unresolved entries will be skipped.",
              )}
            </p>
          )}
          {left > 0 && (
            <>
              <p id={note}>
                {dirty
                  ? t(
                      "请先保存当前编辑，再重新复核。",
                      "Save current edits and review again.",
                    )
                  : t(
                      "每批最多 80 条，仅写入所选来源的测试映射。",
                      "Up to 80 test mappings per batch for the selected source only.",
                    )}
              </p>
              <div className={styles.actions}>
                <label>
                  <input
                    type="checkbox"
                    disabled={dirty}
                    checked={confirmed}
                    onChange={(e) => setConfirmed(e.currentTarget.checked)}
                  />
                  {labels[plan.source]} ·{" "}
                  {t("确认使用隔离测试库", "Confirm isolated test database")}
                </label>
                <button
                  type="button"
                  aria-describedby={note}
                  disabled={dirty || !confirmed}
                  onClick={() => void check(plan.source, true)}
                >
                  {t(
                    "写入来源测试映射，最多 ",
                    "Add source test mappings, up to ",
                  )}
                  {Math.min(80, left)}
                  {t(" 条", "")}
                </button>
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}
