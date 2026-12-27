"use client";
import {
  type KeyboardEvent,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import { DailySchedule } from "./daily-schedule";
import { CommercialIcon } from "./icons";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { useTask } from "./r21-work";
import { stageName, type TeamPanelProps } from "./r21-shared";
import { useIdempotency } from "./use-commercial-action";
import { useReturnState } from "./workspace-navigation";
import { DailyViews } from "./daily-views-panel";
import { scopeDelta, viewKey, type DailyOrder as Order } from "./daily-views";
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
  alert_tools?: Partial<Record<keyof typeof flags, keyof typeof targets>>;
  focus: "pin" | "later" | "resume";
  can_delay: boolean;
  revision: number;
  basis: string;
  deadline: string | null;
  until: string | null;
  owner: boolean;
  counts: Record<Count, number>;
};
type Checkpoint = { stamp: string; issued_at: string };
type Page = {
  checkpoint?: Checkpoint;
  rows: Row[];
  server_time: string;
  partial?: boolean;
  more?: boolean;
};

const pageSize = 12;
const maxSelection = 768;
const orders: Record<Order, [string, string]> = {
  priority: ["风险优先", "Risk first"],
  due: ["已逾期和 24 小时内到期", "Overdue or due within 24h"],
  mine: ["只看我负责的项目", "Only projects I own"],
  deadline: ["行动期限从早到晚", "Earliest action deadline"],
};

// Only used for unusually large selections. The roster is already authorised
// and loaded by the desk. No browser fan-out to reconstruct a global ranking.
function deadlineOrder(
  a: Props["projects"][number],
  b: Props["projects"][number],
) {
  return (
    Number(a.stage === "lost") - Number(b.stage === "lost") ||
    (a.deadline ? Date.parse(a.deadline) : Infinity) -
      (b.deadline ? Date.parse(b.deadline) : Infinity) ||
    a.id.localeCompare(b.id)
  );
}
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
  const identity = viewKey(p.userId, p.space.space_id, p.space.role);
  return (
    <ScopedDailyQueue
      key={JSON.stringify([identity, p.token])}
      {...p}
      identity={identity}
    />
  );
}
function ScopedDailyQueue(p: Props & { identity: string }) {
  const { lang, token, space, projects, open, zone } = p,
    i = lang === "en" ? 1 : 0;
  const t = (cn: string, en: string) => (i ? en : cn);
  const [order, orderBy] = useReturnState<Order>(
      p.identity + "-r22-order",
      "priority",
    ),
    [history, savePages] = useReturnState<{
      scope: string;
      pages: string[][];
      checkpoints?: (Checkpoint | null)[];
    }>(p.identity + "-r22-seen", { scope: "", pages: [] }),
    [selected, filter] = useReturnState(p.identity + "-r22-filter", 0);
  const ranked = projects.length > pageSize;
  const overflow = projects.length > maxSelection;
  const mode = overflow ? "deadline" : ranked ? order : "priority";
  const scope = useMemo(
    () =>
      JSON.stringify([
        space.space_id,
        p.userId,
        mode,
        projects.map((o) => [o.id, o.revision]),
      ]),
    [space.space_id, p.userId, mode, projects],
  );
  const pages = history.scope === scope ? history.pages : [];
  const page = pages.length;
  const current = useMemo(() => {
    if (!ranked) return projects;
    const seen = new Set(history.scope === scope ? history.pages.flat() : []);
    const remaining = projects.filter((o) => !seen.has(o.id));
    return overflow
      ? remaining.sort(deadlineOrder).slice(0, maxSelection)
      : remaining;
  }, [history, scope, projects, ranked, overflow]);
  const ids = current.map((x) => x.id).join(",");
  const reviewMark = useMemo(() => {
    if (overflow || history.scope !== scope) return;
    const last = history.checkpoints?.at(-1);
    if (last) return { ...last, reviewed: history.pages.flat() };
  }, [overflow, history, scope]);
  const [result, set] = useState<
    (Page & { key: string }) | { key: string; conflict: true }
  >();
  const recovery = useRef<HTMLButtonElement>(null);
  const { run, busy, error } = useTask(p),
    key = useIdempotency();
  const url =
    "/api/commercial/spaces/" +
    encodeURIComponent(space.space_id) +
    "/priorities";
  const stamp = JSON.stringify([scope, ids, reviewMark]);
  const list = useRef<HTMLUListElement>(null);
  const pendingFocus = useRef<{ origin: Element | null; id?: string } | null>(
    null,
  );
  const [feedback, announce] = useState<{ stamp: string; action: string }>();
  const filtersId = useId();
  const reasonFilter = useRef<HTMLSelectElement>(null);
  // Keep only the reason code when navigating back. The available reasons come from this authorised page.
  const [reason, setReason] = useReturnState(p.identity + "-r22-reason", "");
  const filterBar = useRef<HTMLDivElement>(null);
  const saving = useRef(false);
  const [cycle, refresh] = useState(0);
  const read = () => refresh((n) => n + 1);
  useEffect(() => {
    let live = true,
      serial = 0,
      reading = false;
    async function request() {
      if (!live || !ids || document.hidden || saving.current || reading) return;
      reading = true;
      const n = ++serial;
      const data = await run(() =>
        commercialRequest<Page>(
          url,
          token,
          sendJSON(
            ranked
              ? {
                  candidates: ids.split(","),
                  checkpoint: reviewMark,
                  order: mode === "mine" ? "priority" : mode,
                  mine: mode === "mine",
                }
              : { projects: ids.split(",") },
          ),
        ).catch((reason: unknown) => {
          if (
            reason instanceof CommercialApiError &&
            reason.status === 409 &&
            reason.code === "practice_refresh"
          )
            return { conflict: true as const };
          throw reason;
        }),
      );
      reading = false;
      if (live && n === serial && !document.hidden)
        set(data ? { ...data, key: stamp } : undefined);
    }
    function show() {
      if (document.hidden) {
        serial++;
        reading = false;
        pendingFocus.current = null;
        announce(undefined);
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
  }, [ids, url, token, run, stamp, cycle, mode, ranked, reviewMark]);
  const matched = result?.key === stamp ? result : undefined;
  const conflict = !!matched && "conflict" in matched;
  const data = matched && !("conflict" in matched) ? matched : undefined;
  const rows =
    data?.rows
      .filter((r) => current.some((o) => o.id === r.id))
      .slice(0, pageSize) ?? [];
  useEffect(() => {
    const request = pendingFocus.current;
    if (!request || busy) return;
    if (error) pendingFocus.current = null;
    if (!data && !conflict) return;
    pendingFocus.current = null;
    // A slow refresh must not pull focus back from a different control.
    if (
      document.activeElement !== request.origin &&
      document.activeElement !== document.body
    )
      return;
    const actions =
      list.current?.querySelectorAll<HTMLButtonElement>("[data-primary]");
    const saved =
      request.id &&
      Array.from(actions ?? []).find(
        (button) => button.dataset.returnFocus === "daily-" + request.id,
      );
    (
      recovery.current ||
      saved ||
      actions?.[0] ||
      filterBar.current?.querySelector<HTMLButtonElement>(
        '[aria-pressed="true"]',
      )
    )?.focus();
  }, [busy, data, error, conflict]);

  function changePage(next: string[][]) {
    pendingFocus.current = { origin: document.activeElement };
    announce(undefined);
    setReason("");
    filter(0);
    const prior = history.scope === scope ? (history.checkpoints ?? []) : [];
    savePages({
      scope,
      pages: next,
      checkpoints:
        next.length > pages.length
          ? [...prior, data?.checkpoint ?? null]
          : prior.slice(0, next.length),
    });
    if (!page && !next.length) read();
  }
  function changeOrder(next: Order) {
    pendingFocus.current = null;
    announce(undefined);
    setReason("");
    filter(0);
    orderBy(next);
    savePages({ scope: "", pages: [] });
  }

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
    const origin = document.activeElement;
    saving.current = true;
    announce(undefined);
    const body = { basis: row.basis, expected_revision: row.revision, action };
    const saved = await run(() =>
      commercialRequest<Row>(
        projectPath(row.id) + "/practice",
        token,
        sendJSON({ ...body, idempotency_key: key({ ...body, id: row.id }) }),
      ),
    );
    saving.current = false;
    set(undefined);
    if (saved) {
      pendingFocus.current = { origin, id: row.id };
      announce({ stamp, action });
      read();
    }
  }
  const subsets = matchesFilter.map((test) => rows.filter(test));
  const reasons = Array.from(new Set(rows.flatMap((row) => row.flags)));
  const activeReason = Object.hasOwn(flags, reason)
    ? (reason as keyof typeof flags)
    : undefined;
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
      {ranked && (
        <div className={styles.scope}>
          {overflow ? (
            <p role="status">
              {t(
                "超过 768 个项目，按已加载的行动期限分批核对。缩小筛选范围后可跨页比较风险。",
                "Over 768 projects. Batches use the loaded deadlines. Narrow the project list to compare risks across pages.",
              )}
            </p>
          ) : (
            <>
              <label htmlFor={filtersId + "-order"}>
                {t("跨页核对", "Across matching projects")}
              </label>
              <select
                id={filtersId + "-order"}
                value={mode}
                onChange={(event) =>
                  changeOrder(event.currentTarget.value as Order)
                }
              >
                {Object.entries(orders).map(([code, label]) => (
                  <option key={code} value={code}>
                    {label[i]}
                  </option>
                ))}
              </select>
              <span>
                {t(
                  "下方分类和提醒只筛选本页",
                  "Categories and alerts below filter this page only",
                )}
              </span>
            </>
          )}
        </div>
      )}
      {data?.partial && (
        <p className={styles.incomplete} role="status">
          {t(
            "部分项目尚未核实。当前仅展示已核实的待办，请缩小项目范围或继续翻页。",
            "Some projects remain unchecked. Only verified tasks are shown. Narrow the project list or continue to the next page.",
          )}
        </p>
      )}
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
          {(reasons.length > 0 || activeReason) && (
            <select
              ref={reasonFilter}
              className={styles.reasonFilter}
              aria-label={t("按本页提醒筛选", "Filter by alert on this page")}
              value={activeReason ?? ""}
              onChange={(e) => setReason(e.currentTarget.value)}
            >
              <option value="">{t("全部提醒类型", "All alert types")}</option>
              {activeReason && !reasons.includes(activeReason) && (
                <option value={activeReason}>
                  {flags[activeReason][i]} · 0
                </option>
              )}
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
            {ranked && data && (
              <> · {i ? "Page " + (page + 1) : "第 " + (page + 1) + " 页"}</>
            )}
          </span>
          {ranked && (
            <>
              {page > 1 && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => changePage([])}
                >
                  {t("回到首页", "First page")}
                </button>
              )}
              <button
                type="button"
                disabled={busy || !page}
                onClick={() => changePage(pages.slice(0, -1))}
              >
                {t("上一页", "Previous")}
              </button>
              <button
                type="button"
                disabled={busy || !data?.more || !rows.length}
                onClick={() => changePage([...pages, rows.map((r) => r.id)])}
              >
                {t("下一页", "Next")}
              </button>
            </>
          )}
        </div>
      </div>
      {data && !error && p.userId && space.space_id && (
        <DailyViews
          lang={i ? "en" : "zh"}
          storageKey={p.identity}
          basis={JSON.stringify([
            stamp,
            mode,
            selected,
            activeReason,
            data.server_time,
          ])}
          preview={(v, signal) => {
            const compare = (candidate: Row[], partial?: boolean) => {
              const visible = candidate.filter(
                (row) =>
                  matchesFilter[v.category](row) &&
                  (!v.alert || row.flags.some((code) => code === v.alert)),
              );
              return scopeDelta(
                shown.map((row) => row.id),
                visible.map((row) => row.id),
                Boolean(data.partial || partial),
              );
            };
            if (v.order === mode) return compare(rows);
            if (!ranked || overflow) throw Error("unsupported range");
            const candidates = projects.map((project) => project.id);
            return commercialRequest<Page>(url, token, {
              ...sendJSON({
                candidates,
                order: v.order === "mine" ? "priority" : v.order,
                mine: v.order === "mine",
              }),
              signal,
            })
              .then((response) => {
                const authorized = response.rows
                  .filter((row) => candidates.includes(row.id))
                  .slice(0, pageSize);
                return compare(authorized, response.partial);
              })
              .catch((e: unknown) => {
                if (signal.aborted) throw e;
                if (
                  e instanceof CommercialApiError &&
                  [401, 403, 404].includes(e.status)
                ) {
                  set(undefined);
                  if (e.status === 401) p.onExpired();
                  else if (e.status === 403) p.onForbidden();
                }
                throw e;
              });
          }}
          current={{
            order: mode,
            category: selected,
            alert: activeReason ?? "",
          }}
          busy={busy}
          adjustable={ranked && !overflow}
          alerts={Object.keys(flags)}
          describe={(v) =>
            [
              ...(ranked ? [orders[v.order][i]] : []),
              filters[v.category][i],
              ...(v.alert ? [flags[v.alert as keyof typeof flags][i]] : []),
            ].join(" · ")
          }
          apply={(v) => {
            if (v.order !== mode) changeOrder(v.order);
            filter(v.category);
            setReason(v.alert);
          }}
        />
      )}
      {data && !!shown.length && !error && (
        <DailySchedule
          key={stamp}
          lang={i ? "en" : "zh"}
          zone={zone}
          now={data.server_time}
          projects={shown.map((r) => ({
            id: r.id,
            title: current.find((o) => o.id === r.id)!.title,
            deadline: r.deadline,
          }))}
          open={(id) => {
            const row = shown.find((r) => r.id === id);
            if (row && !busy)
              open(
                id,
                (activeReason && row.alert_tools?.[activeReason]) || row.tool,
              );
          }}
        />
      )}
      {error}
      {conflict && (
        <div className={styles.empty} role="alert">
          <p>
            {t(
              "项目顺序或权限可能已变化，或本次浏览已超时。重新核对后再继续，筛选范围会保留。",
              "The project order or access may have changed, or this review timed out. Recheck from the start with the same project filters.",
            )}
          </p>
          <button
            ref={recovery}
            disabled={busy}
            type="button"
            onClick={() => changePage([])}
          >
            {t("重新核对首页", "Recheck from start")}
          </button>
        </div>
      )}
      {feedback?.stamp === stamp && data && (
        <span className={styles.muted} role="status">
          {feedback.action === "pin"
            ? t("已为你置顶，其他成员的顺序不变。", "Pinned for you only.")
            : feedback.action === "later"
              ? t(
                  "已为你稍后提醒。紧急事项会提前恢复。",
                  "Snoozed for you. Urgent tasks return sooner.",
                )
              : t("已恢复默认顺序。", "Personal priority reset.")}
        </span>
      )}
      {!conflict && !data && !error && !!current.length && (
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
            ref={list}
            onKeyDown={moveInList}
            aria-label={t("项目待办", "Project tasks")}
          >
            {shown.map((r) => {
              const o = current.find((x) => x.id === r.id)!;
              const label = filtersId + "-row-" + r.id;
              const tool = activeReason
                ? (r.alert_tools?.[activeReason] ?? r.tool)
                : r.tool;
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
                        data-selected={f === activeReason}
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
                      onClick={() => open(r.id, tool)}
                    >
                      {targets[tool][i]}{" "}
                      <CommercialIcon name="arrow" size={15} />
                    </button>
                    <div>
                      {tool !== "practice" && (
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
