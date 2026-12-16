"use client";
import { useState } from "react";
import type { IntelligenceSignal } from "@/lib/api/intelligence";
import { post, useAuthorizedRead } from "./r8-radar-ui";
import { type IntelligenceProps, formatTime } from "./source-panels";
import {
  buttonClass,
  canReview,
  fieldClass,
  Notice,
  secondaryClass,
} from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

type Doc = {
  signal_id: string;
  revision_id: string;
  version: number;
  title: string;
  kind: string;
  event?: string;
  published_at: string | null;
  fetched_at: string;
  buyer: string | null;
  project_number: string | null;
  lot_id: string | null;
};
type Link = {
  notice: Doc;
  timeline: Doc[];
  can_confirm: boolean;
  decision: "confirm" | "withdraw" | "pending";
  revision: number;
  terminated: boolean;
  differences: Record<string, string>;
};
type Row = { intent: Doc; revision: number; tracked: boolean; links: Link[] };
const labels: Record<string, string> = {
  buyer: "采购人",
  project_number: "项目编号",
  lot_id: "包号",
  same: "相同",
  conflict: "冲突",
  missing: "证据不足",
  split: "意向未分包",
  invitation: "采购公告",
  extension: "延期",
  correction: "更正",
  termination: "终止",
  confirm: "已确认",
  withdraw: "已撤回",
  pending: "待核",
};
function Original({ doc, auth }: { doc: Doc; auth: IntelligenceProps }) {
  const read = useAuthorizedRead<IntelligenceSignal[]>(
    "/api/intelligence/signals/" +
      encodeURIComponent(doc.signal_id) +
      "/revisions",
    auth.token,
    auth,
  );
  const row = read.data?.find(
    (s) =>
      s.id === doc.signal_id &&
      s.space_id === auth.space.space_id &&
      s.revision_id === doc.revision_id,
  );
  return (
    <section className="min-w-0 rounded border p-3">
      <h5 className="font-medium">
        {doc.title} · 第 {doc.version} 版
      </h5>
      <p>
        {doc.buyer ?? "采购人待核"} · {doc.project_number ?? "编号待核"} ·{" "}
        {doc.lot_id ?? "未列明标包"}
      </p>
      {row ? (
        <div className="mt-2 max-h-52 overflow-y-auto break-words">
          {row.spans
            .filter((s) => s.revision_id === row.revision_id)
            .map((s) => (
              <p key={s.id}>{s.text}</p>
            ))}
        </div>
      ) : (
        <p>{read.busy ? "读取中" : "所选原件当前不可读"}</p>
      )}
    </section>
  );
}
function Compare({
  auth,
  entry,
  link,
}: {
  auth: IntelligenceProps;
  entry: Row;
  link: Link;
}) {
  const [current, select] = useState("");
  const doc =
    link.timeline.find((item) => item.revision_id === current) ?? link.notice;
  return (
    <div className="my-2">
      {link.timeline.length > 1 && (
        <label>
          公告修订
          <select
            className={fieldClass}
            value={doc.revision_id}
            onChange={(e) => select(e.target.value)}
          >
            {link.timeline.map((event) => (
              <option key={event.revision_id} value={event.revision_id}>
                {labels[event.event ?? event.kind]} ·{" "}
                {formatTime(event.published_at ?? event.fetched_at)}
                {!event.published_at && "（收录时间）"}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="grid gap-2 md:grid-cols-2">
        <Original auth={auth} doc={entry.intent} />
        <Original auth={auth} doc={doc} />
      </div>
    </div>
  );
}
export function IntentLinks(props: IntelligenceProps) {
  const path =
    "/api/commercial/spaces/" +
    encodeURIComponent(props.space.space_id) +
    "/radar-operations/intent-links";
  const read = useAuthorizedRead<{ items: Row[] }>(path, props.token, props);
  const action = useCommercialAction(props);
  const idem = useIdempotency();
  const [open, select] = useState("");
  const [selected, choose] = useState("");
  const rows = read.data?.items ?? [];
  const entry = rows.find((r) => r.intent.revision_id === selected) ?? rows[0];
  async function save(decision: string, link?: Link) {
    if (!entry) return;
    const payload = {
      decision,
      intent_revision: entry.intent.revision_id,
      notice_revision: link?.notice.revision_id,
      lot_id: link?.notice.lot_id,
      expected_revision: link?.revision ?? entry.revision,
    };
    await action.perform(() =>
      post(path, props.token, { ...payload, idempotency_key: idem(payload) }),
    );
    select("");
    await read.reload(true);
  }
  return (
    <section className="mb-4 grid gap-2">
      <h3 className="font-semibold">从采购意向跟踪标包</h3>
      <Notice error={read.error || action.error} />
      {entry ? (
        <>
          <label>
            采购意向
            <select
              className={fieldClass}
              value={entry.intent.revision_id}
              onChange={(e) => {
                choose(e.target.value);
                select("");
              }}
            >
              {rows.map((it) => (
                <option
                  key={it.intent.revision_id}
                  value={it.intent.revision_id}
                >
                  {it.tracked ? "跟踪中 · " : ""}
                  {it.intent.title} · {it.intent.project_number ?? "编号待核"}
                </option>
              ))}
            </select>
          </label>
          <p>意向金额仅供核对。确认关联不会修改投标预算或销售阶段。</p>
          {canReview(props.space.role) && (
            <div>
              <button
                className={secondaryClass}
                disabled={action.busy}
                type="button"
                onClick={() => void save(entry.tracked ? "untrack" : "track")}
              >
                {entry.tracked ? "停止跟踪" : "加入跟踪"}
              </button>
            </div>
          )}
          {entry.tracked && !entry.links.length && (
            <p>尚无可核对的正式公告。</p>
          )}
          {entry.links.map((link) => (
            <article className="border-t py-2" key={link.notice.revision_id}>
              <h4 className="font-medium">
                {link.notice.lot_id ?? "待核"} 包 · {link.notice.title} ·{" "}
                {labels[link.decision]}{" "}
                {link.terminated && " · 本包已有终止公告"}
              </h4>
              <p>
                {Object.entries(link.differences)
                  .map(([key, val]) => labels[key] + labels[val])
                  .join(" · ")}
              </p>
              <button
                type="button"
                className={secondaryClass}
                aria-expanded={open === link.notice.revision_id}
                onClick={() =>
                  select(
                    open === link.notice.revision_id
                      ? ""
                      : link.notice.revision_id,
                  )
                }
              >
                {open === link.notice.revision_id ? "收起原件" : "并排核对原件"}
              </button>
              {open === link.notice.revision_id && (
                <Compare auth={props} entry={entry} link={link} />
              )}
              {link.can_confirm ? (
                canReview(props.space.role) && (
                  <button
                    className={buttonClass}
                    type="button"
                    disabled={action.busy}
                    onClick={() =>
                      void save(
                        link.decision === "confirm" ? "withdraw" : "confirm",
                        link,
                      )
                    }
                  >
                    {link.decision === "confirm" ? "撤回关联" : "确认关联"}{" "}
                    {link.notice.lot_id} 包
                  </button>
                )
              ) : (
                <p>请先核对采购人、项目编号和包号，再确认关联。</p>
              )}
            </article>
          ))}
        </>
      ) : (
        <p>{read.busy ? "核对中" : "当前没有可跟踪的采购意向。"}</p>
      )}
    </section>
  );
}
