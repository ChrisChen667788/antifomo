"use client";

import { useId, useRef, useState, type KeyboardEvent } from "react";
import { useFilterUndo, UndoFilter } from "./filter-undo";
import {
  RecordViews,
  useFilterClock,
  inWindow,
  type WindowFilter,
} from "./record-views";
import { RecordPeek } from "./record-peek";
import type {
  Assignee,
  BusinessAccount,
  Opportunity,
} from "@/lib/api/commercial-business";
import { stageLabels } from "./business-shared";
import { CommercialIcon } from "./icons";
import { workbenchMatch } from "./r20-launcher";
import { useReturnState } from "./workspace-navigation";
import styles from "./record-list.module.css";

const dateFormat = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  month: "2-digit",
  day: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
const time = (value: string | null) =>
  value && Number.isFinite(Date.parse(value)) ? Date.parse(value) : Infinity;

type Props = {
  accounts: BusinessAccount[];
  opportunities: Opportunity[];
  members: Assignee[];
  userId: string;
  spaceId?: string;
  openAccount: (id: string) => void;
  openRecord: (id: string) => void;
  collaborate?: (id: string) => void;
  customers: boolean;
  activeAccount?: string | null;
};

export function RecordList({
  accounts,
  opportunities,
  members,
  userId,
  spaceId,
  openAccount,
  openRecord,
  collaborate,
  customers,
  activeAccount,
}: Props) {
  // Keep the two sets of criteria distinct even without workspace history.
  const customerQuery = useReturnState("customers-query", "");
  const dealQuery = useReturnState("records-query", "");
  const customerType = useReturnState("customers-type", "");
  const dealStage = useReturnState("records-stage", "");
  const [q, find] = customers ? customerQuery : dealQuery;
  const [stage, filter] = customers ? customerType : dealStage;
  const dealsDensity = useReturnState("records-view", false);
  const customersDensity = useReturnState("customers-view", false);
  const [compact, toggle] = customers ? customersDensity : dealsDensity;
  const dealOwner = useReturnState("records-mine", false);
  const customerOwner = useReturnState("customers-mine", false);
  const [mine, setMine] = customers ? customerOwner : dealOwner;
  const [dealDue, setDue] = useReturnState<WindowFilter>("records-due", "all");
  const due = customers ? "all" : dealDue;
  const now = useFilterClock(due !== "all" && due !== "unset");
  const [order, sort] = useReturnState("records-sort", "");
  const names = new Map(accounts.map((r) => [r.id, r.name]));
  const owners = new Map(members.map((r) => [r.user_id, r.name]));
  const owner = (id: string) =>
    owners.get(id) || (id === userId ? "本人" : "其他空间成员");
  const account = (o: Opportunity) =>
    names.get(o.account_id) ?? o.queue_context?.account_name ?? "主体待核";
  const types = customers
    ? { candidate: "待核对", strong: "有强标识", merged: "已合并" }
    : stageLabels;
  const clients = customers
    ? accounts.filter(
        (a) =>
          (!mine || a.owner_id === userId) &&
          (!stage ||
            (stage === "merged"
              ? !!a.merged_into_id
              : !a.merged_into_id && stage === a.identity_status)) &&
          workbenchMatch(a.name, q),
      )
    : [];
  const list = customers
    ? []
    : opportunities.filter(
        (o) =>
          (!mine || o.owner_id === userId) &&
          inWindow(time(o.deadline), due, now) &&
          (!stage || stage === o.stage) &&
          workbenchMatch(
            [
              o.title,
              account(o),
              o.queue_context?.package_number,
              owner(o.owner_id),
              o.next_action,
              stageLabels[o.stage],
            ].join(" "),
            q,
          ),
      );
  if (order === "due") list.sort((a, b) => time(a.deadline) - time(b.deadline));
  if (order === "client")
    list.sort((a, b) => account(a).localeCompare(account(b), "zh-CN"));
  const rowId = useId();
  const search = useRef<HTMLInputElement>(null);
  const results = useRef<HTMLUListElement>(null);
  const [peek, preview] = useState<{
    id: string;
    from: "record" | "peek";
  } | null>(null);
  const peekIndex = peek ? list.findIndex((r) => r.id === peek.id) : -1;
  // A refreshed roster can remove the previewed project. Never revive an
  // obsolete modal if the same project later returns to the authorised list.
  if (peek && peekIndex < 0) preview(null);
  const count = customers ? clients.length : list.length;
  const undo = useFilterUndo<{
    q: string;
    stage: string;
    mine: boolean;
    due: WindowFilter;
  }>(
    JSON.stringify([spaceId, userId, customers]),
    JSON.stringify([q, stage, mine, due]),
  );
  const reset = (searchOnly = false) => {
    const next = searchOnly ? stage : "";
    undo.remember(
      searchOnly ? "搜索" : "筛选",
      JSON.stringify([
        "",
        next,
        searchOnly ? mine : false,
        searchOnly ? due : "all",
      ]),
      {
        q,
        stage,
        mine,
        due,
      },
    );
    if (!searchOnly) {
      setMine(false);
      if (!customers) setDue("all");
    }
    find("");
    filter(next);
    search.current?.focus();
  };
  const restore = () => {
    if (!undo.step) return;
    find(undo.step.previous.q);
    filter(undo.step.previous.stage);
    setMine(undo.step.previous.mine);
    if (!customers) setDue(undo.step.previous.due);
    undo.discard();
    search.current?.focus();
  };

  function moveTo(index: number, column = "record") {
    const target = results.current?.querySelectorAll<HTMLButtonElement>(
      `button[data-column="${column}"]`,
    )[index];
    if (!target) return;
    target.focus({ preventScroll: true });
    target.scrollIntoView?.({
      block: "nearest",
      inline: "nearest",
      behavior: "instant",
    });
  }

  function handleRowKey(e: KeyboardEvent<HTMLUListElement>) {
    if (
      e.altKey ||
      e.ctrlKey ||
      e.metaKey ||
      e.shiftKey ||
      e.nativeEvent.isComposing
    )
      return;
    const button = (e.target as Element).closest<HTMLButtonElement>(
      "button[data-column]",
    );
    if (!button) return;
    const index = Number(button.closest("li")?.dataset.index);
    const column = button.dataset.column;
    if (!Number.isInteger(index) || !column) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      search.current?.focus();
    } else if (e.key === "ArrowRight" && !customers && column === "record") {
      e.preventDefault();
      preview({ id: list[index].id, from: "record" });
    } else if (e.key === "ArrowLeft" && column !== "record") {
      e.preventDefault();
      moveTo(index);
    } else {
      const destination = {
        Home: 0,
        End: count - 1,
        ArrowUp: index - 1,
        ArrowDown: index + 1,
      };
      if (!Object.hasOwn(destination, e.key)) return;
      e.preventDefault();
      moveTo(destination[e.key as keyof typeof destination], column);
    }
  }

  function closePeek(opening: boolean) {
    if (peek) moveTo(peekIndex, opening ? "record" : peek.from);
    preview(null);
  }
  const density = compact ? "显示详细行" : "切换紧凑行";
  return (
    <div
      className={styles.directory}
      data-compact={compact || undefined}
      data-customers={customers || undefined}
    >
      <span className="sr-only" id={rowId + "-keys"}>
        上下键浏览结果，Home 和 End 跳至首尾，回车打开，Esc 返回搜索。
        {!customers && "向右键速览，左右键切换商机。"}
      </span>
      <div className={styles.toolbar}>
        <div className={styles.find}>
          <CommercialIcon name="search" size={17} />
          <input
            ref={search}
            type="search"
            aria-describedby={rowId + "-keys"}
            aria-keyshortcuts="ArrowDown ArrowUp"
            className="cu-field"
            aria-label={customers ? "搜索客户主体" : "搜索商机档案"}
            placeholder={
              customers ? "搜索客户名称" : "商机、客户、负责人或下一步"
            }
            value={q}
            onChange={(e) => find(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.nativeEvent.isComposing ||
                e.altKey ||
                e.ctrlKey ||
                e.metaKey ||
                e.shiftKey
              )
                return;
              if (e.key === "Escape" && q) {
                e.preventDefault();
                e.stopPropagation();
                reset(true);
              }
              if (count && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
                e.preventDefault();
                moveTo(e.key === "ArrowUp" ? count - 1 : 0);
              }
              if (e.key === "Enter" && count === 1) {
                e.preventDefault();
                moveTo(0);
                if (customers) openAccount(clients[0].id);
                else openRecord(list[0].id);
              }
            }}
          />
        </div>
        <select
          className="cu-field"
          aria-label={customers ? "标识状态" : "商机阶段筛选"}
          data-filtered={!!stage || undefined}
          value={stage}
          onChange={(e) => filter(e.target.value)}
        >
          <option value="">{customers ? "全部状态" : "全部阶段"}</option>
          {Object.entries(types).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        {!customers && (
          <select
            className="cu-field"
            aria-label="商机排序"
            data-filtered={!!order || undefined}
            value={order}
            onChange={(e) => sort(e.target.value)}
          >
            <option value="">默认顺序</option>
            <option value="due">跟进时间升序</option>
            <option value="client">客户名称</option>
          </select>
        )}
        {(stage || q || mine || due !== "all") && (
          <button
            type="button"
            onClick={() => reset()}
            className={styles.clear}
          >
            <CommercialIcon name="close" size={14} />
            清除筛选
          </button>
        )}
        {undo.step && (
          <UndoFilter
            className={styles.clear}
            label={undo.step.label}
            restore={restore}
          />
        )}
        {!customers && count > 0 && (
          <span className={styles.hints} aria-hidden="true">
            <kbd>↑↓</kbd>浏览 <kbd>→</kbd>速览
          </span>
        )}
        <span
          role="status"
          aria-atomic="true"
          data-filtered={!!(stage || q || mine || due !== "all") || undefined}
        >
          <span className="sr-only">
            {undo.step && "已清除" + undo.step.label + "，可撤销。"}
            {customers ? "客户" : "商机"}匹配数与总数
          </span>
          {count} / {customers ? accounts.length : opportunities.length}
        </span>
        <button
          className={styles.density}
          title={density}
          type="button"
          aria-label="紧凑行"
          aria-pressed={compact}
          onClick={() => toggle(!compact)}
        >
          <CommercialIcon name={compact ? "menu" : "density"} size={17} />
          紧凑
        </button>
      </div>
      {spaceId && userId && (
        <RecordViews
          key={JSON.stringify([spaceId, userId, customers])}
          space={spaceId}
          user={userId}
          customers={customers}
          query={q}
          filter={{ mine, due, stage, compact, order: customers ? "" : order }}
          setMine={setMine}
          setDue={setDue}
          apply={(f) => {
            undo.discard();
            find("");
            filter(f.stage);
            setMine(f.mine);
            toggle(f.compact);
            if (!customers) {
              sort(f.order);
              setDue(f.due);
            }
            search.current?.focus();
          }}
        />
      )}
      {count === 0 ? (
        <p className={styles.empty}>
          没有符合条件的{customers ? "客户" : "商机"}。
          <button type="button" onClick={() => reset()}>
            查看全部
          </button>
        </p>
      ) : (
        <ul
          ref={results}
          className={styles.list}
          onKeyDown={handleRowKey}
          aria-describedby={rowId + "-keys"}
          aria-label={customers ? "客户主体列表" : "商机列表"}
        >
          <li aria-hidden="true" className={styles.head}>
            {customers ? (
              <>
                <span>客户主体</span>
                <span>标识状态</span>
                <span>主责</span>
                <span>版本</span>
              </>
            ) : (
              <>
                <span data-sorted={order === "client" || undefined}>
                  商机与客户
                  {order === "client" && (
                    <CommercialIcon name="arrow" size={14} />
                  )}
                </span>
                <span>阶段</span>
                <span>下一步</span>
                <span>主责</span>
                <span data-sorted={order === "due" || undefined}>
                  跟进时间 · 北京
                  {order === "due" && <CommercialIcon name="arrow" size={14} />}
                </span>
              </>
            )}
            <span />
          </li>
          {clients.map((a, position) => (
            <li
              key={a.id}
              data-index={position}
              data-selected={activeAccount === a.id || undefined}
            >
              <button
                type="button"
                className={styles.record}
                data-column="record"
                aria-current={activeAccount === a.id ? "true" : undefined}
                onClick={() => openAccount(a.id)}
              >
                <strong>{a.name}</strong>
                <span
                  className={styles.tag}
                  data-stage={a.identity_status === "strong" ? "won" : "lead"}
                >
                  {a.identity_status === "strong"
                    ? "有强标识"
                    : "主体候选，仍需核对"}
                  {a.merged_into_id ? " · 已合并" : ""}
                </span>
                <span>{owner(a.owner_id)}</span>
                <small>第 {a.revision} 版</small>
              </button>
              <CommercialIcon name="chevron" size={14} />
            </li>
          ))}
          {list.map((o, position) => (
            <li
              key={o.id}
              data-index={position}
              data-selected={peek?.id === o.id || undefined}
            >
              <button
                type="button"
                className={styles.record}
                data-return-focus={"open-" + o.id}
                onClick={() => openRecord(o.id)}
                data-column="record"
                aria-keyshortcuts="ArrowRight"
                title="回车打开档案，向右键速览"
              >
                <span>
                  <strong id={rowId + "-" + position}>{o.title}</strong>
                  <small>
                    {account(o)}{" "}
                    <span className={styles.revision}>
                      · 第 {o.revision} 版
                    </span>
                  </small>
                </span>
                <span className={styles.tag} data-stage={o.stage}>
                  {stageLabels[o.stage]}
                </span>
                <span className={styles.action}>
                  <span className="sr-only">下一步：</span>
                  {o.next_action || "待安排"}
                </span>
                <span className={styles.owner}>
                  <span className="sr-only">主责：</span>
                  {owner(o.owner_id)}
                </span>
                <span className={styles.time}>
                  <span className="sr-only">跟进时间，北京时间：</span>
                  {time(o.deadline) < Infinity ? (
                    <time dateTime={o.deadline!}>
                      {dateFormat.format(time(o.deadline))}
                    </time>
                  ) : (
                    "时间待核"
                  )}
                </span>
              </button>
              <div className={styles.rowTools}>
                <button
                  className={styles.peek}
                  aria-haspopup="dialog"
                  aria-label={"速览第 " + (position + 1) + " 项"}
                  aria-describedby={rowId + "-" + position}
                  type="button"
                  data-column="peek"
                  onClick={() => preview({ id: o.id, from: "peek" })}
                  title="速览商机"
                >
                  <CommercialIcon name="peek" size={18} />
                  <span>速览</span>
                </button>
                {collaborate ? (
                  <button
                    data-column="quick"
                    className={styles.quick}
                    type="button"
                    aria-label={"进入项目协同 · " + o.title}
                    onClick={() => collaborate(o.id)}
                  >
                    协同
                    <CommercialIcon name="arrow" size={14} />
                  </button>
                ) : (
                  <CommercialIcon name="chevron" size={14} />
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {peekIndex >= 0 && (
        <RecordPeek
          {...{ account, owner, list, collaborate }}
          index={peekIndex}
          pick={(id) => preview({ id, from: peek?.from ?? "peek" })}
          close={closePeek}
          open={openRecord}
        />
      )}
    </div>
  );
}
