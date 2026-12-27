"use client";
import { Fragment, useEffect, useId, useMemo, useRef, useState } from "react";
import type {
  Assignee,
  Opportunity,
  TodayWork,
} from "@/lib/api/commercial-business";
import {
  defaultQueueFilters,
  loadQueueFilters,
  saveQueueFilters,
  type QueueFilters,
} from "./queue-preferences";
import type { AuthBoundary } from "./use-commercial-action";
import { useReturnState, useWorkspaceNavigation } from "./workspace-navigation";
import { UndoFilter, useFilterUndo } from "./filter-undo";
import styles from "./queue-feedback.module.css";
import { FollowupReasons } from "./followup-priority";
import { stageLabels } from "./business-shared";
import { isWorkQueueEmpty, WorkQueueEmpty } from "./work-queue-empty";
import "./compact-work.css";
import { CommercialIcon } from "./icons";
import { workbenchMatch } from "./r20-launcher";
import "./r20-queue.css";

// Display names may end with a role (e.g. “陈晗 · 售前”).
// The avatar must identify the person, not the last letter of their role.
export function queueInitial(name: string | undefined, mine: boolean) {
  const person = name?.split("·", 1)[0].trim();
  return person
    ? Array.from(person)[0].toLocaleUpperCase()
    : mine
      ? "我"
      : "员";
}

type Group = QueueFilters["view"];
const pageSize = 25;
const groupLabels: Record<Group, string> = {
  all: "全部在办",
  actionable: "可行动",
  evidence_needed: "待补证",
  closed: "已结束或停止推进",
};
const dateOptions = {
  all: "全部日期",
  today: "今天",
  week: "未来七日（含今天）",
  past: "已过跟进日",
  unknown: "日期待核",
};
type DateScope = keyof typeof dateOptions;
const bjDay = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});
const bjClock = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

function knownDay(value?: string | null) {
  if (!value) return "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const parsed = new Date(value + "T00:00:00Z");
    return Number.isFinite(parsed.valueOf()) &&
      parsed.toISOString().startsWith(value)
      ? value
      : "";
  }
  if (!/(?:[+-]\d{2}:?\d{2}|Z)$/i.test(value)) return "";
  const time = new Date(value);
  return Number.isNaN(time.valueOf()) ? "" : bjDay.format(time);
}
export function businessTime(value: string | null | undefined) {
  if (!value) return "日期待核";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return knownDay(value) || "日期待核";
  return knownDay(value)
    ? bjClock.format(new Date(value))
    : value + "（时区待核）";
}
function compareDue(a: Opportunity, b: Opportunity) {
  const dayA = knownDay(a.deadline),
    dayB = knownDay(b.deadline);
  return (
    Number(!dayA) - Number(!dayB) ||
    dayA.localeCompare(dayB) ||
    (dayA && dayB
      ? Number(a.deadline!.length === 10) - Number(b.deadline!.length === 10)
      : 0) ||
    (dayA && dayB && a.deadline!.length > 10 && b.deadline!.length > 10
      ? Date.parse(a.deadline!) - Date.parse(b.deadline!)
      : 0) ||
    a.id.localeCompare(b.id)
  );
}
// A recovery must reveal matches. Keep the owner if possible, then the
// date range. Neither the search, group nor sort may change.
function suggestRecovery(
  filters: QueueFilters,
  ownerCount: number,
  dateCount: number,
  total: number,
): { label: string; count: number; next: QueueFilters } {
  if (ownerCount) {
    return {
      label: "不限跟进日期",
      count: ownerCount,
      next: { ...filters, due: "all" },
    };
  }
  if (dateCount) {
    return {
      label: "不限主责",
      count: dateCount,
      next: { ...filters, owner: "all" },
    };
  }
  return {
    label: "不限日期与主责",
    count: total,
    next: { ...filters, owner: "all", due: "all" },
  };
}

type Props = AuthBoundary & {
  today: TodayWork | null;
  members: Assignee[];
  token: string;
  spaceId: string;
  userId?: string;
  onOpen: (id: string, assignmentId?: string) => void;
  onNavigate?: (target: "intelligence" | "drafts") => void;
  canReview: boolean;
  refresh: () => Promise<void>;
  busy: boolean;
  error: string;
};
export function CompactWorkQueue(props: Props) {
  const { today, members, busy, error, refresh, onOpen, onNavigate, userId } =
    props;
  const { canLeave } = useWorkspaceNavigation();
  const [filters, setFilters] = useReturnState("work-queue-filters", () =>
    loadQueueFilters(props.spaceId, userId),
  );
  const [page, setPage] = useReturnState("work-queue-page", 1);
  const [search, setSearch] = useReturnState("queue-phrase", "");
  const [compact, setCompact] = useReturnState("queue-density", false);
  const searchId = useId();
  const ledgerId = useId();
  const searchBox = useRef<HTMLInputElement>(null);
  const table = useRef<HTMLTableElement>(null);
  const refreshTrigger = useRef<HTMLButtonElement>(null);
  const refreshingNow = useRef(false);
  const [manualRefresh, setManualRefresh] = useState<
    "pending" | "done" | "failed"
  >();
  useEffect(() => {
    // Only a successful confirmation is transient. Dismissing an error on a
    // timer would return an empty queue to a permanently loading skeleton.
    if (manualRefresh !== "done") return;
    const timer = window.setTimeout(() => setManualRefresh(undefined), 3500);
    return () => window.clearTimeout(timer);
  }, [manualRefresh]);
  const refreshing = busy || manualRefresh === "pending";
  const failed = !!error || manualRefresh === "failed";
  const refreshed = !!today && manualRefresh === "done" && !failed && !busy;
  async function refreshQueue(fromRecovery = false) {
    if (refreshingNow.current || refreshing || !canLeave()) return;
    refreshingNow.current = true;
    // The inline retry goes away on refresh. Keep the next keyboard action
    // anchored to the stable trigger; never steal focus on completion.
    if (fromRecovery) refreshTrigger.current?.focus();
    setManualRefresh("pending");
    try {
      await refresh();
      setManualRefresh("done");
    } catch {
      setManualRefresh("failed");
    } finally {
      refreshingNow.current = false;
    }
  }
  function find(value: string, clear = false) {
    if (!canLeave()) return;
    if (clear && search) {
      undo.remember("搜索", signature("", filters, 1), {
        search,
        filters,
        page: currentPage,
      });
      searchBox.current?.focus();
    }
    setSearch(value);
    setPage(1);
    setOpened("");
  }
  function turnPage(target: number) {
    if (!canLeave()) return;
    setOpened("");
    setPage(target);
    requestAnimationFrame(() =>
      table.current
        ?.querySelector<HTMLButtonElement>("tbody th button")
        ?.focus(),
    );
  }
  const [opened, setOpened] = useReturnState("work-queue-explain", "");
  const ownerNames = useMemo(
    () => new Map(members.map((m) => [m.user_id, m.name])),
    [members],
  );
  const { view: group, due, sort } = filters;
  const owner =
    filters.owner === "mine"
      ? (userId ?? "")
      : ownerNames.has(filters.owner)
        ? filters.owner
        : "";
  function updateFilters(changes: Partial<QueueFilters>) {
    if (!canLeave()) return;
    const next = {
      ...filters,
      owner: owner === userId && owner ? "mine" : owner || "all",
      ...changes,
    };
    setFilters(next);
    saveQueueFilters(props.spaceId, userId, next);
    setPage(1);
    setOpened("");
  }
  const ongoing = useMemo(
    () => (today ? [...today.actionable, ...today.evidence_needed] : []),
    [today],
  );
  const waiting = useMemo(
    () => new Set(today?.evidence_needed.map((item) => item.id)),
    [today],
  );
  const [openedAt] = useState(() => Date.now());
  const stamp = today?.as_of ? Date.parse(today.as_of) : openedAt;
  const asOf = Number.isFinite(stamp) ? stamp : openedAt;
  const todayKey = bjDay.format(asOf),
    lastDay = bjDay.format(asOf + 6 * 86400000);
  const source = useMemo(
    () => (group === "all" ? ongoing : (today?.[group] ?? [])),
    [group, ongoing, today],
  );
  const [expanded, setExpanded] = useReturnState("queue-more-filters", false);
  const showLots = source.some((item) => item.queue_context?.package_number);
  const matching = useMemo(
    () =>
      source.filter(
        (item) =>
          !search.trim() ||
          workbenchMatch(
            [
              item.title,
              item.queue_context?.account_name,
              item.queue_context?.package_number,
              item.next_action,
              ownerNames.get(item.owner_id),
              stageLabels[item.stage],
              item.followup_priority?.qualification_gap,
            ].join(" "),
            search,
          ),
      ),
    [search, source, ownerNames],
  );
  const ownerRows = owner
    ? matching.filter((i) => i.owner_id === owner)
    : matching;
  const dateRows = useMemo(() => {
    return matching.filter((item) => {
      if (due === "all") return true;
      const day = knownDay(item.deadline);
      if (due === "unknown") return !day;
      if (due === "today") return day === todayKey;
      return Boolean(
        day &&
        (due === "past" ? day < todayKey : day >= todayKey && day <= lastDay),
      );
    });
  }, [matching, due, todayKey, lastDay]);
  const rows = useMemo(() => {
    const matches = dateRows.filter(
      (item) => !owner || item.owner_id === owner,
    );
    // The API already orders each priority band. Date order spans both bands.
    return sort === "due" ? matches.sort(compareDue) : matches;
  }, [dateRows, owner, sort]);
  const recovery =
    !rows.length && matching.length
      ? suggestRecovery(
          filters,
          ownerRows.length,
          dateRows.length,
          matching.length,
        )
      : null;
  const pages = Math.max(1, Math.ceil(rows.length / pageSize));
  const currentPage = Math.min(page, pages);
  const first = (currentPage - 1) * pageSize;
  const visibleRows = rows.slice(first, first + pageSize);
  const tasks = (today?.assignments ?? []).filter(
    (t) => t.owner_id === userId && t.status === "open",
  );
  const filtered = Boolean(
    search.trim() || owner || due !== "all" || sort !== "due",
  );
  const showEmptyQueue =
    !failed && !filtered && group === "all" && isWorkQueueEmpty(today);
  const signature = (q: string, f: QueueFilters, p: number) =>
    JSON.stringify([q, f.view, f.due, f.sort, f.owner, p]);
  const undo = useFilterUndo<{
    search: string;
    filters: QueueFilters;
    page: number;
  }>(
    JSON.stringify([
      props.spaceId,
      userId,
      props.canReview,
      !!error,
      members.map((m) => m.user_id),
    ]),
    signature(search, filters, currentPage),
  );
  function applyCriteria(q: string, next: QueueFilters, p: number) {
    setSearch(q);
    if (next !== filters) {
      setFilters(next);
      saveQueueFilters(props.spaceId, userId, next);
    }
    setPage(p);
    // Restoring a view never reopens a dismissed editor or submits its data.
    setOpened("");
    searchBox.current?.focus();
  }
  function reset() {
    clearCriteria("", { ...defaultQueueFilters, view: group });
  }
  function clearCriteria(query: string, cleared: QueueFilters) {
    if (!canLeave()) return;
    undo.remember("筛选", signature(query, cleared, 1), {
      search,
      filters,
      page: currentPage,
    });
    applyCriteria(query, cleared, 1);
  }
  function restore() {
    if (!undo.step || !canLeave()) return;
    const previous = undo.step.previous;
    undo.discard();
    applyCriteria(previous.search, previous.filters, previous.page);
  }
  return (
    <section
      className="cu-desk"
      aria-label="今日行动队列"
      data-density={compact ? "compact" : "standard"}
    >
      <nav className="cu-desk-views cu-list-tabs" aria-label="选择工作队列">
        {(Object.keys(groupLabels) as Group[]).map((k) => (
          <button
            key={k}
            aria-pressed={k === group}
            onClick={() => {
              updateFilters({ view: k });
            }}
          >
            {k === "closed" ? (
              <>
                <span className="af-wide-label">{groupLabels[k]}</span>
                <span className="af-short-label">已结束</span>
              </>
            ) : (
              groupLabels[k]
            )}
            {today && (
              <span>{k === "all" ? ongoing.length : today[k].length}</span>
            )}
          </button>
        ))}
      </nav>
      <div className="af-queue-strip">
        <div className="af-queue-search">
          <label htmlFor={searchId} className="af-search-target">
            <CommercialIcon name="search" size={19} />
            <input
              type="search"
              ref={searchBox}
              id={searchId}
              aria-label="搜索队列"
              placeholder="搜客户、商机或事项"
              autoComplete="off"
              value={search}
              onChange={(e) => find(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.nativeEvent.isComposing ||
                  e.altKey ||
                  e.metaKey ||
                  e.ctrlKey ||
                  e.shiftKey
                )
                  return;
                if (e.key === "ArrowDown" && visibleRows.length) {
                  e.preventDefault();
                  table.current
                    ?.querySelector<HTMLButtonElement>(".cu-record-link")
                    ?.focus();
                }
                if (e.key === "Escape" && search) {
                  e.preventDefault();
                  e.stopPropagation();
                  find("", true);
                }
                if (e.key === "Enter" && rows.length === 1) {
                  e.preventDefault();
                  table.current?.querySelector<HTMLButtonElement>(".cu-record-link")
                    ?.focus({ preventScroll: true });
                  onOpen(rows[0].id);
                }
              }}
            />
          </label>
          {search && (
            <button
              type="button"
              aria-label="清空搜索"
              onClick={() => find("", true)}
            >
              <CommercialIcon name="close" size={16} />
            </button>
          )}
        </div>
        <div className="af-shortcuts" role="group" aria-label="常用筛选">
          {userId && (
            <button
              aria-pressed={owner === userId}
              onClick={() =>
                updateFilters({ owner: owner === userId ? "all" : "mine" })
              }
            >
              <CommercialIcon name="people" size={16} />
              我负责
              {today && <span>
                {matching.filter((i) => i.owner_id === userId).length}
              </span>}
            </button>
          )}
          {group !== "closed" && (
            <>
              <button
                aria-pressed={due === "today"}
                onClick={() =>
                  updateFilters({ due: due === "today" ? "all" : "today" })
                }
              >
                <CommercialIcon name="calendar" size={16} />
                今天跟进
                {today && <span>
                  {
                    ownerRows.filter((i) => knownDay(i.deadline) === todayKey)
                      .length
                  }
                </span>}
              </button>
              <button
                aria-pressed={due === "past"}
                onClick={() =>
                  updateFilters({ due: due === "past" ? "all" : "past" })
                }
              >
                <CommercialIcon name="clock" size={16} />
                已过期
                {today && <span>
                  {
                    ownerRows.filter((i) => {
                      const d = knownDay(i.deadline);
                      return d && d < todayKey;
                    }).length
                  }
                </span>}
              </button>
            </>
          )}
        </div>
        <button
          className="af-filter"
          aria-controls="queue-controls"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          <CommercialIcon name="filter" size={19} />
          筛选
          {owner || due !== "all" || sort !== "due"
            ? " · " +
              [!!owner, due !== "all", sort !== "due"].filter(Boolean).length
            : ""}
        </button>
        <button
          type="button"
          className="af-density"
          aria-label="紧凑行"
          aria-pressed={compact}
          aria-controls={rows.length ? ledgerId : undefined}
          title={compact ? "恢复标准行距" : "缩小行距，保留所有字段"}
          onClick={() => setCompact((v) => !v)}
        >
          <CommercialIcon name={compact ? "rows" : "density"} size={17} />
          <span>紧凑</span>
        </button>
        <button
          className={"af-update " + styles.refresh}
          aria-label="刷新今日工作"
          title={failed ? "重试刷新今日工作" : "刷新今日工作"}
          aria-disabled={refreshing}
          aria-busy={refreshing}
          data-success={refreshed || undefined}
          ref={refreshTrigger}
          onClick={() => void refreshQueue()}
        >
          <CommercialIcon name={refreshed ? "check" : "refresh"} size={18} />
          <span>
            {refreshing
              ? "刷新中"
              : failed
                ? "重试"
                : refreshed
                  ? "已刷新"
                  : "刷新"}
          </span>
        </button>
      </div>
      <div
        id="queue-controls"
        className="cu-desk-controls"
        data-expanded={expanded}
      >
        <label>
          商机主责
          <select
            value={owner}
            onChange={(e) =>
              updateFilters({
                owner:
                  e.target.value === userId ? "mine" : e.target.value || "all",
              })
            }
          >
            <option value="">全部</option>
            {userId && <option value={userId}>本人</option>}
            {members
              .filter((m) => m.user_id !== userId)
              .map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.name}
                </option>
              ))}
          </select>
        </label>
        <label>
          跟进日期
          <select
            value={due}
            onChange={(e) =>
              updateFilters({ due: e.target.value as DateScope })
            }
          >
            {Object.entries(dateOptions).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          排序
          <select
            value={sort}
            onChange={(e) =>
              updateFilters({ sort: e.target.value as QueueFilters["sort"] })
            }
          >
            <option value="due">跟进日期</option>
            <option value="priority">团队优先级</option>
          </select>
        </label>
        {filtered && (
          <button className="cu-text-action" onClick={reset}>
            清除筛选
          </button>
        )}
        <small aria-live="polite">
          {search.trim() && rows.length === 1 ? "回车打开 · " : ""}
          {today ? rows.length + " 项 · " : ""}北京时间
        </small>
      </div>
      {filtered && !expanded && (
        <div className="r24-current-filters">
          <span>
            {[
              owner === userId && owner ? "我负责" : ownerNames.get(owner),
              due !== "all" && dateOptions[due],
              sort === "priority" && "团队优先级",
              today ? rows.length + " 项" : (failed ? "数量待确认" : "正在读取"),
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
          <button type="button" onClick={reset}>
            重置条件
          </button>
        </div>
      )}
      {undo.step && (
        <div className={styles.restore}>
          <span>已清除{undo.step.label}</span>
          <UndoFilter label={undo.step.label} restore={restore} />
        </div>
      )}
      <span aria-live="polite" aria-atomic="true" className="sr-only">
        {refreshing && today
          ? "正在刷新工作队列"
          : refreshed
            ? "工作队列已刷新"
            : undo.step
              ? "已清除" + undo.step.label + "，可撤销。"
              : ""}
      </span>
      {failed && (
        <div className={styles.feedback} data-tone="error">
          <CommercialIcon name="warning" size={18} />
          <div role="alert">
            <strong>{error || "刷新失败，请重试。"}</strong>
            <p>
              {today
                ? "下方仍是上次读取的记录，请刷新后再核对。"
                : "队列尚未载入，无需重新设置筛选条件。"}
            </p>
          </div>
          <button
            type="button"
            aria-disabled={refreshing}
            onClick={() => void refreshQueue(true)}
          >
            <CommercialIcon name="refresh" size={16} />
            重新读取队列
          </button>
        </div>
      )}
      {!today && !failed && (
        <div className={styles.loading} role="status">
          正在读取当前空间的商机…
          <div aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
        </div>
      )}
      {showEmptyQueue && (
        <WorkQueueEmpty
          onOpenRadar={onNavigate && (() => onNavigate("intelligence"))}
        />
      )}
      {today && !failed && !showEmptyQueue && !rows.length && (
        <div className={styles.feedback}>
          <CommercialIcon
            name={search.trim() ? "search" : "filter"}
            size={18}
          />
          <div role="status">
            <strong>
              {filtered ? "当前筛选没有匹配的商机。" : "当前视图没有可见商机。"}
            </strong>
            {!!source.length && (
              <p>
                {search.trim() && !matching.length
                  ? "试试更短的客户名或事项关键词。"
                  : recovery &&
                    `${recovery.label}可查看 ${recovery.count} 条商机。`}
              </p>
            )}
          </div>
          <div className={styles.recovery}>
            {search.trim() && !!source.length && !matching.length && (
              <button type="button" onClick={() => find("", true)}>
                只清除关键词
              </button>
            )}
            {recovery && (
              <button
                type="button"
                onClick={() => clearCriteria(search, recovery.next)}
              >
                {recovery.label}
              </button>
            )}
            {!source.length && group !== "all" && !!ongoing.length ? (
              <button
                type="button"
                onClick={() => {
                  if (!canLeave()) return;
                  applyCriteria(search, { ...filters, view: "all" }, 1);
                }}
              >
                查看全部在办
              </button>
            ) : (
              onNavigate &&
              !filtered && (
                <button
                  type="button"
                  onClick={() => onNavigate("intelligence")}
                >
                  查看情报雷达
                </button>
              )
            )}
          </div>
        </div>
      )}
      {rows.length > 0 && (
        <table
          ref={table}
          id={ledgerId}
          className="cu-ledger"
          aria-busy={refreshing}
          aria-label="商机工作队列"
          onKeyDown={(e) => {
            if (
              e.altKey ||
              e.metaKey ||
              e.ctrlKey ||
              e.shiftKey ||
              e.nativeEvent.isComposing
            )
              return;
            const target = e.target;
            if (
              !(target instanceof HTMLButtonElement) ||
              !target.matches(".cu-record-link")
            )
              return;
            const reason = target
              .closest("tr")
              ?.querySelector<HTMLButtonElement>("button[data-reason]");
            // Inspect a reason in place. Never dispatch a navigation or submit
            // an editor from a keyboard shortcut.
            const isOpen = reason?.getAttribute("aria-expanded") === "true";
            if (
              reason &&
              (e.key === "ArrowRight" ||
                e.key === "ArrowLeft" ||
                (e.key === "Escape" && isOpen))
            ) {
              e.preventDefault();
              e.stopPropagation();
              if ((e.key === "ArrowRight") !== isOpen) reason.click();
              return;
            }
            if (e.key === "Escape") {
              e.preventDefault();
              e.stopPropagation();
              searchBox.current?.focus();
              return;
            }
            if (e.key === "PageDown" || e.key === "PageUp") {
              const pageTarget = currentPage + (e.key === "PageDown" ? 1 : -1);
              if (pageTarget >= 1 && pageTarget <= pages) {
                e.preventDefault();
                turnPage(pageTarget);
              }
              return;
            }
            const links = [
              ...e.currentTarget.querySelectorAll<HTMLButtonElement>(
                ".cu-record-link",
              ),
            ];
            const current = links.indexOf(target);
            const dest = (
              {
                ArrowUp: current - 1,
                ArrowDown: current + 1,
                Home: 0,
                End: links.length - 1,
              } as Record<string, number>
            )[e.key];
            if (typeof dest !== "number") return;
            e.preventDefault();
            if (dest < 0) searchBox.current?.focus();
            else links[dest]?.focus();
          }}
        >
          <thead>
            <tr>
              <th scope="col">商机与客户</th>
              <th scope="col">{showLots ? "来源包号" : "阶段"}</th>
              <th scope="col">跟进事项</th>
              <th scope="col">商机主责</th>
              <th scope="col">跟进日期</th>
              <th scope="col">办理</th>
            </tr>
          </thead>
          <tbody>
            {visibleRows.map((item) => (
              <Fragment key={item.id}>
                <tr data-selected={opened === item.id || undefined}>
                  <th scope="row">
                    <button
                      className="cu-record-link"
                      aria-label={item.title}
                      aria-describedby={ledgerId + "-client-" + item.id}
                      aria-keyshortcuts={[
                        "ArrowUp ArrowDown Home End",
                        item.followup_priority && "ArrowRight ArrowLeft",
                        pages > 1 && "PageDown PageUp",
                      ]
                        .filter(Boolean)
                        .join(" ")}
                      data-return-focus={"open-" + item.id}
                      onClick={(e) => {
                        // WebKit does not always focus a clicked button before navigation.
                        e.currentTarget.focus({ preventScroll: true });
                        onOpen(item.id);
                      }}
                    >
                      {item.title}
                      <small id={ledgerId + "-client-" + item.id}>
                        {item.queue_context?.account_name || "客户主体待核"}
                      </small>
                    </button>
                  </th>
                  <td
                    className="af-stage-cell"
                    data-label={showLots ? "来源包号" : "阶段"}
                  >
                    {showLots ? (
                      item.queue_context?.package_number || "范围待核"
                    ) : (
                      <span className="af-stage" data-stage={item.stage}>
                        {stageLabels[item.stage]}
                      </span>
                    )}
                  </td>
                  <td
                    className="cu-queue-action"
                    data-label="跟进事项"
                    data-blocked={
                      item.followup_priority?.qualification === "no" ||
                      undefined
                    }
                  >
                    {group === "all" && (
                      <span
                        className="af-action-state"
                        data-waiting={waiting.has(item.id)}
                      >
                        {waiting.has(item.id) ? "待补证" : "可行动"}
                      </span>
                    )}
                    {item.followup_priority?.qualification_gap ||
                      item.next_action ||
                      "待商定"}
                    {showLots && <small>{stageLabels[item.stage]}</small>}
                  </td>
                  <td data-label="商机主责">
                    <span
                      className="af-owner"
                      aria-hidden="true"
                      data-mine={item.owner_id === userId}
                    >
                      {queueInitial(
                        ownerNames.get(item.owner_id),
                        item.owner_id === userId,
                      )}
                    </span>
                    <span className="af-responsible">
                      {ownerNames.get(item.owner_id) ||
                        (item.owner_id === userId ? "本人" : "空间成员")}
                    </span>
                  </td>
                  <td data-label="跟进日期">
                    <time
                      dateTime={item.deadline ?? undefined}
                      data-timing={
                        group === "closed"
                          ? undefined
                          : !knownDay(item.deadline)
                            ? "unknown"
                            : knownDay(item.deadline) < todayKey
                              ? "past"
                              : knownDay(item.deadline) === todayKey
                                ? "today"
                                : "future"
                      }
                    >
                      <CommercialIcon name="calendar" size={15} />
                      {businessTime(item.deadline)}
                      {group !== "closed" &&
                        knownDay(item.deadline) &&
                        knownDay(item.deadline) <= todayKey && (
                          <small>
                            {knownDay(item.deadline) === todayKey
                              ? "今天跟进"
                              : "已过跟进日"}
                          </small>
                        )}
                    </time>
                  </td>
                  <td data-label="办理">
                    {item.followup_priority ? (
                      <button
                        className="cu-text-action"
                        data-reason=""
                        title={
                          opened === item.id
                            ? "收起依据（标题上按 ←）"
                            : "展开依据（标题上按 →）"
                        }
                        data-return-focus={"reason-" + item.id}
                        aria-expanded={opened === item.id}
                        aria-label={"跟进依据：" + item.title}
                        onClick={() => {
                          if (canLeave())
                            setOpened(opened === item.id ? "" : item.id);
                        }}
                      >
                        跟进依据
                        <CommercialIcon name="chevron" size={14} />
                      </button>
                    ) : (
                      <button
                        className="cu-text-action"
                        data-return-focus={"details-" + item.id}
                        onClick={(e) => {
                          e.currentTarget.focus({ preventScroll: true });
                          onOpen(item.id);
                        }}
                      >
                        查看档案
                      </button>
                    )}
                  </td>
                </tr>
                {opened === item.id && item.followup_priority && (
                  <tr className="cu-queue-basis">
                    <td colSpan={6}>
                      <FollowupReasons
                        {...props}
                        item={item}
                        editable={props.canReview && group !== "closed"}
                        defaultOpen
                      />
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      )}
      {pages > 1 && (
        <nav className="cu-queue-pages" aria-label="商机队列分页">
          <span role="status" aria-live="polite">
            第 {first + 1}–{first + visibleRows.length} 项，共 {rows.length} 项
            · 第 {currentPage}/{pages} 页
          </span>
          <button
            type="button"
            className="cu-text-action"
            disabled={currentPage === 1}
            onClick={() => turnPage(currentPage - 1)}
          >
            上一页
          </button>
          <button
            type="button"
            className="cu-text-action"
            disabled={currentPage === pages}
            onClick={() => turnPage(currentPage + 1)}
          >
            下一页
          </button>
        </nav>
      )}
      {!!tasks.length && (
        <section className="cu-desk-section">
          <h3>分给我的项目行动</h3>
          <ul>
            {tasks.map((t) => (
              <li key={t.id}>
                <button
                  className="cu-text-action"
                  data-return-focus={"assignment-" + t.id}
                  onClick={() => onOpen(t.opportunity_id, t.id)}
                >
                  {t.title}
                </button>
                <small>{businessTime(t.due_at)}</small>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!!today?.exploration.length && (
        <details className="cu-desk-section">
          <summary>待核实的探索候选 · {today.exploration.length}</summary>
          <ul>
            {today.exploration.map((item) => (
              <li key={item.id}>
                <button
                  className="cu-text-action"
                  onClick={() => onOpen(item.id)}
                >
                  {item.title}
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
      {onNavigate && (
        <button className="cu-text-action" onClick={() => onNavigate("drafts")}>
          查看草稿与审阅
        </button>
      )}
    </section>
  );
}
