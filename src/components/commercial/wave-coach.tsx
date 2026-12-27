"use client";
import { useEffect, useEffectEvent, useRef, useState } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { canReview, secondaryClass } from "./ui";
import { CommercialIcon } from "./icons";
import { Training, type Step } from "./wave-coach-training";
import { CaseReview, type Card } from "./wave-coach-case";
import { Trial, ExitDrill } from "./wave-coach-trial";
import styles from "./wave-lab.module.css";

type Props = ProjectProps & { language?: "zh" | "en" };
export type Panel = {
  en: boolean;
  busy: boolean;
  run: <T>(body: Record<string, unknown>) => Promise<T | null>;
};
type Initial = { pool: Card[]; practice: Step };
export function WaveCoach(props: Props) {
  if (
    !canReview(props.space.role) ||
    props.opportunity.space_id !== props.space.space_id
  )
    return (
      <p role="status">
        {props.language === "en"
          ? "Project review access required."
          : "需具备本项目审阅权限。"}
      </p>
    );
  return (
    <Desk
      key={JSON.stringify([
        props.userId,
        props.token,
        props.space.space_id,
        props.space.role,
        props.opportunity.id,
        props.opportunity.revision,
      ])}
      {...props}
    />
  );
}

function Desk(props: Props) {
  const en = props.language === "en";
  const [initial, setInitial] = useState<Initial | null>(null);
  const [busy, setBusy] = useState(false);
  const [page, setPage] = useState(0);
  const [error, setError] = useState(0);
  const [epoch, setEpoch] = useState(0);
  const pending = useRef<AbortController | null>(null);
  async function request<T>(body?: Record<string, unknown>) {
    pending.current?.abort();
    const call = new AbortController();
    pending.current = call;
    setError(0);
    setBusy(true);
    try {
      const result = await commercialRequest<T>(
        projectPath(props.opportunity.id) + "/review-lab/coach",
        props.token,
        { ...(body ? sendJSON(body) : {}), signal: call.signal },
      );
      if (call.signal.aborted) return null;
      return result;
    } catch (err) {
      if (call.signal.aborted) return null;
      const code = err instanceof CommercialApiError ? err.status : 500;
      if (code !== 422) setInitial(null);
      setError(code);
      if (code === 401) props.onExpired();
      if (code === 403) props.onForbidden();
      return null;
    } finally {
      if (!call.signal.aborted) setBusy(false);
    }
  }
  async function reload() {
    const data = await request<Initial>();
    if (data) {
      setInitial(data);
      setEpoch((e) => e + 1);
    }
  }
  const load = useEffectEvent(() => {
    void reload();
  });
  useEffect(() => {
    load();
    return () => pending.current?.abort();
  }, []);
  const panel = { en, busy, run: request };
  const labels = en
    ? ["Practice", "Mentor review", "Matched trial", "Exit drill"]
    : ["分步练习", "导师复核", "同题对照", "退出演练"];
  return (
    <section className={styles.panel}>
      <div className={styles.line}>
        <h2>{en ? "Team practice & lessons" : "岗位练习与经验复核"}</h2>
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => void reload()}
        >
          <CommercialIcon name="refresh" size={16} />
          {en ? "Reset & refresh" : "重置并刷新"}
        </button>
      </div>
      <p className={styles.muted}>
        {en
          ? "Local practice only. No publication, approval or connection to external memory."
          : "仅在本地练习和复核，不发布、不审批、不连接外部记忆。"}
      </p>
      {busy && <p role="status">{en ? "Checking…" : "正在核对…"}</p>}
      {!!error && (
        <p role="alert" className={styles.warn}>
          {error === 422
            ? en
              ? "Check the entries and try again."
              : "请核对输入项后重试。"
            : en
              ? "Access, source or connection changed. Refresh to recheck."
              : "授权、来源或连接已变化，请刷新重新核对。"}
        </p>
      )}
      {initial && (
        <div key={epoch} className={styles.stack}>
          <div
            role="group"
            aria-label={en ? "Tools" : "核对工具"}
            className={styles.actions}
          >
            {labels.map((title, i) => (
              <button
                type="button"
                disabled={busy}
                key={i}
                className={page === i ? "cu-button" : secondaryClass}
                aria-pressed={page === i}
                onClick={() => {
                  setError(0);
                  setPage(i);
                }}
              >
                {title}
              </button>
            ))}
          </div>
          <div hidden={page !== 0}>
            <Training {...panel} first={initial.practice} />
          </div>
          <div hidden={page !== 1}>
            <CaseReview {...panel} pool={initial.pool} />
          </div>
          <div hidden={page !== 2}>
            <Trial {...panel} />
          </div>
          <div hidden={page !== 3}>
            <ExitDrill {...panel} />
          </div>
        </div>
      )}
    </section>
  );
}
