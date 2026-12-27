"use client";
import { useState } from "react";
import type { ReviewProps } from "./wave-lab";
import { cents, localInstant, useReview } from "./wave-data";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { buttonClass, secondaryClass } from "./ui";
import s from "./wave-lab.module.css";

const topics = {
  discovery: ["需求确认", "Discovery"],
  demo: ["方案演示", "Demo"],
  pricing: ["商务报价", "Pricing"],
  bid: ["标书答疑", "Tender"],
  acceptance: ["项目验收", "Acceptance"],
  service: ["服务回访", "Service"],
};
const channels = {
  call: ["电话", "Call"],
  meeting: ["会议", "Meeting"],
  mail: ["邮件", "Email"],
  visit: ["拜访", "Visit"],
};
type Topic = keyof typeof topics;
type Contact = {
  at: string;
  note: string;
  channel: keyof typeof channels;
  author: string;
  verifier?: string;
};
type Work = {
  member: string;
  note: string;
  until: string;
  state:
    | "offered"
    | "accepted"
    | "returned"
    | "declined"
    | "reclaimed"
    | "reclaim_due";
  reason?: string;
};
type Ledger = {
  revision: number;
  project_revision: number;
  owner: string;
  me: string;
  stage: string;
  partial: boolean;
  overlaps: { topic: Topic; at: string; channel: keyof typeof channels }[];
  followup: {
    hours: number | null;
    last: string | null;
    due: string | null;
    state: "closed" | "unknown" | "due" | "current";
  };
  data: {
    contacts?: Partial<
      Record<Topic, { verified?: Contact; pending?: Contact }>
    >;
    assignments?: Partial<Record<Topic, Work>>;
    forecast?: { currency: string; cents: number; note: string; at: string };
    outcome?: { variance_cents: number; cents: number; note: string };
  };
};
export function WaveSales(props: ReviewProps) {
  const {
    value: v,
    busy,
    error,
    request,
    failure,
  } = useReview<Ledger>(props, "followup");
  const [topic, select] = useState<Topic>("discovery");
  const [at, setAt] = useState(""),
    [until, setUntil] = useState(""),
    [person, setPerson] = useState(""),
    [channel, setChannel] = useState("call"),
    [note, setNote] = useState(""),
    [reason, setReason] = useState(""),
    [amount, setAmount] = useState(""),
    [currency, setCurrency] = useState("CNY"),
    [basis, setBasis] = useState("");
  const [saved, setSaved] = useState(false);
  const [attempt, setAttempt] = useState<{ raw: string; id: string }>();
  useWorkspaceUnsaved(
    Boolean(note || at || until || person || reason || amount || basis),
  );
  const k = props.language === "en" ? 1 : 0;
  const t = (zh: string, en: string) => (k ? en : zh);
  const member = (id: string) =>
    props.assignees.find((x) => x.user_id === id)?.name ||
    (id === v?.me ? t("本人", "Me") : t("团队成员", "Team member"));
  const work = v?.data.assignments?.[topic],
    slot = v?.data.contacts?.[topic];
  const owner = v?.owner === v?.me,
    open = work && ["offered", "accepted", "reclaim_due"].includes(work.state);
  const locked = busy || Boolean(failure && failure !== 422);
  function change(x: Topic) {
    select(x);
    setSaved(false);
  }
  async function commit(action: string, extra: Record<string, unknown> = {}) {
    if (locked || !v) return;
    const body = {
      expected: v.revision,
      project_revision: v.project_revision,
      topic,
      action,
      ...extra,
    };
    const raw = JSON.stringify(body),
      id = attempt?.raw === raw ? attempt.id : crypto.randomUUID();
    setAttempt({ raw, id });
    setSaved(false);
    const ok = await request({ ...body, idempotency_key: id });
    if (!ok) return;
    setSaved(true);
    setAttempt(undefined);
    if (action === "contact" || action === "void") {
      setAt("");
      setNote("");
    }
    if (["offer", "decline", "return", "reclaim"].includes(action)) {
      setUntil("");
      setPerson("");
      setReason("");
    }
    if (action === "forecast" || action === "outcome") {
      setBasis("");
      setAmount("");
    }
  }
  const other = v?.overlaps.filter((r) => r.topic === topic) ?? [];
  const forecast = v?.data.forecast;
  const amountCents = cents(amount);
  const money = (value: number) =>
    (value / 100).toFixed(2) + " " + (forecast?.currency || currency);
  const closed = v?.stage === "won" || v?.stage === "lost";
  const states = {
    offered: t("待接收", "Offered"),
    accepted: t("办理中", "Accepted"),
    declined: t("已退回", "Declined"),
    reclaimed: t("已收回", "Reclaimed"),
    returned: t("已归还", "Returned"),
    reclaim_due: t("已暂停，待收回", "Paused, recall due"),
  };
  const labels = {
    unknown: t("缺少已核验接触", "No verified contact"),
    due: t("应当回访", "Follow-up due"),
    current: t("已核验", "Verified"),
    closed: t("已结项", "Closed"),
  };
  const draft = Boolean(note || at || until || person || reason);
  return (
    <section className={s.stack} aria-busy={busy}>
      <div className={s.line}>
        <h2>{t("回访与代岗", "Follow-up and cover")}</h2>
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => {
            setSaved(false);
            void request();
          }}
        >
          {busy ? t("正在核对…", "Checking…") : t("刷新记录", "Reload")}
        </button>
      </div>
      {error && (
        <p role="alert" className={s.warn}>
          {error}
        </p>
      )}
      {saved && !error && (
        <p role="status">
          {t("已保存，团队记录已更新。", "Saved to the project.")}
        </p>
      )}
      {v && (
        <>
          <div className={s.panel}>
            <div className={s.line}>
              <div className={s.note}>
                <b>{labels[v.followup.state]}</b>
                <span>
                  {v.followup.last
                    ? localInstant(v.followup.last)
                    : t(
                        "内部编辑不会计作客户联系。",
                        "Internal edits do not count as contact.",
                      )}
                </span>
              </div>
              {v.followup.due && (
                <span>
                  {t("建议回访时间", "Follow up by")}　
                  {localInstant(v.followup.due)}
                </span>
              )}
            </div>
            <div className={s.actions}>
              {(Object.keys(topics) as Topic[]).map((key) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={key === topic}
                  className={key === topic ? buttonClass : secondaryClass}
                  disabled={busy || (draft && key !== topic)}
                  onClick={() => change(key)}
                >
                  {topics[key][k]}
                  {v.data.contacts?.[key]?.pending
                    ? t(" · 待核", " · pending")
                    : ""}
                </button>
              ))}
            </div>
            {draft && (
              <div className={s.line}>
                <small>
                  {t(
                    "保存或清空当前记录后再切换主题。",
                    "Save or clear the draft to change topic.",
                  )}
                </small>
                <button
                  type="button"
                  className={secondaryClass}
                  onClick={() => {
                    setAt("");
                    setNote("");
                    setPerson("");
                    setReason("");
                    setUntil("");
                  }}
                  disabled={busy}
                >
                  {t("清空本主题输入", "Clear topic inputs")}
                </button>
              </div>
            )}
            {!!other.length && (
              <div className={s.warn}>
                {t(
                  "同一客户在其他项目中已有相同主题联系，建议先与同事核对。",
                  "Another project contacted this customer on the same topic. Coordinate first.",
                )}
                {other.map((x, i) => (
                  <p key={i}>
                    {localInstant(x.at)} · {channels[x.channel][k]}
                  </p>
                ))}
              </div>
            )}
            {v.partial && (
              <small>
                {t(
                  "仅核对最近更新的 100 条记录。",
                  "Only 100 recent records checked.",
                )}
              </small>
            )}
          </div>
          <div className={s.grid}>
            <div className={s.panel}>
              <h3>{t("客户接触记录", "Customer contact")}</h3>
              {slot?.verified && (
                <div className={s.card}>
                  <b>
                    {t("已核验", "Verified")} · {localInstant(slot.verified.at)}
                  </b>
                  <p>{slot.verified.note}</p>
                  <small>
                    {member(slot.verified.author)} /{" "}
                    {member(slot.verified.verifier!)}
                  </small>
                </div>
              )}
              {slot?.pending ? (
                <div className={s.card}>
                  <b>{t("待另一人核验", "Second reviewer needed")}</b>
                  <p>
                    {member(slot.pending.author)} ·{" "}
                    {localInstant(slot.pending.at)} ·{" "}
                    {channels[slot.pending.channel][k]}
                  </p>
                  <p>{slot.pending.note}</p>
                  {slot.pending.author !== v.me && (
                    <button
                      className={buttonClass}
                      type="button"
                      disabled={locked}
                      onClick={() => void commit("verify")}
                    >
                      {t("已查对记录，确认接触", "I checked the record")}
                    </button>
                  )}
                </div>
              ) : (
                <div className={s.fields}>
                  <label>
                    {t("实际接触时间", "Contact time")}
                    <input
                      type="datetime-local"
                      value={at}
                      onChange={(e) => setAt(e.target.value)}
                    />
                  </label>
                  <label>
                    {t("渠道", "Channel")}
                    <select
                      value={channel}
                      onChange={(e) => setChannel(e.target.value)}
                    >
                      {Object.entries(channels).map(([id, l]) => (
                        <option key={id} value={id}>
                          {l[k]}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              )}
              <label>
                {slot?.pending
                  ? t("撤回理由", "Reason to withdraw")
                  : t(
                      "可回查的依据或撤回理由",
                      "Source reference or withdrawal reason",
                    )}
                <textarea
                  maxLength={220}
                  rows={2}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
              </label>
              <div className={s.actions}>
                {!slot?.pending && (
                  <button
                    type="button"
                    className={buttonClass}
                    disabled={
                      locked ||
                      !at ||
                      note.trim().length < 2 ||
                      !Number.isFinite(Date.parse(at))
                    }
                    onClick={() =>
                      void commit("contact", {
                        channel,
                        note,
                        at: new Date(at).toISOString(),
                      })
                    }
                  >
                    {t("登记待核", "Submit for review")}
                  </button>
                )}
                {(slot?.pending || slot?.verified) &&
                  (owner ||
                    (slot.pending ?? slot.verified)?.author === v.me) && (
                    <button
                      type="button"
                      className={secondaryClass}
                      disabled={locked || note.trim().length < 2}
                      onClick={() => void commit("void", { note })}
                    >
                      {slot.pending
                        ? t("撤回待核项", "Withdraw pending")
                        : t("撤回已核记录", "Withdraw verified")}
                    </button>
                  )}
              </div>
            </div>
            <div className={s.panel}>
              <h3>{t("临时代岗", "Temporary cover")}</h3>
              <small>
                {t(
                  "仅记录分工，不变更权限。到期后由项目负责人收回。",
                  "No new privileges. The project owner recalls expired work.",
                )}
              </small>
              {work && (
                <div className={s.card}>
                  <b>
                    {states[work.state]} · {member(work.member)}
                  </b>
                  <p>{work.note}</p>
                  <small>
                    {localInstant(work.until)}　{work.reason}
                  </small>
                </div>
              )}
              {owner && !open && (
                <div className={s.fields}>
                  <label>
                    {t("接收人", "Covering teammate")}
                    <select
                      value={person}
                      onChange={(e) => setPerson(e.target.value)}
                    >
                      <option value="">
                        {t("选择同事", "Select teammate")}
                      </option>
                      {props.assignees
                        .filter(
                          (a) => a.user_id !== v.me && a.role !== "viewer",
                        )
                        .map((a) => (
                          <option key={a.user_id} value={a.user_id}>
                            {a.name}
                          </option>
                        ))}
                    </select>
                  </label>
                  <label>
                    {t("代岗截止", "Cover ends")}
                    <input
                      type="datetime-local"
                      value={until}
                      onChange={(e) => setUntil(e.target.value)}
                    />
                  </label>
                </div>
              )}
              {(owner ||
                (open &&
                  work.member === v.me &&
                  work.state !== "reclaim_due")) && (
                <label>
                  {open
                    ? t("归还、退回或收回理由", "Reason to return or recall")
                    : t("交接说明", "Handoff note")}
                  <input
                    value={reason}
                    maxLength={220}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
              )}
              <div className={s.actions}>
                {owner && !open && (
                  <button
                    type="button"
                    className={buttonClass}
                    disabled={
                      locked ||
                      !person ||
                      !until ||
                      !Number.isFinite(Date.parse(until)) ||
                      reason.trim().length < 2
                    }
                    onClick={() =>
                      void commit("offer", {
                        member: person,
                        at: new Date(until).toISOString(),
                        note: reason,
                      })
                    }
                  >
                    {t("发起交接", "Offer cover")}
                  </button>
                )}
                {open && owner && (
                  <button
                    type="button"
                    className={secondaryClass}
                    disabled={locked || reason.trim().length < 2}
                    onClick={() => void commit("reclaim", { note: reason })}
                  >
                    {t("收回任务", "Recall")}
                  </button>
                )}
                {work?.member === v.me && work.state === "offered" && (
                  <button
                    type="button"
                    className={buttonClass}
                    disabled={locked}
                    onClick={() => void commit("take")}
                  >
                    {t("接收", "Accept")}
                  </button>
                )}
                {work?.member === v.me &&
                  ["offered", "accepted"].includes(work.state) && (
                    <button
                      type="button"
                      className={secondaryClass}
                      disabled={locked || reason.trim().length < 2}
                      onClick={() =>
                        void commit(
                          work.state === "accepted" ? "return" : "decline",
                          { note: reason },
                        )
                      }
                    >
                      {work.state === "accepted"
                        ? t("归还", "Return")
                        : t("退回", "Decline")}
                    </button>
                  )}
              </div>
              {!open && !owner && !work && (
                <p className={s.muted}>
                  {t("当前主题还没有交接。", "No handoff for this topic.")}
                </p>
              )}
            </div>
          </div>
          <div className={s.panel}>
            <h3>{t("预测复盘", "Forecast review")}</h3>
            {forecast && (
              <div>
                <span className={s.amount}>{money(forecast.cents)}</span> ·{" "}
                {localInstant(forecast.at)}
                <p>{forecast.note}</p>
              </div>
            )}
            {v.data.outcome ? (
              <div className={s.card}>
                <b>
                  {t("实际金额", "Actual")} {money(v.data.outcome.cents)}　
                  {t("偏差", "Variance")} {money(v.data.outcome.variance_cents)}
                </b>
                <p>{v.data.outcome.note}</p>
              </div>
            ) : owner && Boolean(forecast) === closed ? (
              <>
                <div className={s.fields}>
                  <label>
                    {forecast
                      ? t("实际金额", "Actual")
                      : t("预计金额", "Forecast")}
                    <input
                      inputMode="decimal"
                      value={amount}
                      onChange={(e) => setAmount(e.target.value)}
                    />
                  </label>
                  <label>
                    {t("币种", "Currency")}
                    <select
                      disabled={!!forecast}
                      value={forecast?.currency ?? currency}
                      onChange={(e) => setCurrency(e.target.value)}
                    >
                      {["CNY", "EUR", "USD", "GBP", "SGD"].map((c) => (
                        <option key={c}>{c}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {forecast
                      ? t("偏差原因", "Reason")
                      : t("预测依据", "Basis")}
                    <input
                      value={basis}
                      maxLength={220}
                      onChange={(e) => setBasis(e.target.value)}
                    />
                  </label>
                </div>
                <small>
                  {t(
                    "记录锁定后不能覆盖。失单的实际金额应为零。",
                    "Frozen entries cannot be overwritten. Enter zero for a lost deal.",
                  )}
                </small>
                <button
                  type="button"
                  className={secondaryClass}
                  disabled={
                    locked ||
                    amountCents === null ||
                    basis.trim().length < 2 ||
                    (v.stage === "lost" && amountCents !== 0) ||
                    (!forecast && amountCents === 0)
                  }
                  onClick={() =>
                    void commit(forecast ? "outcome" : "forecast", {
                      cents: amountCents,
                      note: basis,
                      currency: forecast?.currency ?? currency,
                    })
                  }
                >
                  {forecast
                    ? t("登记实际结果", "Record outcome")
                    : t("锁定本期预测", "Freeze forecast")}
                </button>
              </>
            ) : (
              <small>
                {forecast
                  ? t(
                      "赢单或失单后可由项目负责人登记结果。",
                      "The project owner can record the outcome once closed.",
                    )
                  : t(
                      "只有项目负责人可在结项前锁定预测。",
                      "Only the project owner can freeze the forecast before close.",
                    )}
              </small>
            )}
          </div>
        </>
      )}
    </section>
  );
}
