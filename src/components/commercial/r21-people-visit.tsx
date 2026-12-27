"use client";
import { useState, useRef, useEffect, type FormEvent } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { useIdempotency } from "./use-commercial-action";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { failureText, type TeamPanelProps } from "./r21-shared";

type Props = {
  props: Omit<TeamPanelProps, "opportunity">;
  t: (zh: string, en: string) => string;
  url: string;
  members: { name: string; user_id: string }[];
  onVerified: () => void;
};
type Topic = "pain" | "metric" | "constraint";
type Meeting = { id: string; at: string; facts: string };
type Discovery = {
  revision: number;
  signal_revision: string;
  closed: boolean;
  meetings: Meeting[];
  questions: Array<{
    topic: string;
    fact: null | { meeting_id: string; quote: string };
  }>;
};
const topics: Topic[] = ["pain", "metric", "constraint"];
function quoteOf(data: Discovery, topic: Topic) {
  return data.questions.find((q) => q.topic === topic)?.fact?.quote;
}
function nextTopic(data: Discovery): Topic {
  return !quoteOf(data, "pain")
    ? "pain"
    : !quoteOf(data, "metric")
      ? "metric"
      : "constraint";
}

export function FirstVisit({ props, url, t, members, onVerified }: Props) {
  const { onExpired, onForbidden, token, lang, userId, persona } = props;
  const [data, setData] = useState<Discovery>();
  const [meeting, setMeeting] = useState("");
  const [topic, setTopic] = useState<Topic>("pain");
  const [quote, setQuote] = useState("");
  const [editing, dirty] = useState(false);
  const [confirmed, confirm] = useState(false);
  const [error, fail] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, saved] = useState<"visit" | "fact">();
  const [pending, pick] = useState("");
  const release = useWorkspaceUnsaved(editing);
  const key = useIdempotency();
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const base = url.replace(/staffing$/, "");
  const pursuit = base + "sales-development/pursuit";
  const record = data?.meetings.find((m) => m.id === meeting);
  const ready =
    !!data &&
    !!quoteOf(data, "pain") &&
    !!(quoteOf(data, "metric") || quoteOf(data, "constraint"));
  const names = {
    pain: t("业务影响", "Business impact"),
    metric: t("成功指标", "Success metric"),
    constraint: t("实施约束", "Implementation constraint"),
  };
  const discard = () =>
    !editing ||
    window.confirm(
      t(
        "放弃未保存的首访编辑？",
        "Discard your unsaved changes to this visit?",
      ),
    );
  function reset() {
    setQuote("");
    confirm(false);
    fail("");
    dirty(false);
    release();
  }
  function change() {
    fail("");
    saved(undefined);
    dirty(true);
    confirm(false);
  }
  async function load(
    kind?: "visit" | "fact",
    fields?: Record<string, unknown>,
  ) {
    if (busy) return;
    controller.current?.abort();
    const current = new AbortController();
    const signal = current.signal;
    controller.current = current;
    setBusy(true);
    fail("");
    saved(undefined);
    let selected = pending || meeting;
    let stored = false;
    try {
      let board: Discovery | undefined;
      if (fields && kind) {
        const init = {
          signal,
          method: "POST",
          body: JSON.stringify({
            ...fields,
            idempotency_key: key([kind, fields]),
          }),
        };
        if (kind === "visit") {
          const result = await commercialRequest<{ id: string }>(
            base + "meetings",
            token,
            init,
          );
          if (signal.aborted) return;
          selected = result.id;
          pick(selected);
          setData(undefined);
        } else {
          board = await commercialRequest<Discovery>(pursuit, token, init);
          if (signal.aborted) return;
          onVerified();
        }
        reset();
        stored = true;
        saved(kind);
      }
      if (!board)
        board = await commercialRequest<Discovery>(pursuit, token, { signal });
      if (signal.aborted) return;
      reset();
      setData(board);
      setMeeting(
        board.meetings.find((m) => m.id === selected)?.id ??
          board.meetings[0]?.id ??
          "",
      );
      pick("");
      setTopic(nextTopic(board));
    } catch (err) {
      if (signal.aborted) return;
      const code = err instanceof CommercialApiError ? err.status : 0;
      if ([401, 403, 404].includes(code)) {
        setData(undefined);
        reset();
        if (code === 401) onExpired();
        if (code === 403)
          onForbidden(
            err instanceof CommercialApiError &&
              err.code === "source_access_denied"
              ? "source"
              : undefined,
          );
      }
      fail(
        stored
          ? t("已保存，请重新载入会谈。", "Saved. Reload the visit list.")
          : failureText(lang, code),
      );
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!confirmed || !data || busy || data.closed) return;
    if (!meeting) {
      const f = new FormData(e.currentTarget);
      const field = (name: string) => String(f.get(name) ?? "").trim();
      const facts = field("customer_facts");
      const next = field("next_action");
      if (facts.length < 4 || !next) {
        fail(
          t(
            "客户事实至少四个字符，请填写下一步。",
            "Record at least four characters of confirmed facts and a next action.",
          ),
        );
        return;
      }
      const at = field("due_at");
      if (
        at &&
        (!Number.isFinite(Date.parse(at)) || Date.parse(at) <= Date.now())
      ) {
        fail(t("请选择未来的跟进时间。", "Choose a future due date."));
        return;
      }
      void load("visit", {
        role: field("role"),
        customer_facts: facts,
        next_action: next,
        next_contact: field("next_contact"),
        unconfirmed: field("unconfirmed"),
        owner_id: field("owner_id"),
        ...(at ? { due_at: new Date(at).toISOString() } : {}),
      });
    } else {
      const exact = quote.trim();
      if (
        !record ||
        exact.length < 4 ||
        exact.length > 600 ||
        !record.facts.includes(exact)
      ) {
        fail(
          t(
            "请从本次会谈的已确认事实中摘录连续原文，长度 4 至 600 字符。",
            "Copy 4–600 consecutive characters from the confirmed facts of this visit.",
          ),
        );
        return;
      }
      const prev = data.questions.find((q) => q.topic === topic)?.fact;
      if (prev?.meeting_id === meeting && prev.quote === exact) {
        fail(
          t(
            "本项已核实过这段原文。",
            "This excerpt is already confirmed for this topic.",
          ),
        );
        return;
      }
      void load("fact", {
        action: "fact",
        meeting_id: meeting,
        quote: exact,
        topic,
        expected_revision: data.revision,
        signal_revision: data.signal_revision,
      });
    }
  }
  return (
    <details
      data-section="visit"
      onToggle={(event) => {
        if (event.currentTarget.open && !busy && !data) void load();
      }}
    >
      <summary>{t("首访与需求核实", "First visit and discovery")}</summary>
      <p className="r21-muted">
        {t(
          "先登记首访或选择已有会谈，再逐项摘录。排班需核实业务影响，并核实成功指标或实施约束中的一项。",
          "Record a visit or select an existing one. Before booking, confirm the business impact and either a success metric or an implementation constraint.",
        )}
      </p>
      {busy && <p role="status">{t("正在核实会谈…", "Checking visits…")}</p>}
      {error && <p role="alert">{error}</p>}
      {status && (
        <p role="status">
          {status === "visit"
            ? t(
                "首访和跟进行动已保存，请摘录客户原话。",
                "Visit and follow-up saved. Select the customer’s exact words.",
              )
            : t("原文已核实。", "Excerpt confirmed.")}
        </p>
      )}
      <button
        type="button"
        disabled={busy}
        onClick={() => {
          if (discard()) void load();
        }}
      >
        {t("刷新首访", "Reload visits")}
      </button>
      {data && (
        <>
          <ul>
            {topics.map((k) => (
              <li key={k}>
                <strong>{names[k]}</strong> ·{" "}
                {quoteOf(data, k) || t("未核实", "Unconfirmed")}
              </li>
            ))}
          </ul>
          {ready && (
            <p role="status">
              {t(
                "排班所需事实已核实，可查看售前排班。",
                "Discovery complete. Check availability below.",
              )}
            </p>
          )}
          {data.closed ? (
            <p>{t("商机已关闭。", "This opportunity is closed.")}</p>
          ) : (
            <>
              <label>
                {t("会谈记录", "Visit record")}
                <select
                  disabled={busy}
                  value={meeting}
                  onChange={(e) => {
                    if (discard()) {
                      reset();
                      saved(undefined);
                      setMeeting(e.target.value);
                    }
                  }}
                >
                  <option value="">
                    {t("添加会谈", "Record a new visit")}
                  </option>
                  {data.meetings.map((m) => (
                    <option key={m.id} value={m.id}>
                      {new Date(m.at).toLocaleString(
                        lang === "en" ? "en-GB" : "zh-CN",
                      )}{" "}
                      · {m.facts.slice(0, 44)}
                    </option>
                  ))}
                </select>
              </label>
              <form key={meeting} onSubmit={submit}>
                {!meeting ? (
                  <fieldset
                    className="r21-grid"
                    disabled={busy}
                    onChange={change}
                  >
                    <label>
                      {t("会谈岗位", "Visit role")}
                      <select
                        name="role"
                        defaultValue={persona === "sa" ? "sa" : "sales"}
                      >
                        <option value="sales">{t("销售", "Sales")}</option>
                        <option value="sa">{t("售前", "Presales")}</option>
                      </select>
                    </label>
                    <label>
                      {t("客户确认的事实", "Confirmed customer facts")}
                      <textarea
                        name="customer_facts"
                        rows={5}
                        minLength={4}
                        maxLength={4000}
                        required
                      />
                    </label>
                    <label>
                      {t("待核实事项", "Open questions")}
                      <textarea name="unconfirmed" maxLength={4000} />
                    </label>
                    <label>
                      {t("下次接触对象", "Next contact")}
                      <input name="next_contact" maxLength={240} />
                    </label>
                    <label>
                      {t("跟进行动", "Follow-up action")}
                      <textarea required name="next_action" maxLength={4000} />
                    </label>
                    <label>
                      {t("跟进人", "Follow-up owner")}
                      <select name="owner_id" required defaultValue={userId}>
                        {members.map((m) => (
                          <option key={m.user_id} value={m.user_id}>
                            {m.name} · {m.user_id.slice(-6)}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      {t(
                        "跟进期限（本地时间，可选）",
                        "Due date (local time, optional)",
                      )}
                      <input name="due_at" type="datetime-local" />
                    </label>
                  </fieldset>
                ) : (
                  <fieldset disabled={busy}>
                    <label>
                      {t("核实事项", "Discovery topic")}
                      <select
                        value={topic}
                        onChange={(e) => {
                          setTopic(e.target.value as Topic);
                          change();
                          setQuote("");
                        }}
                      >
                        {topics.map((k) => (
                          <option key={k} value={k}>
                            {names[k]}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      {t(
                        "从已确认事实选择原文",
                        "Select text from confirmed facts",
                      )}
                      <textarea
                        rows={4}
                        readOnly
                        value={record?.facts ?? ""}
                        onSelect={(e) => {
                          const v = e.currentTarget;
                          const text = v.value.slice(
                            v.selectionStart,
                            v.selectionEnd,
                          );
                          if (text && text !== quote) {
                            change();
                            setQuote(text);
                          }
                        }}
                      />
                    </label>
                    <label>
                      {t("原文摘录", "Exact excerpt")}
                      <textarea
                        required
                        rows={3}
                        value={quote}
                        maxLength={600}
                        onChange={(e) => {
                          change();
                          setQuote(e.target.value);
                        }}
                      />
                    </label>
                    <p className="r21-muted">
                      {t(
                        "修改已核实事项会使旧预约依据过期，并重置下方排班表单。",
                        "Changing a confirmed fact invalidates the basis of earlier bookings and resets the booking form.",
                      )}
                    </p>
                  </fieldset>
                )}
                <label>
                  <input
                    type="checkbox"
                    required
                    disabled={busy}
                    checked={confirmed}
                    onChange={(e) => confirm(e.target.checked)}
                  />
                  {!meeting
                    ? t(
                        "确认客户事实与待核事项已分开，并分派跟进行动",
                        "I separated confirmed facts from open questions and approve assigning the follow-up",
                      )
                    : t(
                        "我已核对原文及事项，确认更新",
                        "I checked the excerpt and topic and approve this update",
                      )}
                </label>
                <button className="primary" disabled={busy || !confirmed}>
                  {!meeting
                    ? t("保存会谈并分派", "Save visit and assign")
                    : t("确认摘录", "Confirm excerpt")}
                </button>
              </form>
            </>
          )}
        </>
      )}
    </details>
  );
}
