"use client";
import { useEffect, useRef, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import styles from "./reference-migration.module.css";

type Action = "freeze" | "activate" | "rollback";
type State = {
  mode: "legacy" | "bound" | "frozen";
  revision: number;
  ready: boolean;
  backup_verified: boolean;
  sources: Record<
    string,
    { eligible: number; mapped: number; blocked: number }
  >;
};
export function ReferenceControl({
  oid,
  token,
  english,
  disabled,
  invalidate,
}: {
  oid: string;
  token: string;
  english: boolean;
  disabled: boolean;
  invalidate: (status: number, code?: string) => void;
}) {
  const t = (cn: string, en: string) => (english ? en : cn);
  const [state, setState] = useState<State>();
  const [intent, setIntent] = useState<Action>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const reload = useRef<HTMLButtonElement>(null);
  useEffect(() => () => pending.current?.abort(), []);
  async function run(action?: Action) {
    if (pending.current || disabled || (action && !state)) return;
    const abort = new AbortController();
    pending.current = abort;
    setBusy(true);
    setIntent(undefined);
    setError(false);
    try {
      const value = await commercialRequest<State>(
        projectPath(oid) + "/reference-control",
        token,
        {
          cache: "no-store",
          ...(action
            ? sendJSON({
                action,
                expected_revision: state!.revision,
                idempotency_key: crypto.randomUUID(),
              })
            : {}),
          signal: abort.signal,
        },
      );
      if (!abort.signal.aborted) setState(value);
    } catch (reason) {
      if (abort.signal.aborted) return;
      setState(undefined);
      setError(true);
      if (
        reason instanceof CommercialApiError &&
        [401, 403, 404].includes(reason.status)
      )
        invalidate(reason.status, reason.code);
    } finally {
      if (!abort.signal.aborted) {
        pending.current = null;
        setBusy(false);
        if (action) requestAnimationFrame(() => reload.current?.focus());
      }
    }
  }
  const mode = {
    legacy: t("兼容模式", "Legacy"),
    bound: t("引用复核", "Bound review"),
    frozen: t("暂停写入", "Writes paused"),
  };
  const labels = {
    freeze: t("冻结正式响应", "Freeze responses"),
    activate: t("启用引用复核", "Enable bound review"),
    rollback: t("恢复兼容模式", "Restore legacy mode"),
  };
  const notes = {
    freeze: t(
      "本项目所有标包将暂时只读。请先让其他成员保存草稿。",
      "All response books in this project will become read-only. Ask contributors to save drafts first.",
    ),
    activate: t(
      "复核通过时必须核对原文及证明引用。其他成员需要刷新标包。",
      "Acceptance will require verified references. Reviewers must refresh their books.",
    ),
    rollback: t(
      "将恢复兼容写入，保留已有记录和引用。",
      "Legacy writes will resume. Prior reviews and references will be retained.",
    ),
  };
  const sources: Record<string, string> = {
    bid: t("标包", "Lots"),
    notice: t("公告", "Notices"),
    formal: t("正式响应", "Responses"),
  };
  return (
    <section
      aria-label={t("项目读写切换", "Project cutover")}
      className={styles.control}
      aria-busy={busy}
    >
      <div className={styles.actions}>
        <strong>{t("正式响应模式", "Response mode")}</strong>
        <button
          type="button"
          ref={reload}
          disabled={busy || disabled}
          onClick={() => void run()}
        >
          {state
            ? t("重新核对", "Recheck")
            : t("检查切换条件", "Check readiness")}
        </button>
      </div>
      <span role="status">
        {busy ? t("核对中…", "Checking…") : state ? mode[state.mode] : null}
      </span>
      {error && (
        <p role="alert">
          {t(
            "无法确认当前模式，请重新核对。",
            "Unable to confirm the current mode. Check again.",
          )}
        </p>
      )}
      {state && (
        <>
          {state.mode === "frozen" && (
            <>
              <p>
                {state.backup_verified
                  ? t(
                      "已核对恢复副本和项目历史。",
                      "Restored copy matches project history.",
                    )
                  : t(
                      "请完成三类映射，再由运维核对冻结后的恢复副本。未核实前无法启用。",
                      "Complete all mappings and verify a restored copy made after freezing. Activation is blocked until verified.",
                    )}
              </p>
              <dl className={styles.totals}>
                {Object.entries(state.sources).map(([key, s]) => (
                  <div key={key}>
                    <dt>{sources[key]}</dt>
                    <dd>
                      {s.mapped} / {s.eligible}
                    </dd>
                    <dt>{t("待核", "Blocked")}</dt>
                    <dd>{s.blocked}</dd>
                  </div>
                ))}
              </dl>
              {state.sources.formal?.mapped === 0 && (
                <p>
                  {t(
                    "至少需要一条可用的正式响应引用。",
                    "At least one mapped formal reference is required.",
                  )}
                </p>
              )}
            </>
          )}
          <div className={styles.actions}>
            {!intent ? (
              (state.mode === "frozen"
                ? (["activate", "rollback"] as const)
                : (["freeze"] as const)
              ).map((a) => (
                <button
                  type="button"
                  key={a}
                  disabled={
                    disabled || busy || (a === "activate" && !state.ready)
                  }
                  onClick={() => setIntent(a)}
                >
                  {labels[a]}
                </button>
              ))
            ) : (
              <>
                <p role="status">{notes[intent]}</p>
                <button
                  type="button"
                  onClick={() => {
                    setIntent(undefined);
                    reload.current?.focus();
                  }}
                >
                  {t("取消", "Cancel")}
                </button>
                <button
                  type="button"
                  disabled={disabled || busy}
                  onClick={() => void run(intent)}
                >
                  {t("确认", "Confirm ") + labels[intent]}
                </button>
              </>
            )}
          </div>
        </>
      )}
    </section>
  );
}
