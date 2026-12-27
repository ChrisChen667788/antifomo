"use client";

import { revealFocusedItem } from "./horizontal-focus";
import {
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import type { OpportunityStage } from "@/lib/api/commercial-business";
import { CommercialIcon } from "./icons";
import {
  catalog,
  findTools,
  groups,
  sections,
  shortcuts,
  toolLabel,
  type Tool,
} from "./r20-project-catalog";
import styles from "./r20-project.module.css";

type SwitchProps = {
  current: string;
  reviewer: boolean;
  onOpen: (id: string) => void;
};

function ToolDialog({
  current,
  reviewer,
  onOpen,
  dismiss,
}: SwitchProps & { dismiss: () => void }) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  const [scope, setScope] = useState<string>("");
  const results = findTools(query, reviewer);
  const matches = scope
    ? results.filter(({ tool }) => tool.group === scope)
    : results;
  const options = [{ id: "", label: "全部" }, ...groups];
  const selected = matches[active]?.tool;
  const optionId = selected ? listId + "-" + selected.id : undefined;

  useLayoutEffect(() => {
    const node = dialog.current!;
    if (typeof node.showModal === "function") node.showModal();
    else node.setAttribute("open", "");
    input.current?.focus();
    return () => node.close?.();
  }, []);

  useEffect(() => {
    if (optionId)
      document.getElementById(optionId)?.scrollIntoView?.({ block: "nearest" });
  }, [optionId, query, scope]);

  function selectScope(id: string) {
    setScope(id);
    setActive(0);
    input.current?.focus();
  }

  function close() {
    dialog.current?.close?.();
    dismiss();
  }

  function choose(id: string) {
    close();
    if (id !== current) onOpen(id);
  }

  return (
    <dialog
      ref={dialog}
      className={styles.dialog}
      aria-label="切换商机工具"
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div className={styles.dialogBody}>
        <div className={styles.search}>
          <CommercialIcon name="search" />
          <input
            ref={input}
            value={query}
            maxLength={80}
            role="combobox"
            type="text"
            autoComplete="off"
            spellCheck={false}
            placeholder={
              reviewer
                ? "搜索工具或事项，例如补件、售前申请、排期"
                : "搜索工具或事项，例如资料、经验"
            }
            aria-label="搜索商机工具"
            aria-expanded="true"
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={optionId}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
            }}
            onKeyDown={(event) => {
              if (event.nativeEvent.isComposing || event.keyCode === 229)
                return;
              if (event.key === "Escape") {
                event.preventDefault();
                close();
              } else if (selected && event.key === "Enter") {
                event.preventDefault();
                choose(selected.id);
              } else if (
                selected &&
                ["ArrowUp", "ArrowDown"].includes(event.key)
              ) {
                event.preventDefault();
                const step = event.key === "ArrowDown" ? 1 : -1;
                setActive((active + step + matches.length) % matches.length);
              }
            }}
          />
          {query && (
            <button
              type="button"
              aria-label="清空搜索"
              onClick={() => {
                setQuery("");
                setActive(0);
                input.current?.focus();
              }}
            >
              清空
            </button>
          )}
          <button type="button" aria-label="关闭工具查找" onClick={close}>
            关闭
          </button>
        </div>
        <div role="group" aria-label="按商机分区筛选" className={styles.scopes}>
          {options.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              aria-pressed={scope === id}
              onClick={() => selectScope(id)}
            >
              {label}
            </button>
          ))}
        </div>
        <div
          className={styles.results}
          role="listbox"
          id={listId}
          aria-label="商机工具"
        >
          {matches.map(({ tool, task }, index) => (
            <button
              type="button"
              key={tool.id}
              id={listId + "-" + tool.id}
              role="option"
              tabIndex={-1}
              aria-selected={index === active}
              aria-current={current === tool.id ? "page" : undefined}
              data-return-focus={"index-" + tool.id}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => choose(tool.id)}
              className={styles.option}
            >
              <CommercialIcon name={catalog[tool.id].icon} />
              <span>
                <strong>
                  {toolLabel(tool)}
                  {current === tool.id && (
                    <CommercialIcon name="check" size={16} />
                  )}
                </strong>
                <small>{task}</small>
              </span>
              <small>
                {current === tool.id
                  ? "当前工具"
                  : groups.find((g) => g.id === tool.group)?.label}
              </small>
            </button>
          ))}
        </div>
        {!matches.length && (
          <div className={styles.noMatch}>
            <span>没有匹配的工具。</span>
            {scope && results.length > 0 ? (
              <button type="button" onClick={() => selectScope("")}>
                查看其他分区的 {results.length} 项结果
              </button>
            ) : (
              <button
                type="button"
                onClick={() => {
                  setQuery("");
                  selectScope("");
                }}
              >
                查看全部工具
              </button>
            )}
          </div>
        )}
        <div className={styles.footer}>
          <span role="status">共 {matches.length} 项</span>
          <span>
            <kbd>↑</kbd> <kbd>↓</kbd> 选择　<kbd>Enter</kbd> 打开　
            <kbd>Esc</kbd> 关闭
          </span>
        </div>
      </div>
    </dialog>
  );
}

export function ProjectFinder(props: SwitchProps) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLElement>(null);
  const restoreFocus = useRef<HTMLElement | null>(null);
  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      const target = event.target;
      if (
        event.defaultPrevented ||
        event.repeat ||
        event.isComposing ||
        !event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        !(event.code === "KeyK" || event.key.toLowerCase() === "k") ||
        document.querySelector('dialog[open], [aria-modal="true"]') ||
        (target instanceof HTMLElement &&
          (target.isContentEditable ||
            target.closest("input, textarea, select, [contenteditable=true]")))
      )
        return;
      event.preventDefault();
      restoreFocus.current =
        document.activeElement instanceof HTMLElement &&
        document.activeElement !== document.body
          ? document.activeElement
          : null;
      setOpen(true);
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  function dismiss() {
    setOpen(false);
    const target = restoreFocus.current;
    restoreFocus.current = null;
    (target?.isConnected ? target : trigger.current)?.focus({
      preventScroll: true,
    });
  }
  return (
    <details className={"cu-project-index " + styles.index} open={open}>
      <summary
        ref={trigger}
        data-return-focus="project-finder"
        aria-label="查找商机工具"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-keyshortcuts="Alt+K"
        onClick={(event) => {
          event.preventDefault();
          setOpen(true);
        }}
      >
        <CommercialIcon name="search" size={16} />
        查找工具
        <kbd>Alt K</kbd>
      </summary>
      {open && <ToolDialog {...props} dismiss={dismiss} />}
    </details>
  );
}

// Disclosure navigation keeps standard Tab traversal and native button activation.
// Arrows only move focus. Opening a different tool may trigger a draft warning.
function navigateTools(e: ReactKeyboardEvent<HTMLDetailsElement>) {
  const menu = e.currentTarget;
  if (
    !menu.open ||
    e.ctrlKey ||
    e.metaKey ||
    e.altKey ||
    e.shiftKey ||
    e.nativeEvent.isComposing
  )
    return;
  const summary = menu.querySelector("summary");
  if (e.key === "Escape") {
    e.preventDefault();
    menu.open = false;
    summary?.focus();
    return;
  }
  const buttons = Array.from(menu.querySelectorAll("button"));
  if (!buttons.length) return;
  const n = buttons.findIndex((button) => button === e.target);
  const last = buttons.length - 1;
  const next =
    e.key === "Home"
      ? 0
      : e.key === "End"
        ? last
        : ["ArrowRight", "ArrowDown"].includes(e.key)
          ? n === last
            ? 0
            : n + 1
          : ["ArrowLeft", "ArrowUp"].includes(e.key)
            ? n <= 0
              ? last
              : n - 1
            : undefined;
  if (next !== undefined) {
    e.preventDefault();
    buttons[next].focus();
  }
}

type ShortcutsProps = SwitchProps & {
  group: string;
  stage: OpportunityStage;
  persona?: string;
  toolButton: (tool: Tool, source: string) => ReactNode;
  children?: ReactNode;
};

export function ProjectShortcuts({
  current,
  group,
  stage,
  persona,
  reviewer,
  onOpen,
  toolButton,
  children,
}: ShortcutsProps) {
  const selected = sections.find((tool) => tool.id === current);
  const links = shortcuts(group, current, stage, reviewer, persona);
  return (
    <nav className={styles.shortcuts} aria-label="当前分区工具" onFocus={revealFocusedItem}>
      {group !== "overview" && (
        <details
          key={current || group}
          className={"cu-section-tools " + styles.tools}
          onKeyDown={navigateTools}
        >
          <summary
            data-return-focus="project-current"
            aria-label={
              "切换分区工具 · " +
              (selected ? toolLabel(selected) : "资料与历史")
            }
          >
            {selected && (
              <CommercialIcon name={catalog[selected.id].icon} size={16} />
            )}
            {selected ? toolLabel(selected) : "资料与历史"}
            <CommercialIcon name="chevron" size={16} />
          </summary>
          <div role="group" aria-label="分区内可用工具">
            {sections
              .filter((t) => t.group === group)
              .map((t) => toolButton(t, "tool"))}
          </div>
        </details>
      )}
      {children}
      <div className={styles.related} role="group" aria-label="关联工具">
        {links.map((tool) => (
          <button
            type="button"
            key={tool.id}
            data-return-focus={"shortcut-" + tool.id}
            onClick={() => onOpen(tool.id)}
          >
            <CommercialIcon name={catalog[tool.id].icon} size={16} />
            {tool.id === "meetings" && reviewer
              ? "联访与售前协同"
              : toolLabel(tool)}
          </button>
        ))}
      </div>
    </nav>
  );
}

export function ProjectHeader({
  id,
  title,
  account,
  stage,
  owner,
  back,
  canBack,
}: {
  id: string;
  title: string;
  account: string;
  stage: string;
  owner: string;
  back: () => void;
  canBack: boolean;
}) {
  const [copy, setCopy] = useState<"ready" | "copied" | "manual">("ready");
  useEffect(() => {
    if (copy !== "copied") return;
    const timer = window.setTimeout(() => setCopy("ready"), 2200);
    return () => window.clearTimeout(timer);
  }, [copy]);
  async function copyId() {
    try {
      await navigator.clipboard.writeText(id);
      setCopy("copied");
    } catch {
      setCopy("manual");
    }
  }
  return (
    <header className={"cu-project-header " + styles.header}>
      <div className={styles.headerTools}>
        <button type="button" className={styles.back} onClick={back}>
          <CommercialIcon
            name="arrow"
            size={16}
            style={{ transform: "rotate(180deg)" }}
          />
          {canBack ? "返回上一页" : "返回商机列表"}
        </button>
        <button
          type="button"
          className={styles.copy}
          title={"复制完整商机编号 · " + id}
          aria-label="复制商机编号"
          onClick={copyId}
        >
          <span aria-live="polite">
            {copy === "copied"
              ? "已复制商机编号"
              : "商机编号 · " + id.slice(-8)}
          </span>
          {copy === "copied" ? (
            <CommercialIcon name="check" size={16} />
          ) : (
            <CommercialIcon name="copy" size={16} />
          )}
        </button>
      </div>
      {copy === "manual" && (
        <p className={styles.manual} role="status">
          请手动复制商机编号　<code>{id}</code>
        </p>
      )}
      <h1>{title}</h1>
      <div className={styles.meta}>
        <span>
          <CommercialIcon name="business" size={16} />
          {account}
        </span>
        <span aria-label={"商机阶段 " + stage} className={styles.stage}>
          {stage}
        </span>
        <span>
          <CommercialIcon name="people" size={16} />
          商机主责 <strong>{owner}</strong>
        </span>
      </div>
    </header>
  );
}
