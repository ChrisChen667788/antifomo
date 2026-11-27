"use client";
import { FormEvent, useEffect, useState } from "react";
import { Assignee, businessApi, Opportunity } from "@/lib/api/commercial-business";
import { Disposition, InboxRow, InboxView, radarApi, RadarApi } from "@/lib/api/commercial-radar";
import { IntelligenceSignal } from "@/lib/api/intelligence";
import { SignalAttachments } from "./signal-attachments";
import { SafeSourceLink } from "./intelligence-panel";
import { formatTime, IntelligenceProps } from "./source-panels";
import { buttonClass, canReview, Field, fieldClass, Notice, Panel, secondaryClass } from "./ui";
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
type Props = IntelligenceProps & { radar?: RadarApi; listDeals?: typeof businessApi.opportunities };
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
      <nav aria-label="机会筛选" className="flex flex-wrap gap-2">
        {Object.entries(views).map(([key, label]) => (
          <button
            key={key}
            aria-pressed={view === key}
            className={view === key ? buttonClass : secondaryClass}
            onClick={() => choose(key as InboxView)}
          >
            {label}
          </button>
        ))}
      </nav>
      <FilteredInbox {...props} key={view} view={view} />
    </div>
  );
}
function FilteredInbox({ view, radar = radarApi, ...props }: Props & { view: InboxView }) {
  const { token, space, onExpired, onForbidden } = props;
  const [rows, setRows] = useState<InboxRow[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [chosen, setChosen] = useState("");
  const { perform, error, busy } = useCommercialAction({ onExpired, onForbidden });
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
  const row = rows.find((item) => item.signal_id === chosen) ?? rows[0];
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(16rem,0.65fr)_minmax(0,1.35fr)]">
      <Panel title="机会分派">
        <Notice error={error} />
        <button className={secondaryClass} disabled={busy} onClick={() => void reload()}>
          刷新队列
        </button>
        {loaded && !rows.length && <p className="cu-empty">当前筛选下没有可见机会。</p>}
        {rows.map((item) => (
          <button
            key={item.signal_id}
            className="cu-exploration"
            aria-pressed={item === row}
            onClick={() => setChosen(item.signal_id)}
          >
            <strong>{item.title}</strong>
            <small>
              {dispositions[item.status as Disposition] ?? "待处理"} ·{" "}
              {item.due_at ? "跟进期限 " + formatTime(item.due_at) : "未定跟进期限"}
              {item.notice_submission_at && " · 本公告投标截止 " + formatTime(item.notice_submission_at)}
              {item.notice_closed && " · 公告已结束"}
            </small>
          </button>
        ))}
      </Panel>
      {row && (
        <TriageForm
          {...props}
          key={row.signal_id + ":" + row.revision}
          radar={radar}
          row={row}
          onSaved={reload}
        />
      )}
    </div>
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
    Object.hasOwn(dispositions, row.status) ? (row.status as Disposition) : "assigned",
  );
  const [owner, setOwner] = useState(row.owner_id ?? "");
  const [deal, setDeal] = useState(row.opportunity_id ?? "");
  const [due, setDue] = useState(() =>
    row.due_at
      ? new Date(new Date(row.due_at).valueOf() - new Date(row.due_at).getTimezoneOffset() * 60000)
          .toISOString()
          .slice(0, 16)
      : "",
  );
  const [reason, setReason] = useState(row.reason ?? "");
  const { perform, error, busy } = useCommercialAction({ onExpired, onForbidden });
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
      radar.triage(token, row.signal_id, { ...data, idempotency_key: idem(data) }),
    );
    if (res) await onSaved();
  }
  return (
    <div className="space-y-4">
      <Panel title={row.title}>
        <Notice error={error} />
        {row.notice_closed && <p>本公告已结束。可停止跟进或仅作研究，请以最新更正核对后续安排。</p>}
        {original && (
          <div className="mb-4">
            <SafeSourceLink url={original.url} />
            <p className="my-2 text-sm">
              {original.spans[0]?.text || "尚无可读正文，可转入补证。"}
            </p>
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
            {dispositions[row.status as Disposition] ?? "待处理"} · {row.reason || "尚无处理说明"}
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
