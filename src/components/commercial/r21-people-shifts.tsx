"use client";
import { useEffect, useState, useRef, type FormEvent } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { useIdempotency } from "./use-commercial-action";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import type { TeamPanelProps } from "./r21-shared";
import styles from "./r21-people.module.css";

type Translate = (zh: string, en: string) => string;
type Period = { start: string; end: string };
export type Shift = {
  timezone: string;
  days: number[];
  skills: string[];
  languages: string[];
  max_load: number;
  opens: string;
  closes: string;
  away: Period[];
};
type ShiftProps = {
  data: {
    members: Array<{
      name: string;
      user_id: string;
      roles: string[];
      shift?: Shift | null;
    }>;
    escalation?: { wait_minutes: number; user_id: string | null };
  };
  save: (body: Record<string, unknown>) => Promise<void>;
  mark: (b: boolean) => void;
  busy: boolean;
  t: Translate;
};
function local(value: string) {
  if (!value) return "";
  const at = new Date(value);
  return new Date(+at - at.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}
function iso(v: FormDataEntryValue | null) {
  return new Date(String(v)).toISOString();
}
function tags(v: FormDataEntryValue | null) {
  return String(v ?? "")
    .split(/[，,]/)
    .map((v) => v.trim())
    .filter(Boolean);
}

export function ShiftEditor({ data, save, mark, busy, t }: ShiftProps) {
  const [uid, select] = useState("");
  const [away, setAway] = useState<Array<Period & { key: number }>>([]);
  const counter = useRef(30);
  const m = data.members.find((m) => m.user_id === uid);
  const shift = m?.shift;
  const options = (people: typeof data.members) =>
    people.map((m) => (
      <option key={m.user_id} value={m.user_id}>
        {m.name} · {m.user_id.slice(-6)}
      </option>
    ));
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    if (!uid) {
      void save({
        action: "escalation",
        user_id: f.get("coordinator") || null,
        wait_minutes: Number(f.get("wait_minutes")),
      });
      return;
    }
    void save({
      action: "shift",
      user_id: uid,
      timezone: f.get("timezone"),
      opens: f.get("opens"),
      closes: f.get("closes"),
      max_load: Number(f.get("max_load")),
      days: tags(f.get("days")).map(Number),
      skills: tags(f.get("skills")),
      languages: tags(f.get("languages")),
      away: away.map(({ key }) => ({
        start: iso(f.get("start" + key)),
        end: iso(f.get("end" + key)),
      })),
    });
  }
  return (
    <details data-section="shift">
      <summary>{t("售前班次与升级", "Presales shifts and escalation")}</summary>
      <label>
        {t("选择设置项或排班成员", "Choose a rule or team member")}
        <select
          value={uid}
          disabled={busy}
          onChange={(e) => {
            select(e.target.value);
            setAway(
              (
                data.members.find((m) => m.user_id === e.target.value)?.shift
                  ?.away ?? []
              ).map((v, key) => ({ ...v, key })),
            );
          }}
        >
          <option value="">{t("无人接单升级", "Unclaimed requests")}</option>
          {options(data.members)}
        </select>
      </label>
      <form key={uid} onChange={() => mark(true)} onSubmit={submit}>
        {!uid ? (
          <>
            <fieldset className="r21-grid" disabled={busy}>
              <label>
                {t("候补负责人", "Escalation owner")}
                <select
                  name="coordinator"
                  defaultValue={data.escalation?.user_id ?? ""}
                >
                  <option value="">
                    {t("回到申请人", "Original requester")}
                  </option>
                  {options(
                    data.members.filter((m) =>
                      m.roles.some((r) => r === "sa" || r === "manager"),
                    ),
                  )}
                </select>
              </label>
              <label>
                {t("最长等待（分钟）", "Maximum wait (minutes)")}
                <input
                  name="wait_minutes"
                  required
                  type="number"
                  min={1}
                  max={1440}
                  defaultValue={data.escalation?.wait_minutes ?? 30}
                />
              </label>
            </fieldset>
            <p className="r21-muted">
              {t(
                "开场前 15 分钟、超过等待时间或连续两次退回即升级。负责人不具备项目岗位时回到申请人。",
                "Escalate 15 minutes before start, at timeout or after two returns. The requester covers if the coordinator has no project role.",
              )}
            </p>
          </>
        ) : (
          <>
            <p className="r21-muted">
              {t(
                "班次按成员时区，休假按当前浏览器时区。技能和语言用逗号分隔。",
                "Working hours use the member’s time zone. Leave uses your browser’s time zone. Separate skills and languages with commas.",
              )}
            </p>
            <fieldset disabled={busy} className="r21-grid">
              <label>
                {t("成员时区", "Member time zone")}
                <input
                  name="timezone"
                  required
                  defaultValue={
                    shift?.timezone ??
                    Intl.DateTimeFormat().resolvedOptions().timeZone
                  }
                  placeholder="Asia/Singapore"
                />
              </label>
              <label>
                {t("工作日（1 周一至 7 周日）", "Days (1 Mon to 7 Sun)")}
                <input
                  required
                  name="days"
                  defaultValue={(shift?.days ?? [1, 2, 3, 4, 5]).join(",")}
                />
              </label>
              <label>
                {t("上班", "Shift start")}
                <input
                  required
                  type="time"
                  name="opens"
                  defaultValue={shift?.opens ?? "09:00"}
                />
              </label>
              <label>
                {t("下班", "Shift end")}
                <input
                  required
                  type="time"
                  name="closes"
                  defaultValue={shift?.closes ?? "18:00"}
                />
              </label>
              <label>
                {t("技能", "Skills")}
                <input
                  name="skills"
                  placeholder="AI, CRM"
                  defaultValue={shift?.skills.join(", ")}
                />
              </label>
              <label>
                {t("语言", "Languages")}
                <input
                  name="languages"
                  placeholder="en, zh"
                  defaultValue={shift?.languages.join(", ")}
                />
              </label>
              <label>
                {t("待完成预约上限", "Open booking limit")}
                <input
                  required
                  type="number"
                  name="max_load"
                  min={1}
                  max={80}
                  defaultValue={shift?.max_load ?? 4}
                />
              </label>
            </fieldset>
            {away.map(({ start, end, key }) => (
              <fieldset key={key} className="r21-grid" disabled={busy}>
                <label>
                  {t("休假开始", "Leave starts")}
                  <input
                    type="datetime-local"
                    name={"start" + key}
                    required
                    defaultValue={local(start)}
                  />
                </label>
                <label>
                  {t("休假结束", "Leave ends")}
                  <input
                    type="datetime-local"
                    name={"end" + key}
                    required
                    defaultValue={local(end)}
                  />
                </label>
                <button
                  type="button"
                  onClick={() => {
                    setAway(away.filter((a) => a.key !== key));
                    mark(true);
                  }}
                >
                  {t("移除此段", "Remove leave")}
                </button>
              </fieldset>
            ))}
            <button
              disabled={busy || away.length >= 24}
              type="button"
              onClick={() => {
                setAway([
                  ...away,
                  { start: "", end: "", key: counter.current++ },
                ]);
                mark(true);
              }}
            >
              {t("添加休假", "Add leave")}
            </button>{" "}
          </>
        )}
        <button disabled={busy} className="primary">
          {uid
            ? t("保存班次", "Save shift")
            : t("保存升级规则", "Save escalation")}
        </button>
      </form>
    </details>
  );
}

type Candidate = {
  user_id: string;
  name: string;
  configured: boolean;
  timezone: string | null;
  load: number;
  limit: number | null;
  skills: string[];
  languages: string[];
  reasons: string[];
};
type Match = {
  revision: number;
  signal_revision: string;
  ready: boolean;
  shared: boolean;
  stale: boolean;
  live: boolean;
  slot:
    | null
    | (Period & {
        requester: string;
        assignee: string | null;
        deliverable: string;
        state: string;
        skill?: string;
        language?: string;
        reason?: string;
      });
  rows: Candidate[];
  escalation: null | {
    active: boolean;
    due: string;
    dispatched: boolean;
    coordinator: string;
    repeated: boolean;
  };
};
const issues: Record<string, [string, string]> = {
  hours: ["班次外", "Outside shift"],
  language: ["语言不符", "Language mismatch"],
  skill: ["技能不符", "Skill mismatch"],
  away: ["休假", "On leave"],
  capacity: ["满负荷", "At capacity"],
  conflict: ["时间冲突", "Overlap"],
  expiry: ["授权不覆盖全程", "Cover expires"],
};
type DutyProps = {
  props: Omit<TeamPanelProps, "opportunity">;
  admin: boolean;
  url: string;
  t: Translate;
  person: (id: string) => string;
};

export function DutyPlanner({ props, url, t, person, admin }: DutyProps) {
  const { token, userId, lang, onExpired, onForbidden } = props;
  const [data, show] = useState<Match>();
  const [query, search] = useState("");
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  const [saved, done] = useState(false);
  const [editing, dirty] = useState(false);
  const release = useWorkspaceUnsaved(editing);
  const requestKey = useIdempotency();
  const control = useRef<AbortController | null>(null);
  useEffect(() => () => control.current?.abort(), []);
  async function read(q: string, cmd?: Record<string, unknown>) {
    control.current?.abort();
    const controller = new AbortController();
    const signal = controller.signal;
    control.current = controller;
    fail("");
    wait(true);
    done(false);
    let sent = false;
    try {
      if (cmd && data) {
        const payload = {
          ...cmd,
          expected_revision: data.revision,
          signal_revision: data.signal_revision,
        };
        await commercialRequest(
          url.replace(/staffing$/, "sales-development/pursuit"),
          token,
          {
            method: "POST",
            body: JSON.stringify({
              ...payload,
              idempotency_key: requestKey(payload),
            }),
            signal,
          },
        );
        if (signal.aborted) return;
        sent = true;
        done(true);
        release();
        dirty(false);
        show(undefined);
      }
      const result = await commercialRequest<Match>(
        url + "/matches" + (q ? "?" + q : ""),
        token,
        { signal },
      );
      if (signal.aborted) return;
      search(q);
      show(result);
    } catch (err) {
      if (signal.aborted) return;
      if (
        err instanceof CommercialApiError &&
        [401, 403, 404].includes(err.status)
      ) {
        show(undefined);
        release();
        dirty(false);
        if (err.status === 401) onExpired();
        if (err.status === 403)
          onForbidden(
            err.code === "source_access_denied" ? "source" : undefined,
          );
        fail(
          t(
            "权限已变化，请核实项目访问范围。",
            "Access changed. Check project permissions.",
          ),
        );
      } else
        fail(
          sent
            ? t(
                "操作已保存，刷新失败。请重新查看。",
                "Saved. Reload the current schedule.",
              )
            : t(
                "时段、资料或负荷可能有变化，请刷新并核对输入。",
                "Refresh and check the time, evidence and workload.",
              ),
        );
    } finally {
      if (!signal.aborted) wait(false);
    }
  }
  function lookup(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const q = new URLSearchParams({
      start: iso(f.get("start")),
      minutes: String(f.get("minutes")),
      skill: String(f.get("skill")).trim(),
      language: String(f.get("language")).trim(),
    });
    void read(q.toString());
  }
  const slot = data?.live ? data.slot : null;
  const notice = data?.escalation;
  const pool = t("值班池", "Duty pool");
  const pick =
    data?.rows.filter(
      (r) => !r.reasons.length && r.user_id !== slot?.assignee,
    ) ?? [];
  const mine = slot?.assignee === userId;
  const owns = slot?.requester === userId;
  const waiting = slot?.state === "request";
  const canReply =
    waiting &&
    !data?.stale &&
    !!slot &&
    (mine || !slot.assignee) &&
    !!data?.rows.some((r) => r.user_id === userId && !r.reasons.length);
  const dispatch = !!notice?.active && notice.coordinator === userId;
  const canWithdraw = !!slot && (admin || mine || owns);
  const stamp = (v: string) =>
    new Date(v).toLocaleString(lang === "en" ? "en-GB" : "zh-CN");
  function act(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const action = (
      (e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null
    )?.value;
    if (!action) return;
    const assignee = f.get("assignee") || null;
    if (action === "offer") {
      const q = new URLSearchParams(query);
      void read("", {
        action,
        start: q.get("start"),
        minutes: Number(q.get("minutes")),
        skill: q.get("skill"),
        language: q.get("language"),
        assignee,
        deliverable: f.get("deliverable"),
      });
    } else
      void read("", {
        action,
        reason: f.get("reason"),
        ...(action === "dispatch" ? { assignee } : {}),
      });
  }
  return (
    <section data-section="booking">
      <div className={styles.heading}>
        <h3 tabIndex={-1}>{t("售前预约", "Presales booking")}</h3>
        <button disabled={busy} onClick={() => void read(query)}>
          {data
            ? t("刷新预约", "Refresh booking")
            : t("查看售前排班", "Check availability")}
        </button>
      </div>
      {busy && (
        <p role="status">{t("核实可用时段…", "Checking availability…")}</p>
      )}
      {error && <p role="alert">{error}</p>}
      {saved && (
        <p role="status">
          {t("已保存内部安排。", "Internal booking updated.")}
        </p>
      )}
      {data &&
        (!data.shared ? (
          <p>
            {t(
              "双方须有共同的资料权限。",
              "Both parties need access to the sources.",
            )}
          </p>
        ) : (
          <>
            {slot ? (
              <>
                <p>
                  <strong>
                    {waiting
                      ? t("待接单", "Awaiting acceptance")
                      : t("已接单", "Accepted")}
                  </strong>{" "}
                  · {person(slot.requester)} →{" "}
                  {slot.assignee ? person(slot.assignee) : pool}
                </p>
                <p>
                  {stamp(slot.start)} – {stamp(slot.end)} ·{" "}
                  {[slot.deliverable, slot.skill, slot.language, slot.reason]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                {data.stale && (
                  <p role="alert">
                    {t(
                      "依据已变，请撤回后重提。",
                      "Evidence changed. Withdraw and rebook.",
                    )}
                  </p>
                )}
                {notice && (
                  <p>
                    {notice.dispatched
                      ? t(
                          "已转派，待本人确认",
                          "Reassigned, awaiting personal acceptance",
                        )
                      : notice.active
                        ? notice.repeated
                          ? t("连续退回，已升级", "Escalated after two returns")
                          : t("无人接单，已升级", "Unclaimed request escalated")
                        : t("预计升级", "Escalates at") +
                          " " +
                          stamp(notice.due)}{" "}
                    · {person(notice.coordinator)}
                  </p>
                )}
              </>
            ) : !data.ready ? (
              <p>
                {t(
                  "请在开放的商机中先核实业务影响和验证条件。",
                  "Confirm the impact and a metric or constraint on an open opportunity first.",
                )}
              </p>
            ) : (
              <>
                {data.slot?.reason && (
                  <p>
                    {t("上次处理意见", "Last response")} · {data.slot.reason}
                  </p>
                )}
                <form
                  onSubmit={lookup}
                  onChange={() => {
                    search("");
                    dirty(true);
                  }}
                >
                  <fieldset className="r21-grid" disabled={busy}>
                    <label>
                      {t("开始（本地时间）", "Start (local time)")}
                      <input name="start" type="datetime-local" required />
                    </label>
                    <label>
                      {t("分钟", "Minutes")}
                      <input
                        name="minutes"
                        type="number"
                        min={15}
                        max={240}
                        required
                        defaultValue={60}
                      />
                    </label>
                    <label>
                      {t("所需技能", "Required skill")}
                      <input maxLength={48} name="skill" placeholder="AI" />
                    </label>
                    <label>
                      {t("工作语言", "Working language")}
                      <input maxLength={48} name="language" placeholder="en" />
                    </label>
                  </fieldset>
                  <button disabled={busy}>
                    {t("匹配售前", "Find specialists")}
                  </button>
                </form>
              </>
            )}
            {(query || slot) && !data.stale && (
              <>
                <p className="r21-muted">
                  {t(
                    "优先列出匹配且已排班的成员，再按未完成预约占比排列。未排班者可接不限技能及语言的预约。",
                    "Eligible scheduled members first, then lowest load. Unscheduled members can take requests without required skills or language.",
                  )}
                </p>
                <div
                  className={styles.scroll + " " + styles.availability}
                  role="region"
                  tabIndex={0}
                  aria-label={t(
                    "售前负荷与排班",
                    "Presales workload and availability",
                  )}
                >
                  <table>
                    <thead>
                      <tr>
                        <th>{t("售前 / 时区", "Specialist / Zone")}</th>
                        <th>{t("负荷", "Load")}</th>
                        <th>{t("匹配结果", "Availability")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.rows.map((r) => (
                        <tr key={r.user_id}>
                          <td>
                            {r.name}
                            <br />
                            <small>
                              {r.timezone ?? t("未设班次", "Unscheduled")}
                            </small>
                          </td>
                          <td>
                            {r.load} / {r.limit ?? "—"}
                            {r.limit != null && r.limit > 0 && (
                              <meter
                                className={styles.meter}
                                aria-label={
                                  t("已用负荷", "Assigned load") +
                                  " · " +
                                  r.name
                                }
                                min={0}
                                max={r.limit}
                                value={Math.min(r.load, r.limit)}
                              />
                            )}
                          </td>
                          <td>
                            {r.reasons
                              .map((v) => t(...issues[v]))
                              .join(" · ") || (
                              <span className={styles.tag}>
                                {t("可预约", "Available")}
                              </span>
                            )}
                            <br />
                            <small>
                              {[...r.skills, ...r.languages].join(" · ")}
                            </small>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {!pick.length && dispatch && (
                  <p>
                    {t(
                      "当前没有可转派的候补人员。请联系申请人撤回改期，或调整排班后刷新。",
                      "No eligible backup. Ask the requester to reschedule or refresh after updating shifts.",
                    )}
                  </p>
                )}
                {!pick.length && !slot && (
                  <p>
                    {t(
                      "没有匹配人员，请调整条件。",
                      "No matches. Change the criteria.",
                    )}
                  </p>
                )}
              </>
            )}
            {((!slot && query && data.ready && !!pick.length) ||
              (slot &&
                (canReply || canWithdraw || (dispatch && !!pick.length)))) && (
              <form onSubmit={act} onChange={() => dirty(true)}>
                <fieldset className="r21-grid" disabled={busy}>
                  {(!slot || dispatch) && !!pick.length && (
                    <label>
                      {t("接单人", "Assign to")}
                      <select name="assignee">
                        {!slot && <option value="">{pool}</option>}
                        {pick.map((r) => (
                          <option key={r.user_id} value={r.user_id}>
                            {r.name} · {r.user_id.slice(-6)}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  {!slot ? (
                    <label>
                      {t("预期产出", "Expected deliverable")}
                      <input
                        required
                        name="deliverable"
                        minLength={4}
                        maxLength={600}
                      />
                    </label>
                  ) : (
                    <label>
                      {t("办理说明", "Response note")}
                      <input
                        required
                        name="reason"
                        minLength={2}
                        maxLength={160}
                      />
                    </label>
                  )}
                </fieldset>
                <fieldset disabled={busy} className={styles.commands}>
                  {!slot && (
                    <button className="primary" value="offer">
                      {t("提交内部预约", "Request booking")}
                    </button>
                  )}
                  {canReply && (
                    <button value="accept" className="primary">
                      {t("本人接单", "Accept personally")}
                    </button>
                  )}
                  {dispatch && !!pick.length && (
                    <button value="dispatch">
                      {t("转派待确认", "Reassign for acceptance")}
                    </button>
                  )}
                  {waiting && mine && (
                    <button value="return">{t("退回", "Return")}</button>
                  )}
                  {canWithdraw &&
                    slot?.assignee &&
                    !data.stale &&
                    (waiting || mine) &&
                    !!pick.length && (
                      <button value="release">
                        {t("转值班池", "Release to pool")}
                      </button>
                    )}
                  {canWithdraw && (
                    <button value="withdraw">
                      {t("撤回预约", "Withdraw booking")}
                    </button>
                  )}
                </fieldset>
              </form>
            )}
          </>
        ))}
    </section>
  );
}
