"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useAppPreferences } from "@/components/settings/app-preferences-provider";
import { AppIcon } from "@/components/ui/app-icon";
import { classicLabels } from "./classic-labels";
import css from "./classic.module.css";

// Page names are short. Also accept the terms people use for their task.
const keywords: Record<string, string> = {
  "/": "首页 信息流 feed",
  "/commercial": "销售 售前 交付 服务 招投标 标书 项目 工作台 bids delivery sales",
  "/inbox": "解决方案 智囊 inbox",
  "/research": "情报 研报 监控 商机 research",
  "/competitive": "竞品 对标 competitor",
  "/studio": "决策 证据 文档 笔记本 notebook",
  "/knowledge": "知识库 账户 客户 机会 accounts customers",
  "/saved": "稍后读 收藏 bookmarks",
  "/focus": "专注 计时 timer",
  "/session-summary": "总结 复盘",
  "/settings": "设置 外观 主题 语言 theme language",
};

function isActive(pathname: string, href: string) {
  if (href === "/") return pathname === "/" || pathname.startsWith("/items/");
  return pathname === href || pathname.startsWith(href + "/");
}

export function MainNav() {
  const pathname = usePathname();
  if (isActive(pathname, "/commercial")) return null;
  return <ClassicNav key={pathname} pathname={pathname} />;
}

function ClassicNav({ pathname }: { pathname: string }) {
  const { t, preferences } = useAppPreferences();
  const labels = classicLabels(preferences.language);
  const groups = [
    {
      title: labels.workspace,
      items: [
        ["/", t("nav.feed", "首页"), "home"],
        ["/commercial", labels.workbench, "briefcase"],
        ["/inbox", t("nav.inbox", "解决方案智囊"), "inbox"],
        ["/research", t("nav.research", "商机情报"), "radar"],
      ],
    },
    {
      title: labels.research,
      items: [
        ["/competitive", labels.competitive, "compare"],
        ["/studio", "Decision Studio", "studio"],
        ["/knowledge", t("nav.knowledge", "知识库"), "knowledge"],
        ["/saved", t("nav.saved", "稍后读"), "bookmark"],
      ],
    },
    {
      title: labels.personal,
      items: [
        ["/focus", t("nav.focus", "专注"), "focus"],
        ["/session-summary", t("nav.summary", "专注总结"), "summary"],
        ["/collector", t("nav.collector", "采集"), "collector"],
        ["/settings", t("nav.settings", "设置"), "settings"],
      ],
    },
  ] as const;
  const dialog = useRef<HTMLDialogElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const terms = query.normalize("NFKC").trim().toLowerCase().split(/\s+/);
  const filtered = groups.map(({ title, items }) => ({
    title,
    items: items.filter(([href, label]) => {
      const text = [label, href, title, keywords[href], href === "/" ? labels.feed : ""]
        .join(" ").normalize("NFKC").toLowerCase();
      return terms.every((term) => text.includes(term));
    }),
  }));
  const firstMatch = filtered.find((group) => group.items.length)?.items[0]?.[0];

  function open() {
    if (!dialog.current || dialog.current.open) return;
    setQuery("");
    const list = dialog.current.querySelector("nav");
    if (list) list.scrollTop = 0;
    dialog.current.showModal();
    search.current?.focus();
  }

  useEffect(() => {
    const key = (event: globalThis.KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.altKey || event.shiftKey) return;
      if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "k") return;
      if (document.querySelector("dialog[open], [aria-modal=true]")) return;
      if (
        event.target instanceof HTMLElement &&
        event.target.closest("input,textarea,select,[contenteditable=true]")
      )
        return;
      event.preventDefault();
      open();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);

  function navigate(event: KeyboardEvent<HTMLDialogElement>) {
    if (event.nativeEvent.isComposing || event.defaultPrevented) return;
    const links = Array.from(event.currentTarget.querySelectorAll("a"));
    if (!links.length) return;
    const index = links.indexOf(event.target as HTMLAnchorElement);
    if (index >= 0 && (event.key === "Home" || event.key === "End")) {
      event.preventDefault();
      links[event.key === "Home" ? 0 : links.length - 1].focus();
    } else if (event.target === search.current && event.key === "Enter") {
      event.preventDefault();
      links[0].click();
    } else if (
      (index >= 0 || event.target === search.current) &&
      ["ArrowDown", "ArrowUp"].includes(event.key)
    ) {
      event.preventDefault();
      if (index === 0 && event.key === "ArrowUp") search.current?.focus();
      else if (event.key === "ArrowDown") links[(index + 1) % links.length].focus();
      else links[index < 0 ? links.length - 1 : index - 1].focus();
    }
  }

  function links(inDialog = false) {
    const items = (inDialog ? filtered : groups).map(({ title, items: match }) => {
      if (!match.length) return null;
      return (
        <div className={css.group} key={title}>
          <p>{title}</p>
          {match.map(([href, label, icon]) => (
            <Link
              key={href}
              href={href}
              prefetch={false}
              className={css.link}
              aria-current={isActive(pathname, href) ? "page" : undefined}
              data-enter={inDialog && href === firstMatch ? "" : undefined}
              onClick={inDialog ? () => dialog.current?.close() : undefined}
            >
              <AppIcon name={icon} width={18} />
              <span>{label}</span>
              {inDialog && <AppIcon className={css.enter} name="return" width={16} />}
            </Link>
          ))}
        </div>
      );
    });
    return items.some(Boolean) ? (
      items
    ) : (
      <p role="status" className={css.empty}>
        {labels.empty}
      </p>
    );
  }

  return (
    <header className={css.shell}>
      <a href="#classic-main" className={css.skip}>
        {labels.skip}
      </a>
      <Link href="/" className={css.brand} prefetch={false}>
        <Image src="/icon.svg" width={26} height={26} unoptimized alt="" />
        Anti-FOMO
      </Link>
      <button
        type="button"
        aria-haspopup="dialog"
        aria-keyshortcuts="Control+k Meta+k"
        className={css.find}
        onClick={open}
      >
        <span className={css.findDesktop}>
          <AppIcon name="search" width={18} />
          {labels.search}
        </span>
        <span className={css.findMobile}>
          <AppIcon name="menu" width={18} height={18} />
          {labels.nav}
        </span>
        <kbd aria-hidden="true">⌘ / Ctrl K</kbd>
      </button>
      <nav aria-label={labels.nav} className={css.desktop}>
        {links()}
      </nav>
      <dialog
        className={css.dialog}
        ref={dialog}
        aria-label={labels.nav}
        onKeyDown={navigate}
        onClick={(event) => {
          if (event.target === event.currentTarget) dialog.current?.close();
        }}
      >
        <div className={css.query}>
          <AppIcon name="search" width={18} />
          <input
            type="search"
            autoComplete="off"
            ref={search}
            placeholder={labels.search}
            aria-label={labels.search}
            value={query}
            onChange={(event) => setQuery(event.currentTarget.value)}
          />
          <button type="button" aria-label={labels.close} onClick={() => dialog.current?.close()}>
            <AppIcon name="close" width={18} height={18} />
          </button>
        </div>
        <nav key={query} aria-label={labels.nav}>
          {links(true)}
        </nav>
        <div className={css.shortcuts}>
          <span><kbd>↑ ↓</kbd> {labels.move}</span>
          <span><kbd>↵</kbd> {labels.open}</span>
          <span><kbd>Esc</kbd> {labels.close}</span>
        </div>
      </dialog>
    </header>
  );
}
