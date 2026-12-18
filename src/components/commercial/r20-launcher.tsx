"use client";
import { useEffect, useId, useRef, useState } from "react";
import { CommercialIcon, type CommercialIconName } from "./icons";

type Entry<T extends string> = {
  key: T;
  label: string;
  icon: CommercialIconName;
  group: string;
};
const aliases: Record<string, string> = {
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
export function Launcher<T extends string>({
  entries,
  go,
}: {
  entries: Entry<T>[];
  go: (key: T) => void;
}) {
  const id = useId();
  const box = useRef<HTMLDialogElement>(null),
    field = useRef<HTMLInputElement>(null),
    trigger = useRef<HTMLButtonElement>(null);
  const [query, update] = useState(""),
    [pos, setPos] = useState(0);
  const visible = entries.filter((entry) =>
    workbenchMatch(
      [entry.label, entry.group, aliases[entry.key]].join(" "),
      query,
    ),
  );
  const active = Math.max(0, Math.min(pos, visible.length - 1));
  function show() {
    if (
      !box.current ||
      box.current.open ||
      document.querySelector("dialog[open],[aria-modal=true]")
    )
      return;
    update("");
    setPos(0);
    box.current.showModal();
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
  function select(key: T) {
    box.current?.close();
    go(key);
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
        aria-label="快速前往"
        aria-haspopup="dialog"
        aria-keyshortcuts="Control+k Meta+k"
        title="快速前往（⌘ K / Ctrl K）"
        onClick={show}
      >
        <CommercialIcon name="search" />
        <span>快速前往</span>
        <kbd>⌘ / Ctrl K</kbd>
      </button>
      <dialog
        ref={box}
        className="af-switch"
        aria-label="快速前往"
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
              aria-label="搜索工作台入口"
              aria-expanded="true"
              aria-controls={id}
              aria-autocomplete="list"
              aria-activedescendant={
                visible.length ? id + "-row" + active : undefined
              }
              autoComplete="off"
              value={query}
              placeholder="搜功能，如招标、工单、成员…"
              onChange={(e) => {
                update(e.target.value);
                setPos(0);
                const list = document.getElementById(id);
                if (list) list.scrollTop = 0;
              }}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing) return;
                if (e.key === "ArrowDown" || e.key === "ArrowUp") {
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
              aria-label="关闭快速前往"
              onClick={() => box.current?.close()}
            >
              Esc
            </button>
          </header>
          <div role="listbox" id={id} aria-label="工作台入口">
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
                <small>{item.group}</small>
                {index === active && <span aria-hidden>↵</span>}
              </div>
            ))}
          </div>
          {!visible.length && (
            <p role="status">未找到入口，请换一个功能名称。</p>
          )}
          <footer>↑ ↓ 选择　↵ 打开　Esc 返回</footer>
        </div>
      </dialog>
    </>
  );
}
