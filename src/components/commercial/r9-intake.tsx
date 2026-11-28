"use client";
import { useState } from "react";
import { EvidenceReader } from "./evidence-reader";
import type { ProjectProps } from "./project-tools";
import type { IntelligenceProps } from "./source-panels";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { Disclosure, post, useAuthorizedRead } from "./r8-radar-ui";
import {
  Field,
  Notice,
  buttonClass,
  canReview,
  fieldClass,
  secondaryClass,
} from "./ui";

interface Changes {
  revision: number;
  view_revision: number;
  initialized: boolean;
  matched: number;
  snapshot: string;
  items: { id: string; version: number; title: string; change: string }[];
}
function dateLabel(timestamp: string) {
  const day = new Date(timestamp);
  return Number.isNaN(day.valueOf()) ? "待核" : new Intl.DateTimeFormat("zh-CN", {timeZone: "Asia/Shanghai"}).format(day);
}

export function ViewChanges(
  props: IntelligenceProps & { path: string; openSignal: (id: string) => void },
) {
  const read = useAuthorizedRead<Changes>(props.path, props.token, props);
  const idem = useIdempotency();
  const [feedback, setFeedback] = useState("");
  const state = read.data;
  const confirm = async () => {
    if (!state) return;
    const body = {
      expected_revision: state.revision,
      view_revision: state.view_revision,
      snapshot: state.snapshot,
      action: state.initialized ? "acknowledge" : "baseline",
    };
    const result = await read.perform(() =>
      post(props.path, props.token, { ...body, idempotency_key: idem(body) }),
    );
    setFeedback(result ? "" : "已看状态尚未更新。请核对本次命中后再确认。");
    await read.reload();
  };
  return (
    <section className="grid gap-2 rounded border p-3" aria-label="新增命中">
      <Notice error={read.error || feedback} />
      {state && (
        <>
          <p role="status">
            {state.initialized
              ? "本次有 " + state.items.length + " 条新增或修订"
              : "当前命中 " + state.matched + " 条，首次确认后开始跟踪。"}
          </p>
          <ul>
            {state.items.map((row) => (
              <li key={row.id}>
                <button
                  className="cu-object-link"
                  onClick={() => props.openSignal(row.id)}
                >
                  {row.title}
                </button>{" "}
                · {row.change === "new" ? "新增" : "已修订"} · 第 {row.version}{" "}
                版
              </li>
            ))}
          </ul>
          <div>
            <button
              className={secondaryClass}
              disabled={read.busy}
              onClick={() => void read.reload()}
            >
              重新检查命中
            </button>{" "}
            <button
              className={buttonClass}
              disabled={read.busy || (state.initialized && !state.items.length)}
              onClick={() => void confirm()}
            >
              {state.initialized ? "确认本次已看" : "建立已看基线"}
            </button>
          </div>
        </>
      )}
    </section>
  );
}

interface PackageItem {
  impact_key: string;
  kind: string;
  paragraph: number;
  excerpt: string;
  bid_revision: number;
  status: "open" | "pending" | "done";
  assignment: {
    id: string;
    title: string;
    owner_id: string;
    due_at: string;
    status: string;
  } | null;
}
interface Lot {
  package: string;
  bid_id: string;
  open: number;
  pending: number;
  done: number;
  items: PackageItem[];
}
const statusLabels = { open: "未办", pending: "待核", done: "已处理" };

function PackageList(props: ProjectProps & { path: string }) {
  const read = useAuthorizedRead<{ packages: Lot[] }>(
    props.path + "/packages",
    props.token,
    props,
  );
  const [selected, select] = useState("");
  const [feedback, setFeedback] = useState("");
  const [owner, setOwner] = useState(props.userId || "");
  const [due, setDue] = useState("");
  const [title, setTitle] = useState("");
  const idem = useIdempotency();
  const assign = async (lot: Lot, row: PackageItem) => {
    const body = {
      impact_key: row.impact_key,
      bid_id: lot.bid_id,
      bid_revision: row.bid_revision,
      expected_revision: 0,
      owner_id: owner,
      due_on: due,
      title: title.trim(),
    };
    const success = await read.perform(() =>
      post(props.path + "/assign", props.token, {
        ...body,
        idempotency_key: idem(body),
      }),
    );
    setFeedback(
      success ? "" : "分派未保存。请检查标包版本和负责人的来源权限。",
    );
    if (success) {
      select("");
      setTitle("");
      setDue("");
    }
    await read.reload();
  };
  const canAssign =
    canReview(props.space.role) &&
    ["sales", "sa"].includes(props.persona || "");
  return (
    <>
      <Notice error={read.error || feedback} />
      {read.data?.packages.length === 0 && <p>当前没有可读标包。</p>}
      {read.data?.packages.map((lot) => (
        <section className="border-b py-2" key={lot.bid_id}>
          <h4 className="font-semibold">{lot.package} 包</h4>
          <p>
            {"未办 " +
              lot.open +
              " · 待核 " +
              lot.pending +
              " · 已处理 " +
              lot.done}
          </p>
          <ul>
            {lot.items.map((row) => (
              <li key={row.impact_key} className="grid gap-2 py-2">
                <p>
                  第 {row.paragraph} 段 · {statusLabels[row.status]} ·{" "}
                  {row.excerpt}
                </p>
                {row.assignment && (
                  <p>
                    落实任务 · {row.assignment.title} ·{" "}
                    {props.assignees.find(
                      (a) => a.user_id === row.assignment?.owner_id,
                    )?.name || "团队成员"}{" "}
                    ·{" "}
                    {new Intl.DateTimeFormat("zh-CN", {
                      timeZone: "Asia/Shanghai",
                    }).format(new Date(row.assignment.due_at))}{" "}
                    到期 ·{" "}
                    {row.assignment.status === "completed"
                      ? "已完成"
                      : "进行中"}
                  </p>
                )}
                {canAssign && row.status === "open" && !row.assignment && (
                  <button
                    className="cu-text-action justify-self-start"
                    aria-expanded={selected === row.impact_key}
                    onClick={() => {
                      select(selected === row.impact_key ? "" : row.impact_key);
                      setTitle("");
                      setDue("");
                    }}
                  >
                    分派本项落实任务
                  </button>
                )}
                {canAssign &&
                  selected === row.impact_key &&
                  row.status === "open" &&
                  !row.assignment && (
                    <div className="grid gap-2 sm:grid-cols-2">
                      <Field label="落实负责人">
                        <select
                          className={fieldClass}
                          value={owner}
                          onChange={(e) => setOwner(e.target.value)}
                        >
                          <option value="">选择成员</option>
                          {props.assignees.map((a) => (
                            <option key={a.user_id} value={a.user_id}>
                              {a.name}
                            </option>
                          ))}
                        </select>
                      </Field>
                      <Field label="落实截止日期">
                        <input
                          className={fieldClass}
                          type="date"
                          value={due}
                          onChange={(e) => setDue(e.target.value)}
                        />
                      </Field>
                      <Field label="落实任务内容">
                        <input
                          className={fieldClass}
                          value={title}
                          maxLength={400}
                          onChange={(e) => setTitle(e.target.value)}
                        />
                      </Field>
                      <button
                        className={buttonClass}
                        disabled={read.busy || !owner || !title.trim() || !due}
                        onClick={() => void assign(lot, row)}
                      >
                        创建落实任务
                      </button>
                    </div>
                  )}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

export function PackageFollowup(props: ProjectProps & { path: string }) {
  return (
    <Disclosure title="各标包处置与任务">
      <PackageList {...props} />
    </Disclosure>
  );
}

interface Source {
  signal_id: string;
  revision_id: string;
  span_id: string;
  title: string;
  version: number;
  paragraph: number;
  published_at?: string | null;
  fetched_at?: string | null;
  quote: string;
  url?: string;
}
interface Claim {
  statement: string;
  span_id?: string;
  claim_id?: string;
}
interface BriefState {
  revision: number;
  sources: Source[];
  brief: { data: { status: string; claims: Claim[] } } | null;
}
type ComparedClaim = {
  statement: string;
  position: number;
  source: Source | null;
};
interface Difference {
  change: "added" | "removed" | "supplemented" | "changed";
  before: ComparedClaim | null;
  after: ComparedClaim | null;
}
const diffLabels = {
  added: "新增判断",
  removed: "移除判断",
  supplemented: "已补证",
  changed: "判断已变化",
};

function Comparison(props: ProjectProps & { path: string }) {
  const read = useAuthorizedRead<{ items: Difference[] }>(
    props.path,
    props.token,
    props,
  );
  return (
    <div className="grid gap-2">
      <Notice error={read.error} />
      {read.data && (
        <>
          <p role="status">{read.data.items.length} 条判断有变化</p>
          {read.data.items.map((d, i) => (
            <section key={i} className="border-t pt-2">
              <strong>{diffLabels[d.change]}</strong>
              {(
                [
                  ["原修订", d.before],
                  ["所选修订", d.after],
                ] as const
              ).map(([label, claim]) => {
                return (
                  <div key={label}>
                    <span>{label} · </span>
                    {claim ? (
                      <>
                        {claim.statement}
                        <p>
                          {claim.source
                            ? claim.source.title +
                              " · 第" +
                              claim.source.version +
                              "版第" +
                              claim.source.paragraph +
                              "段"
                            : "待核实"}
                        </p>
                        {claim.source && (
                          <>
                            <p className="cu-meta">
                              {claim.source.published_at
                                ? "公告发布 · " + dateLabel(claim.source.published_at)
                                : "公告发布日期待核"}
                              {claim.source.fetched_at && " · 采集于 " + dateLabel(claim.source.fetched_at)}
                            </p>
                            <blockquote>{claim.source.quote}</blockquote>
                            <EvidenceReader
                              {...props}
                              spaceId={props.space.space_id}
                              signalId={claim.source.signal_id}
                              revisionId={claim.source.revision_id}
                              spanId={claim.source.span_id}
                              context={claim.source.title}
                              label="核对该版本原文"
                            />
                            <p className="break-all">{claim.source.url}</p>
                          </>
                        )}
                      </>
                    ) : (
                      "没有此项判断"
                    )}
                  </div>
                );
              })}
            </section>
          ))}
        </>
      )}
    </div>
  );
}

export function ResearchRevisions(
  props: ProjectProps & {
    path: string;
    state: BriefState;
    reload: (discardDraft?: boolean) => Promise<void>;
    draftDirty: boolean;
  },
) {
  const { state, path } = props;
  const [claimIndex, setClaim] = useState("");
  const [sourceId, setSource] = useState("");
  const [from, setFrom] = useState(Math.max(1, state.revision - 1));
  const [to, setTo] = useState(state.revision);
  const [query, setQuery] = useState("");
  const { perform, busy, error } = useCommercialAction(props);
  const idem = useIdempotency();
  const add = async () => {
    const s = state.sources.find((row) => row.span_id === sourceId);
    if (!s || !claimIndex) return;
    const body = {
      claim_index: Number(claimIndex) - 1,
      expected_revision: state.revision,
      signal_id: s.signal_id,
      revision_id: s.revision_id,
      span_id: s.span_id,
    };
    const result = await perform(() =>
      post(path + "/supplement", props.token, {
        ...body,
        idempotency_key: idem(body),
      }),
    );
    await props.reload(Boolean(result));
  };
  if (!state.brief) return null;
  const data = state.brief.data;
  return (
    <div className="grid gap-3">
      {canReview(props.space.role) &&
        ["approved", "returned"].includes(data.status) &&
        data.claims.some((c) => !c.span_id) && (
          <section className="grid gap-2 border-t pt-3">
            <h4 className="font-semibold">为已复核简报补证</h4>
            <Field label="待核判断">
              <select
                className={fieldClass}
                value={claimIndex}
                onChange={(e) => setClaim(e.target.value)}
              >
                <option value="">选择待核判断</option>
                {data.claims.map(
                  (c, i) =>
                    !c.span_id && (
                      <option key={i} value={i + 1}>
                        {c.statement}
                      </option>
                    ),
                )}
              </select>
            </Field>
            <Field label="补证原文段落">
              <select
                className={fieldClass}
                value={sourceId}
                onChange={(e) => setSource(e.target.value)}
              >
                <option value="">选择最新可读段落</option>
                {state.sources.map((s) => (
                  <option key={s.span_id} value={s.span_id}>
                    {s.title} · 第{s.paragraph}段 · {s.quote.slice(0, 55)}
                  </option>
                ))}
              </select>
            </Field>
            <button
              className={buttonClass}
              disabled={busy || !claimIndex || !sourceId || props.draftDirty}
              onClick={() => void add()}
            >
              提交补证并重新送审
            </button>
            <Notice error={error} />
          </section>
        )}
      {state.revision > 1 && (
        <Disclosure title="比较简报修订">
          <div className="grid gap-2 sm:grid-cols-2">
            {(
              [
                ["起始修订", from, setFrom],
                ["对照修订", to, setTo],
              ] as const
            ).map(([label, raw, update]) => (
              <Field label={label} key={label}>
                <input
                  type="number"
                  className={fieldClass}
                  min={1}
                  max={state.revision}
                  value={raw}
                  onChange={(e) => {
                    update(Number(e.target.value));
                    setQuery("");
                  }}
                />
              </Field>
            ))}
          </div>
          <button
            className={secondaryClass}
            disabled={from < 1 || from >= to || to > state.revision}
            onClick={() =>
              setQuery("?from_revision=" + from + "&to_revision=" + to)
            }
          >
            查看判断差异
          </button>
          {query && <Comparison {...props} path={path + "/compare" + query} />}
        </Disclosure>
      )}
    </div>
  );
}
