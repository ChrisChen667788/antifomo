"use client";
import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { CommercialIcon } from "./icons";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { useTask } from "./r21-work";
import { stageName, type TeamPanelProps } from "./r21-shared";
import { useIdempotency } from "./use-commercial-action";
import { useReturnState } from "./workspace-navigation";
import styles from "./r22-daily.module.css";

type Props = Omit<TeamPanelProps, "opportunity"> & {
  projects: TeamPanelProps["opportunity"][];
  open: (id: string, tool: string) => void;
  zone: string;
};
const flags = {
  lot_risk: ["标包有阻断项", "Lot blocked"],
  lot_decide: ["待标包决策", "Lot decision"],
  lot_check: ["核对交接清单", "Check bid handoff"],
  lot_fill: ["资格待补件", "Bid evidence needed"],
  customer_source: ["客户依据有变", "Customer evidence changed"],
  single: ["客户单线联系", "Single contact"],
  customer_delay: ["客户行动阻塞", "Customer action blocked"],
  customer_review: ["客户计划待复核", "Review deal plan"],
  escalation: ["升级或防复发逾期", "Escalation or late follow-up"],
  renew: ["续约待销售接手", "Renewal handoff"],
  sla: ["服务超时", "SLA breached"],
  stale: ["承诺已失效", "Terms expired or changed"],
  blocked: ["退回待处理", "Changes requested"],
  overdue: ["行动逾期", "Action overdue"],
  expires: ["承诺即将到期", "Terms expire within 24h"],
  today: ["24 小时内到期", "Due in 24h"],
  receive: ["待交付接手", "Awaiting delivery"],
  opinion: ["需你会签", "Review terms"],
  release: ["待核签发", "Review for issue"],
  approve: ["新人待复核", "Coach review"],
  rewrite: ["需补充依据", "Revise practice"],
  revisit: ["回访到期", "Follow-up due"],
};
const targets = {
  bidroom: ["投标核对", "Bid review"],
  dealroom: ["客户推进", "Deal plan"],
  work: ["查看跟进", "Overview"],
  terms: ["会签与履约", "Terms"],
  fulfilment: ["验收与服务", "Service"],
  practice: ["岗位带教", "Coaching"],
};
const metrics = {
  review: ["待我复核", "To review"],
  approved: ["我的已通过", "Reviewed"],
  corrected: ["修订后通过", "After changes"],
  checked: ["完成回访", "Followed up"],
  changed: ["记录有变化", "Status changed"],
};
type Count = keyof typeof metrics;
type Row = {
  id: string;
  rank: number;
  flags: (keyof typeof flags)[];
  tool: keyof typeof targets;
  focus: "pin" | "later" | "resume";
  can_delay: boolean;
  revision: number;
  basis: string;
  deadline: string | null;
  until: string | null;
  owner: boolean;
  counts: Record<Count, number>;
};
type Page = { rows: Row[]; server_time: string };
const filters = [
  ["全部", "All"],
  ["紧急", "Urgent"],
  ["我负责", "Owned by me"],
  ["带教待办", "Coaching tasks"],
  ["稍后", "Later"],
];
const matchesFilter: ((row: Row) => boolean)[] = [
  () => true,
  (r) => r.rank === 0,
  (r) => r.owner,
  (r) =>
    r.counts.review > 0 ||
    r.flags.some((f) => f === "rewrite" || f === "revisit"),
  (r) => r.focus === "later",
];

// Arrow shortcuts work only on the list's own buttons. Native Tab remains available.
function moveInList(event: KeyboardEvent<HTMLUListElement>) {
  if (
    !(event.target instanceof HTMLButtonElement) ||
    event.nativeEvent.isComposing ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey
  )
    return;
  const row = event.target.closest("li");
  if (!row) return;
  const target =
    event.key === "ArrowUp"
      ? row.previousElementSibling
      : event.key === "ArrowDown"
        ? row.nextElementSibling
        : event.key === "Home"
          ? event.currentTarget.firstElementChild
          : event.key === "End"
            ? event.currentTarget.lastElementChild
            : null;
  if (!target) return;
  event.preventDefault();
  target.querySelector<HTMLButtonElement>("[data-primary]")?.focus();
}

export function DailyQueue(p: Props) {
  const { lang, token, space, projects, open, zone } = p,
    i = lang === "en" ? 1 : 0;
  const t = (cn: string, en: string) => (i ? en : cn);
  const [index, jump] = useReturnState("r22-page", 0),
    [selected, filter] = useReturnState("r22-filter", 0);
  const page = Math.min(
    index,
    Math.max(0, Math.ceil(projects.length / 12) - 1),
  );
  const current = projects.slice(page * 12, (page + 1) * 12);
  const ids = current.map((x) => x.id).join(",");
  const [result, set] = useState<Page & { key: string }>();
  const { run, busy, error } = useTask(p),
    key = useIdempotency();
  const url =
    "/api/commercial/spaces/" +
    encodeURIComponent(space.space_id) +
    "/priorities";
  const stamp = JSON.stringify([url, p.userId, ids]);
  const filtersId = useId();
  const reasonFilter = useRef<HTMLSelectElement>(null);
  // Keep only the reason code when navigating back. The available reasons come from this authorised page.
  const [reason, setReason] = useReturnState("r22-reason", "");
  const filterBar = useRef<HTMLDivElement>(null);
  const saving = useRef(false);
  const [cycle, refresh] = useState(0);
  const read = () => refresh((n) => n + 1);
  useEffect(() => {
    let live = true,
      serial = 0;
    async function request() {
      if (!live || !ids || document.hidden || saving.current) return;
      const n = ++serial;
      const data = await run(() =>
        commercialRequest<Page>(
          url,
          token,
          sendJSON({ projects: ids.split(",") }),
        ),
      );
      if (live && n === serial && !document.hidden)
        set(data ? { ...data, key: stamp } : undefined);
    }
    function show() {
      if (document.hidden) {
        serial++;
        set(undefined);
      } else void request();
    }
    void Promise.resolve().then(request);
    const timer = window.setInterval(request, 60000);
    document.addEventListener("visibilitychange", show);
    return () => {
      live = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", show);
    };
  }, [ids, url, token, run, stamp, cycle]);
  const data = result?.key === stamp ? result : undefined;
  const rows =
    data?.rows.filter((r) => current.some((o) => o.id === r.id)) ?? [];
  const fmt = (when: string) =>
    new Intl.DateTimeFormat(i ? "en-GB" : "zh-CN", {
      timeZone: zone,
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(new Date(when));
  async function mark(row: Row, action: string) {
    if (saving.current) return;
    saving.current = true;
    const body = { basis: row.basis, expected_revision: row.revision, action };
    const saved = await run(() =>
      commercialRequest<Row>(
        projectPath(row.id) + "/practice",
        token,
        sendJSON({ ...body, idempotency_key: key({ ...body, id: row.id }) }),
      ),
    );
    saving.current = false;
    if (saved) read();
    else set(undefined);
  }
  const subsets = matchesFilter.map((test) => rows.filter(test));
  const reasons = Array.from(new Set(rows.flatMap((row) => row.flags)));
  const activeReason = reasons.find((code) => code === reason);
  const shown = subsets[selected].filter(
    (row) => !activeReason || row.flags.includes(activeReason),
  );
  const clearReason = () => {
    setReason("");
    reasonFilter.current?.focus();
  };
  const selectFilter = (n: number) => {
    filter(n);
    filterBar.current?.querySelectorAll("button")[n]?.focus();
  };
  return (
    <section
      className={styles.queue}
      aria-busy={busy}
      aria-label={t("本页待办", "Tasks on this page")}
    >
      <div className={styles.controls}>
        <div
          className={styles.filters}
          role="group"
          aria-label={t("筛选本页待办", "Filter this page")}
          ref={filterBar}
        >
          {filters.map((f, n) => (
            <button
              type="button"
              key={f[1]}
              aria-label={f[i]}
              data-short={
                i && n === 2 ? "Owned" : i && n === 3 ? "Coach" : undefined
              }
              aria-pressed={selected === n}
              onClick={() => filter(n)}
              aria-describedby={data ? filtersId + n : undefined}
              onKeyDown={(e) => {
                if (
                  e.altKey ||
                  e.ctrlKey ||
                  e.shiftKey ||
                  e.metaKey ||
                  e.nativeEvent.isComposing
                )
                  return;
                const next =
                  e.key === "ArrowRight"
                    ? (n + 1) % filters.length
                    : e.key === "ArrowLeft"
                      ? (n - 1 + filters.length) % filters.length
                      : e.key === "Home"
                        ? 0
                        : e.key === "End"
                          ? filters.length - 1
                          : null;
                if (next === null) return;
                e.preventDefault();
                selectFilter(next);
              }}
            >
              <span>{f[i]}</span>
              {data && (
                <span
                  className={styles.badge}
                  data-risk={n === 1 && subsets[n].length > 0}
                  id={filtersId + n}
                  aria-hidden="true"
                >
                  {subsets[n].length}
                </span>
              )}
            </button>
          ))}
        </div>
        <button
          type="button"
          className={styles.refresh}
          disabled={busy || !projects.length}
          onClick={read}
        >
          <CommercialIcon name="refresh" size={15} />
          {t("刷新待办", "Refresh tasks")}
        </button>
        <div className={styles.pager}>
          {reasons.length > 0 && (
            <select
              ref={reasonFilter}
              className={styles.reasonFilter}
              aria-label={t("按本页提醒筛选", "Filter by alert on this page")}
              value={activeReason ?? ""}
              onChange={(e) => setReason(e.currentTarget.value)}
            >
              <option value="">{t("全部提醒类型", "All alert types")}</option>
              {reasons.map((code) => (
                <option key={code} value={code}>
                  {flags[code][i]} ·{" "}
                  {rows.filter((row) => row.flags.includes(code)).length}
                </option>
              ))}
            </select>
          )}
          <span role="status">
            {data && (
              <>
                {t("本页显示 ", "Showing ")}
                {shown.length} / {rows.length}
              </>
            )}
            {projects.length > 12 && (
              <>
                {" "}
                ·{t("按页排序", "Ranked per page")} ·{" "}
                {page * 12 + (projects.length ? 1 : 0)}–
                {page * 12 + current.length} / {projects.length}
              </>
            )}
          </span>
          {projects.length > 12 && (
            <>
              <button
                type="button"
                disabled={busy || !page}
                onClick={() => jump(page - 1)}
              >
                {t("上一页", "Previous")}
              </button>
              <button
                type="button"
                disabled={busy || (page + 1) * 12 >= projects.length}
                onClick={() => jump(page + 1)}
              >
                {t("下一页", "Next")}
              </button>
            </>
          )}
        </div>
      </div>
      {error}
      {!data && !error && !!current.length && (
        <p className={styles.empty} role="status">
          {t("正在核对本页待办…", "Checking tasks on this page…")}
        </p>
      )}
      {data && shown.length > 0 && (
        <div className={styles.body}>
          <div className={styles.head} aria-hidden="true">
            <span>{t("项目与下一步", "Project & next step")}</span>
            <span>{t("待处理事项", "Needs attention")}</span>
            <span>{t("截止时间", "Deadline")}</span>
            <span>{t("操作", "Actions")}</span>
          </div>
          <ul
            onKeyDown={moveInList}
            aria-label={t("项目待办", "Project tasks")}
          >
            {shown.map((r) => {
              const o = current.find((x) => x.id === r.id)!;
              const label = filtersId + "-row-" + r.id;
              return (
                <li
                  key={r.id}
                  className={styles.row}
                  data-urgent={r.rank === 0}
                  aria-labelledby={label}
                >
                  <div className={styles.project}>
                    <div className={styles.meta}>
                      <h3 id={label}>{o.title}</h3>
                      <span>{stageName(o.stage, lang)}</span>
                      {r.focus === "pin" && (
                        <span className={styles.pinned}>
                          {t("已置顶", "Pinned")}
                        </span>
                      )}
                    </div>
                    {o.next_action && <p>{o.next_action}</p>}
                  </div>
                  <div className={styles.reasons}>
                    {r.flags.map((f, n) => (
                      <span
                        key={f}
                        data-soon={f === "today" || f === "expires"}
                      >
                        {r.rank === 0 && n === 0 && (
                          <CommercialIcon name="warning" size={16} />
                        )}
                        {flags[f][i]}
                      </span>
                    ))}
                    {r.until && (
                      <span>
                        <CommercialIcon name="clock" size={16} />
                        {t("稍后至", "Later until")} {fmt(r.until)}
                      </span>
                    )}
                    {r.flags.length === 0 && !r.until && (
                      <small>{t("无提醒", "No alerts")}</small>
                    )}
                  </div>
                  <div className={styles.due}>
                    <CommercialIcon name="clock" size={16} />
                    {r.deadline ? (
                      <time dateTime={r.deadline}>{fmt(r.deadline)}</time>
                    ) : (
                      t("未设期限", "No deadline")
                    )}
                  </div>
                  <div
                    className={styles.tools}
                    role="group"
                    aria-labelledby={label}
                  >
                    <button
                      type="button"
                      data-primary=""
                      data-return-focus={"daily-" + r.id}
                      aria-describedby={label}
                      onClick={() => open(r.id, r.tool)}
                    >
                      {targets[r.tool][i]}{" "}
                      <CommercialIcon name="arrow" size={15} />
                    </button>
                    <div>
                      {r.tool !== "practice" && (
                        <button
                          type="button"
                          data-return-focus={"daily-coach-" + r.id}
                          onClick={() => open(r.id, "practice")}
                        >
                          {t("进入带教", "Open coaching")}
                        </button>
                      )}
                      {r.focus !== "resume" ? (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => mark(r, "resume")}
                        >
                          {t("恢复", "Reset")}
                        </button>
                      ) : (
                        <>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => mark(r, "pin")}
                          >
                            {t("置顶", "Pin")}
                          </button>
                          {r.can_delay && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => mark(r, "later")}
                            >
                              {t("稍后 4 小时", "Later 4h")}
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {!error && (data || !current.length) && !shown.length && (
        <div className={styles.empty}>
          <CommercialIcon name="today" size={24} />
          <p role="status">
            {activeReason
              ? t(
                  "此分类下没有匹配该提醒的项目。",
                  "No matching alert in this task category.",
                )
              : t(
                  "当前页没有匹配且有岗位权限的项目。",
                  "No matching projects with an active role on this page.",
                )}
          </p>
          {activeReason && (
            <button type="button" onClick={clearReason}>
              {t("清除提醒筛选", "Clear alert filter")}
            </button>
          )}
          {selected !== 0 && rows.length > 0 && (
            <button
              type="button"
              onClick={() => {
                setReason("");
                selectFilter(0);
              }}
            >
              {t("查看本页全部", "Show all on this page")}
            </button>
          )}
        </div>
      )}
      {data && (
        <section className={styles.progress}>
          <h2>{t("本页带教进度", "Coaching on this page")}</h2>
          <dl className={styles.stats}>
            {(Object.keys(metrics) as Count[]).map((k) => (
              <div key={k}>
                <dt>{metrics[k][i]}</dt>
                <dd>{rows.reduce((n, r) => n + r.counts[k], 0)}</dd>
              </div>
            ))}
          </dl>
          <p className={styles.muted}>
            {fmt(data.server_time)} ·{" "}
            {t(
              "仅汇总本页有权查看的记录，不受分类和提醒筛选影响。状态变化不代表带教收益。",
              "All visible records on this page, regardless of category or alert. A status change does not measure impact.",
            )}
          </p>
        </section>
      )}
    </section>
  );
}
