"use client";
import { useEffect, useEffectEvent, useRef, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { secondaryClass, canReview } from "./ui";
import { CommercialIcon } from "./icons";
import { DeliveryPlan } from "./wave-delivery-plan";
import { ServicePlan, CustomerSummary } from "./wave-delivery-service";
import { memberLabel, type Review } from "./wave-delivery-data";
import common from "./wave-lab.module.css";
import styles from "./wave-delivery.module.css";

type Props = ProjectProps & { language?: "zh" | "en" };
export function WaveDelivery(props: Props) {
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
    <Workspace
      key={JSON.stringify([
        props.token,
        props.space.space_id,
        props.userId,
        props.opportunity.id,
        props.opportunity.revision,
        props.space.role,
      ])}
      {...props}
    />
  );
}

function Workspace(props: Props) {
  const en = props.language === "en";
  const [page, setPage] = useState(0);
  const [data, setData] = useState<Review | null>(null);
  const [error, setError] = useState(0);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const pending = useRef<AbortController | null>(null);
  async function fetchReview(changes?: Record<string, unknown>) {
    pending.current?.abort();
    const call = new AbortController();
    pending.current = call;
    setBusy(true);
    setError(0);
    try {
      const reply = await commercialRequest<Review>(
        projectPath(props.opportunity.id) + "/review-lab/delivery",
        props.token,
        {
          ...sendJSON(changes ? { ...changes, snapshot: data?.snapshot } : {}),
          signal: call.signal,
        },
      );
      if (call.signal.aborted) return null;
      if (!changes) setRevision((r) => r + 1);
      if (!changes || !data || data.snapshot !== reply.snapshot) setData(reply);
      else
        setData({
          ...reply,
          ...(!("acceptor" in changes) && { kickoff: data.kickoff }),
          ...(!("complaints" in changes) && {
            cases: data.cases,
            renewal_blockers: data.renewal_blockers,
          }),
          customer: reply.customer ? { ...reply.customer, csv: null } : null,
        });
      return reply;
    } catch (err) {
      if (call.signal.aborted) return null;
      const status = err instanceof CommercialApiError ? err.status : 500;
      if (!changes || status !== 422) setData(null);
      setError(status);
      if (status === 401) props.onExpired();
      if (status === 403) props.onForbidden();
      return null;
    } finally {
      if (!call.signal.aborted) setBusy(false);
    }
  }
  const start = useEffectEvent(() => {
    void fetchReview();
  });
  useEffect(() => {
    start();
    return () => pending.current?.abort();
  }, []);
  const users = props.assignees.filter((u) =>
    ["reviewer", "editor", "owner"].includes(u.role),
  );
  const headings = en
    ? ["Kickoff & tests", "Service & renewal", "Customer copy"]
    : ["启动与验收", "服务与续约", "客户版"];
  const panes = [DeliveryPlan, ServicePlan, CustomerSummary];
  const message =
    error === 409 || error === 410
      ? en
        ? "Project scope changed or exceeds the review limit. Refresh to recheck."
        : "范围已变更或超过复核上限，请刷新后重新核查。"
      : error === 422
        ? en
          ? "Check distinct backup and lead, duration and prerequisites."
          : "请核对备岗与队长是否重复、时长和前置项是否有效。"
        : error === 401 || error === 403 || error === 404
          ? en
            ? "Verify access to this project."
            : "请核查当前项目访问权限。"
          : en
            ? "Unable to load the review. Refresh to retry."
            : "暂时无法读取复核结果，请刷新重试。";
  return (
    <section className={common.panel + " " + styles.wrap}>
      <div className={common.line}>
        <h2>{en ? "Handoff and service review" : "交付与服务核对"}</h2>
        <button
          type="button"
          disabled={busy}
          onClick={() => void fetchReview()}
          className={secondaryClass}
        >
          <CommercialIcon name="refresh" size={16} />
          {en ? "Refresh & reset" : "刷新并重置"}
        </button>
      </div>
      {busy && (
        <p role="status">
          {en ? "Checking current scope…" : "正在核对最新范围…"}
        </p>
      )}
      {!!error && (
        <p role="alert" className={common.warn}>
          {message}
        </p>
      )}
      {data && (
        <>
          <div
            className={styles.nav}
            role="group"
            aria-label={en ? "Review areas" : "核对范围"}
          >
            {headings.map((title, i) => (
              <button
                type="button"
                aria-pressed={page === i}
                key={i}
                onClick={() => setPage(i)}
              >
                {title}
              </button>
            ))}
          </div>
          {panes.map((Pane, i) => (
            <div
              className={styles.stack}
              key={revision + "-" + i}
              hidden={page !== i}
            >
              <Pane
                en={en}
                data={data}
                busy={busy}
                check={fetchReview}
                users={users}
                name={(id) => memberLabel(id, props.assignees, en)}
              />
            </div>
          ))}
        </>
      )}
    </section>
  );
}
