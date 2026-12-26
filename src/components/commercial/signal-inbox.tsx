"use client";
import { FormEvent, useEffect, useId, useRef, useState } from "react";
import {
  Assignee,
  businessApi,
  Opportunity,
} from "@/lib/api/commercial-business";
import {
  Disposition,
  InboxRow,
  InboxView,
  radarApi,
  RadarApi,
} from "@/lib/api/commercial-radar";
import { IntelligenceSignal } from "@/lib/api/intelligence";
import { moveButton } from "./radar-navigation";
import { CommercialIcon } from "./icons";
import { EvidenceReader } from "./evidence-reader";
import "./signal-inbox.css";
import { SignalAttachments } from "./signal-attachments";
import { SafeSourceLink } from "./intelligence-panel";
import { formatTime, IntelligenceProps } from "./source-panels";
import {
  buttonClass,
  canReview,
  Field,
  fieldClass,
  Notice,
  Panel,
  secondaryClass,
} from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

const views: Record<InboxView, string> = {
  all: "全部机会",
  mine: "待我处理",
  due: "即将截止",
  stopped: "已停止",
};
const dispositions: Record<Disposition, string> = {
  assigned: "分派成员",
  research_only: "仅研究",
  needs_evidence: "补充证据",
  linked: "关联商机",
  stopped: "停止跟进",
};
const statusLabels: Record<string, string> = {
  assigned: "已分派",
  research_only: "仅研究",
  needs_evidence: "待补证",
  linked: "已关联",
  stopped: "已停止",
  new: "待处理",
};
type Props = IntelligenceProps & {
  radar?: RadarApi;
  listDeals?: typeof businessApi.opportunities;
};
function initialView() {
  const value =
    typeof window === "undefined"
      ? null
      : new URL(window.location.href).searchParams.get("radar_view");
  return value && Object.hasOwn(views, value) ? (value as InboxView) : "all";
}
export function SignalInbox(props: Props) {
  const [view, setView] = useState<InboxView>(initialView);
  function choose(value: InboxView) {
    setView(value);
    const url = new URL(window.location.href);
    url.searchParams.set("radar_view", value);
    window.history.replaceState(window.history.state, "", url);
  }
  return (
    <div className="space-y-4">
      <nav aria-label="机会筛选" className="af-record-views" onKeyDown={(e)=>moveButton(e,"horizontal")}>
        {Object.entries(views).map(([key, label]) => (
          <button
            key={key}
            aria-pressed={view === key}
            type="button"
            onClick={() => choose(key as InboxView)}
          >
            {label}
          </button>
        ))}
      </nav>
      <FilteredInbox
        {...props}
        key={props.space.space_id + ":" + view}
        view={view}
      />
    </div>
  );
}
function FilteredInbox({
  view,
  radar = radarApi,
  ...props
}: Props & { view: InboxView }) {
  const { token, space, onExpired, onForbidden } = props;
  const [rows, setRows] = useState<InboxRow[]>([]);
  const [loaded, setLoaded] = useState(false);
  // Wide layouts initially preview the first record. Narrow layouts begin in the list.
  const [chosen, setChosen] = useState<string | undefined>();
  const [collapsed, setCollapsed] = useState(false);
  const recordHeading = useRef<HTMLHeadingElement>(null);
  const list = useRef<HTMLTableElement>(null);
  const detailId = useId();
  const { perform, error, busy } = useCommercialAction({
    onExpired,
    onForbidden,
  });
  useEffect(() => {
    void perform(() => radar.inbox(token, space.space_id, view)).then((res) => {
      if (res) {
        setRows(res.value.items);
        setLoaded(true);
      }
    });
  }, [token, space.space_id, view, radar, perform]);
  async function reload() {
    const res = await perform(() => radar.inbox(token, space.space_id, view));
    if (res) setRows(res.value.items);
  }
  const row = chosen ? rows.find((item) => item.signal_id === chosen) : rows[0];
  function openRecord(id: string) {
    setChosen(id);
    setCollapsed(false);
    requestAnimationFrame(() => recordHeading.current?.focus());
  }
  function returnToList() {
    setCollapsed(true);
    requestAnimationFrame(() =>
      list.current
        ?.querySelector<HTMLButtonElement>("[data-current='true'] button")
        ?.focus(),
    );
  }
  return (
    <div className="af-record-container">
      <div
        className="af-record-layout"
        data-expanded={!!row && !collapsed}
        data-reading={!!chosen && !!row && !collapsed}
      >
        <section className="af-record-list" aria-label="机会列表">
          <header className="af-record-bar">
            <h2>机会分派</h2>
            {loaded && (
              <span className="af-record-count">{rows.length} 条</span>
            )}
            <button
              type="button"
              className={secondaryClass}
              disabled={busy}
              onClick={() => void reload()}
            >
              刷新队列
            </button>
          </header>
          <Notice error={error} />
          {!loaded && !error && (
            <p className="af-record-empty" role="status">
              正在读取机会…
            </p>
          )}
          {loaded && !rows.length && (
            <p className="af-record-empty">当前筛选下没有可见机会。</p>
          )}
          {!!rows.length && (
            <table ref={list} className="af-record-table" aria-label="机会记录" onKeyDown={(e)=>moveButton(e,"vertical")}>
              <thead>
                <tr>
                  <th scope="col">公告名称</th>
                  <th scope="col">处理状态</th>
                  <th scope="col">跟进期限</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((item) => (
                  <tr
                    key={item.signal_id}
                    data-current={item === row}
                    data-highlight={item === row && !collapsed}
                  >
                    <th scope="row">
                      <button
                        type="button"
                        aria-controls={row ? detailId : undefined}
                        aria-current={
                          item === row && !collapsed ? "true" : undefined
                        }
                        className="af-record-open"
                        onClick={() => openRecord(item.signal_id)}
                      >
                        <strong>{item.title}</strong>
                        <CommercialIcon name="chevron" size={16} />
                      </button>
                    </th>
                    <td>
                      <span
                        className="af-record-status"
                        data-status={item.status}
                      >
                        {statusLabels[item.status] ?? item.status}
                      </span>
                    </td>
                    <td className="af-record-date">
                      {item.due_at ? (
                        <time dateTime={item.due_at}>
                          {formatTime(item.due_at)}
                        </time>
                      ) : (
                        "未定"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
        {row && (
          <section
            className="af-record-detail"
            id={detailId}
            aria-label="机会记录详情"
            hidden={collapsed}
          >
            <header className="af-record-bar">
              <h2 ref={recordHeading} tabIndex={-1}>
                记录详情<span className="sr-only"> · {row.title}</span>
              </h2>
              <button
                type="button"
                className={secondaryClass}
                onClick={returnToList}
              >
                返回列表
              </button>
            </header>
            <TriageForm
              {...props}
              key={[row.signal_id, row.revision_id, row.revision].join(":")}
              radar={radar}
              row={row}
              onSaved={reload}
            />
          </section>
        )}
      </div>
    </div>
  );
}

function evidenceExcerpt(original: IntelligenceSignal | null, row: InboxRow) {
  if (
    original?.id !== row.signal_id ||
    original.revision_id !== row.revision_id
  )
    return;
  const spans = original.spans.filter(
    (span) =>
      span.text.trim() &&
      (!span.revision_id || span.revision_id === row.revision_id),
  );
  const eligibility = original.facts?.eligibility;
  const cited =
    eligibility?.status === "supported"
      ? spans.find(
          (span) =>
            span.revision_id === row.revision_id &&
            eligibility.span_ids?.includes(span.id),
        )
      : undefined;
  return (
    cited ??
    spans.find((span) =>
      /^(?:[一二三四五六七八九十]+、\s*)?采购(?:需求|标的|内容)\s*[:：]\s*\S/.test(
        span.text.trim(),
      ),
    ) ??
    spans[0]
  );
}

function TriageForm({
  api,
  token,
  space,
  radar,
  row,
  onSaved,
  listDeals = businessApi.opportunities,
  onExpired,
  onForbidden,
}: Props & { radar: RadarApi; row: InboxRow; onSaved: () => Promise<void> }) {
  const [original, setOriginal] = useState<IntelligenceSignal | null>(null);
  const [members, setMembers] = useState<Assignee[]>([]);
  const [deals, setDeals] = useState<Opportunity[]>([]);
  const [status, setStatus] = useState<Disposition>(
    Object.hasOwn(dispositions, row.status)
      ? (row.status as Disposition)
      : "assigned",
  );
  const [owner, setOwner] = useState(row.owner_id ?? "");
  const [deal, setDeal] = useState(row.opportunity_id ?? "");
  const [due, setDue] = useState(() =>
    row.due_at
      ? new Date(
          new Date(row.due_at).valueOf() -
            new Date(row.due_at).getTimezoneOffset() * 60000,
        )
          .toISOString()
          .slice(0, 16)
      : "",
  );
  const [reason, setReason] = useState(row.reason ?? "");
  const { perform, error, busy } = useCommercialAction({
    onExpired,
    onForbidden,
  });
  const excerpt = evidenceExcerpt(original, row);
  const idem = useIdempotency();
  const editable = canReview(space.role);
  useEffect(() => {
    void perform(() =>
      Promise.all([
        api.signal(token, row.signal_id),
        editable ? api.assignees(token, space.space_id) : Promise.resolve([]),
        editable ? listDeals(token, space.space_id) : Promise.resolve([]),
      ]),
    ).then((res) => {
      if (res) {
        setOriginal(res.value[0]);
        setMembers(res.value[1]);
        setDeals(res.value[2]);
      }
    });
  }, [api, token, row.signal_id, space.space_id, editable, listDeals, perform]);
  async function save(event: FormEvent) {
    event.preventDefault();
    const data = {
      expected_revision: row.revision,
      status,
      reason: reason.trim(),
      ...(owner ? { owner_id: owner } : {}),
      ...(status === "linked" ? { opportunity_id: deal } : {}),
      ...(due ? { due_at: new Date(due).toISOString() } : {}),
    };
    const res = await perform(() =>
      radar.triage(token, row.signal_id, {
        ...data,
        idempotency_key: idem(data),
      }),
    );
    if (res) await onSaved();
  }
  return (
    <div className="af-record-form">
      <Panel title={row.title}>
        <Notice error={error} />
        <dl className="af-record-facts">
          <div>
            <dt>投标截止</dt>
            <dd>
              {row.notice_submission_at
                ? formatTime(row.notice_submission_at)
                : "待核实"}
            </dd>
          </div>
          <div>
            <dt>跟进期限</dt>
            <dd>{row.due_at ? formatTime(row.due_at) : "未设定"}</dd>
          </div>
        </dl>
        {row.notice_closed && (
          <p>本公告已结束。可停止跟进或仅作研究，请以最新更正核对后续安排。</p>
        )}
        {original && (
          <div className="af-record-evidence">
            <div className="af-record-evidence-header">
              <h3>公告原文</h3>
              <SafeSourceLink url={original.url} />
            </div>
            <p>
              {original.revision_id !== row.revision_id
                ? "来源已有新修订，请核对这条记录绑定的原文版本。"
                : excerpt?.text || "尚无可读正文，可转入补证。"}
            </p>
            <EvidenceReader
              revisionApi={api}
              token={token}
              spaceId={space.space_id}
              signalId={row.signal_id}
              revisionId={row.revision_id}
              spanId={
                excerpt?.revision_id === row.revision_id
                  ? excerpt.id
                  : undefined
              }
              context={row.title}
              label="核对原文版本"
              onExpired={onExpired}
              onForbidden={onForbidden}
            />
          </div>
        )}
        {editable ? (
          <form onSubmit={save} className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="处理方式">
                <select
                  className={fieldClass}
                  value={status}
                  onChange={(e) => setStatus(e.target.value as Disposition)}
                >
                  {Object.entries(dispositions).map(([key, label]) => (
                    <option value={key} key={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="跟进负责人">
                <select
                  className={fieldClass}
                  required={status === "assigned"}
                  value={owner}
                  onChange={(e) => setOwner(e.target.value)}
                >
                  <option value="">待指派</option>
                  {members.map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.name}
                    </option>
                  ))}
                </select>
              </Field>
              {status === "linked" && (
                <Field label="现有商机">
                  <select
                    required
                    className={fieldClass}
                    value={deal}
                    onChange={(e) => setDeal(e.target.value)}
                  >
                    <option value="">请选择商机</option>
                    {deals.map((d) => (
                      <option value={d.id} key={d.id}>
                        {d.title}
                      </option>
                    ))}
                  </select>
                </Field>
              )}
              <Field label="跟进期限（本地时间）">
                <input
                  type="datetime-local"
                  className={fieldClass}
                  value={due}
                  onChange={(e) => setDue(e.target.value)}
                />
              </Field>
            </div>
            <Field label="处理理由">
              <textarea
                required
                className={fieldClass}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </Field>
            <button
              disabled={
                busy ||
                !reason.trim() ||
                (status === "assigned" && !owner) ||
                (status === "linked" && !deal)
              }
              className={buttonClass}
            >
              保存处理决定
            </button>
          </form>
        ) : (
          <p>
            {dispositions[row.status as Disposition] ?? "待处理"} ·{" "}
            {row.reason || "尚无处理说明"}
          </p>
        )}
      </Panel>
      {original && (
        <SignalAttachments
          token={token}
          space={space}
          onExpired={onExpired}
          onForbidden={onForbidden}
          signal={original}
          radar={radar}
        />
      )}
    </div>
  );
}
