"use client";
import { useEffect, useId, useRef, useState } from "react";
import { CommercialIcon, type CommercialIconName } from "./icons";
import {
  useNavigationTrail,
  type WorkspaceRoute,
} from "./workspace-navigation";
import styles from "./r36-launcher.module.css";

type Entry<T extends string> = {
  key: T;
  label: string;
  icon: CommercialIconName;
  group: string;
  keywords?: string;
};
const aliases: Record<string, string> = {
  bidroom:
    "投标 标书 招标文件 标包 核对 证明 更正 资质 条款 RFP bid tender evidence package",
  dealroom: "销售 决策链 决策人 决策委员会 关系图 buying committee sales",
  terms: "商务 评审 报价 法务 财务 承诺 合同 contract terms approval",
  fulfilment: "交付 售后 工单 SLA 复验 ticket support",
  people: "售前 排班 资源 派单 skills capacity",
  handoff: "移交 交接 验收 transfer",
  practice: "新人 带教 演练 教练 coaching",
  learning: "复盘 教训 知识 经验 lessons",
  collaboration: "项目协同 商机队列 带教 组织 待办",
  today: "我的 待办 今日 任务 值班 认领 queue",
  business: "项目 客户 销售 售前 标书 标包 联访 方案 deals sales",
  intelligence: "信号 公告 招标 招投标 政策 招采 赛道 radar",
  service: "服务 工单 验收 售后 SLA 支持 service",
  memory: "个人 知识 方法 复用 新人 memory",
  evidence: "原文 证明 证据 来源 附件 evidence",
  drafts: "材料 复核 审核 review",
  members: "团队 同事 角色 邀请 member",
  profile: "设置 企业 管理 组织 范围 settings",
  quality: "质量 费用 成本",
  runs: "运行 任务 日志 进度",
  outcomes: "试用 指标 岗位 复盘",
  pilot: "试点 移交",
  portfolio: "组合 复盘",
  migration: "导入 资料",
};
export function workbenchMatch(source: string, query: string) {
  const norm = (t: string) => t.normalize("NFKC").toLocaleLowerCase().trim();
  const haystack = norm(source);
  return norm(query)
    .split(/\s+/)
    .every((t) => haystack.includes(t));
}
// Keep menu order when browsing. For typed queries prefer a visible label
// over a match buried in synonyms, without granting access to any new entry.
export function rankedDestinations<T extends string>(
  entries: Entry<T>[],
  query: string,
) {
  const norm = (s: string) => s.normalize("NFKC").trim().toLowerCase();
  const phrase = norm(query);
  if (!phrase) return entries;
  const ranked: Entry<T>[][] = [[], [], [], []];
  for (const entry of entries) {
    const label = norm(entry.label);
    if (
      !workbenchMatch(
        [label, entry.group, entry.keywords, aliases[entry.key]].join(" "),
        phrase,
      )
    )
      continue;
    const rank =
      label === phrase
        ? 0
        : label.startsWith(phrase)
          ? 1
          : workbenchMatch(label, phrase)
            ? 2
            : 3;
    ranked[rank].push(entry);
  }
  return ranked.flat();
}

// Only hydrate recent labels from the destinations visible right now.
// A filtered or revoked project must not come back as a navigation shortcut.
function destinationKey(
  route: WorkspaceRoute,
  project: boolean,
  selectedProject?: string,
) {
  if (!project) {
    if (
      route.opportunityId ||
      route.signalId ||
      route.radarWorkId ||
      route.tool ||
      route.section
    )
      return;
    return route.tab;
  }
  if (route.tab !== "collaboration") return;
  if (route.opportunityId !== selectedProject) {
    if (route.opportunityId && (!route.tool || route.tool === "work"))
      return "open/" + route.opportunityId;
    if (route.opportunityId) return;
  }
  return route.tool ?? (route.opportunityId ? "work" : undefined);
}

export function Launcher<T extends string>({
  entries,
  go,
  en = false,
  project = false,
}: {
  entries: Entry<T>[];
  go: (key: T) => void;
  en?: boolean;
  project?: boolean;
}) {
  const id = useId();
  const box = useRef<HTMLDialogElement>(null),
    field = useRef<HTMLInputElement>(null),
    trigger = useRef<HTMLButtonElement>(null);
  const [query, update] = useState(""),
    [pos, setPos] = useState(0);
  const [scope, chooseScope] = useState<
    "all" | "tools" | "projects" | "recent"
  >("all");
  const trail = useNavigationTrail();
  const selected = trail.route?.opportunityId;
  const currentKey =
    trail.route && destinationKey(trail.route, project, selected);
  const live = new Map<string, Entry<T>>(
    entries.map((item) => [item.key, item]),
  );
  const current = currentKey ? live.get(currentKey) : undefined;
  const here = project && selected ? live.get("open/" + selected) : undefined;
  const recent = new Map<T, () => void>();
  for (const { route, resume } of trail.recent) {
    const key = destinationKey(route, project, selected);
    const item = key && live.get(key);
    if (item && key !== currentKey && !recent.has(item.key))
      recent.set(item.key, resume);
    if (recent.size === 6) break;
  }
  const recentItems = [...recent.keys()].map((key) => live.get(key)!);
  const previous = recentItems[0];
  const byProject =
    project && entries.some((entry) => entry.key.startsWith("open/"));
  const showRecent = !!previous || scope === "recent";
  const scoped =
    scope === "recent"
      ? recentItems
      : entries.filter(
          (entry) =>
            scope === "all" ||
            (scope === "projects") === entry.key.startsWith("open/"),
        );
  const visible = rankedDestinations(scoped, query);
  const scopeMiss =
    !visible.length && scope !== "all"
      ? rankedDestinations(entries, query).length
      : 0;
  const active = Math.max(0, Math.min(pos, visible.length - 1));
  const title = en ? "Jump to" : "快速前往";
  function resetScope() {
    chooseScope("all");
    setPos(0);
    field.current?.focus();
  }
  function show() {
    if (
      !box.current ||
      box.current.open ||
      document.querySelector("dialog[open],[aria-modal=true]")
    )
      return;
    chooseScope("all");
    update("");
    setPos(0);
    box.current.showModal();
    const list = box.current.querySelector('[role="listbox"]');
    if (list) list.scrollTop = 0;
    field.current?.focus();
  }
  useEffect(() => {
    function toggle(e: KeyboardEvent) {
      if (
        e.defaultPrevented ||
        e.isComposing ||
        e.repeat ||
        !(e.metaKey || e.ctrlKey) ||
        e.shiftKey ||
        e.altKey ||
        e.key.toLowerCase() !== "k"
      )
        return;
      if (
        document.querySelector("dialog[open],[aria-modal=true]") &&
        !box.current?.open
      )
        return;
      e.preventDefault();
      if (box.current?.open) box.current.close();
      else show();
    }
    document.addEventListener("keydown", toggle);
    return () => document.removeEventListener("keydown", toggle);
  }, []);
  function select(key: T, resume = scope === "recent") {
    box.current?.close();
    if (resume) recent.get(key)?.();
    else go(key);
  }
  function move(index: number) {
    if (!visible.length) return;
    const newIndex = (index + visible.length) % visible.length;
    setPos(newIndex);
    document
      .getElementById(id + "-row" + newIndex)
      ?.scrollIntoView?.({ block: "nearest" });
  }
  return (
    <>
      <button
        className="af-launch"
        ref={trigger}
        type="button"
        aria-label={title}
        aria-haspopup="dialog"
        aria-keyshortcuts="Control+k Meta+k"
        title={title + " (⌘ K / Ctrl K)"}
        onClick={show}
      >
        <CommercialIcon name="search" />
        <span>{title}</span>
        <kbd>⌘ / Ctrl K</kbd>
      </button>
      <dialog
        ref={box}
        className="af-switch"
        aria-label={title}
        onClose={() => update("")}
        onClick={(e) => {
          if (e.target === e.currentTarget) box.current?.close();
        }}
      >
        <div>
          <header>
            <CommercialIcon name="search" size={22} />
            <input
              ref={field}
              role="combobox"
              aria-label={en ? "Search destinations" : "搜索工作台入口"}
              aria-expanded="true"
              aria-controls={id}
              aria-autocomplete="list"
              aria-activedescendant={
                visible.length ? id + "-row" + active : undefined
              }
              autoComplete="off"
              value={query}
              placeholder={
                en
                  ? "Search workflows or projects…"
                  : project
                    ? "搜索流程或商机…"
                    : "搜功能，如招标、工单、成员…"
              }
              onChange={(e) => {
                update(e.target.value);
                setPos(0);
                const list = document.getElementById(id);
                if (list) list.scrollTop = 0;
              }}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing) return;
                if (e.key === "Enter" && e.shiftKey) {
                  e.preventDefault();
                  if (
                    previous &&
                    scope === "all" &&
                    !query &&
                    !e.repeat &&
                    !e.ctrlKey &&
                    !e.metaKey &&
                    !e.altKey
                  )
                    select(previous.key, true);
                  return;
                }
                if (e.key === "Home" || e.key === "End") {
                  if (e.ctrlKey || e.metaKey) {
                    e.preventDefault();
                    move(e.key === "Home" ? 0 : visible.length - 1);
                  }
                } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                  e.preventDefault();
                  move(active + (e.key === "ArrowDown" ? 1 : -1));
                } else if (e.key === "Enter" && visible.length) {
                  e.preventDefault();
                  select(visible[active].key);
                }
              }}
            />
            <button
              type="button"
              aria-label={en ? "Close search" : "关闭快速前往"}
              onClick={() => box.current?.close()}
            >
              Esc
            </button>
          </header>
          {(byProject || showRecent) && (
            <div
              className={"r24-scope " + styles.scopes}
              role="group"
              aria-label={en ? "Search scope" : "查找范围"}
            >
              {(
                [
                  ["all", "全部", "All"],
                  ["recent", "最近", "Recent"],
                  ["tools", "工作流程", "Workflows"],
                  ["projects", "商机", "Projects"],
                ] as const
              )
                .filter(([key]) =>
                  key === "recent" ? showRecent : key === "all" || byProject,
                )
                .map(([key, zh, us]) => (
                  <button
                    type="button"
                    key={key}
                    aria-pressed={scope === key}
                    onClick={() => {
                      chooseScope(key);
                      setPos(0);
                      const list = document.getElementById(id);
                      if (list) list.scrollTop = 0;
                      field.current?.focus();
                    }}
                  >
                    {en ? us : zh}
                  </button>
                ))}
              <span aria-live="polite">
                {visible.length} {en ? "results" : "项"}
              </span>
            </div>
          )}
          {scope === "recent" && (here || current) && (
            <div className={styles.context}>
              <CommercialIcon
                name={here?.icon ?? current?.icon ?? "clock"}
                size={15}
              />
              <span>{en ? "Now" : "当前"}</span>
              <b>{[here?.label, current?.label].filter(Boolean).join(" · ")}</b>
            </div>
          )}
          <div
            role="listbox"
            id={id}
            aria-label={en ? "Destinations" : "工作台入口"}
          >
            {visible.map((item, index) => (
              <div
                role="option"
                aria-selected={index === active}
                id={id + "-row" + index}
                key={item.key}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => select(item.key)}
              >
                <CommercialIcon name={item.icon} />
                <strong>{item.label}</strong>
                <small>
                  {item.key === currentKey
                    ? en
                      ? "Current"
                      : "当前"
                    : item.group}
                </small>
                {index === active && <CommercialIcon name="return" size={15} />}
              </div>
            ))}
          </div>
          {!visible.length && (
            <div className="af-no-match" role="status">
              <CommercialIcon name="search" size={20} />
              {scopeMiss ? (
                <>
                  <p>
                    {en
                      ? "No results in this scope."
                      : "当前范围内没有匹配结果。"}
                  </p>
                  <button type="button" onClick={resetScope}>
                    {en ? "Show all results" : "查看全部结果"} · {scopeMiss}
                  </button>
                </>
              ) : (
                <p>
                  {en
                    ? "No matches. Try a different name."
                    : project
                      ? "未找到匹配结果，试试项目名、客户或流程名称。"
                      : "未找到入口，请换一个功能名称。"}
                </p>
              )}
            </div>
          )}
          <footer className={styles.shortcuts}>
            {previous && scope === "all" && !query && (
              <button
                type="button"
                aria-keyshortcuts="Shift+Enter"
                title={(en ? "Return to " : "返回") + previous.label}
                aria-label={(en ? "Return to " : "返回") + previous.label}
                onClick={() => select(previous.key, true)}
              >
                <CommercialIcon name="clock" size={14} />
                <span>{previous.label}</span>
                <kbd>Shift ↵</kbd>
              </button>
            )}
            <span>
              {en
                ? "↑ ↓ Select　↵ Open　Esc Cancel"
                : "↑ ↓ 选择　↵ 打开　Esc 返回"}
            </span>
          </footer>
        </div>
      </dialog>
    </>
  );
}
