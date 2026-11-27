"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { useAppPreferences } from "@/components/settings/app-preferences-provider";
import { AppIcon } from "@/components/ui/app-icon";

const navItems = [
  { href: "/", labelKey: "nav.feed", fallback: "首页", icon: "home" as const },
  { href: "/commercial", labelKey: "nav.commercial", fallback: "商业工作台", icon: "knowledge" as const },
  { href: "/inbox", labelKey: "nav.inbox", fallback: "Solution Intelligence", icon: "inbox" as const },
  { href: "/research", labelKey: "nav.research", fallback: "商机情报", icon: "spark" as const },
  { href: "/competitive", labelKey: "nav.competitive", fallback: "竞品策略", icon: "spark" as const },
  { href: "/studio", labelKey: "nav.studio", fallback: "Decision Studio", icon: "knowledge" as const },
  { href: "/saved", labelKey: "nav.saved", fallback: "稍后读", icon: "bookmark" as const },
  { href: "/knowledge", labelKey: "nav.knowledge", fallback: "知识库", icon: "knowledge" as const },
  { href: "/focus", labelKey: "nav.focus", fallback: "专注", icon: "focus" as const },
  { href: "/session-summary", labelKey: "nav.summary", fallback: "专注总结", icon: "summary" as const },
  { href: "/collector", labelKey: "nav.collector", fallback: "采集", icon: "collector" as const },
  { href: "/settings", labelKey: "nav.settings", fallback: "设置", icon: "settings" as const },
];

function isActive(pathname: string, href: string): boolean {
  if (href === "/") {
    return pathname === "/";
  }
  return pathname.startsWith(href);
}

export function MainNav() {
  const pathname = usePathname();
  const { t } = useAppPreferences();
  const navRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const activeItem = navRef.current?.querySelector<HTMLElement>("[data-active='true']");
    activeItem?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [pathname]);

  if (pathname === "/commercial" || pathname.startsWith("/commercial/")) {
    return null; // Commercial routes own their responsive workspace navigation.
  }

  return (
    <header className="sticky top-0 z-40 px-3 pt-3 md:px-6 md:pt-4">
      <div className="af-glass af-topbar-glass mx-auto flex w-full max-w-6xl items-center gap-3 rounded-lg px-3 py-2 md:px-4 md:py-2.5">
        <div className="shrink-0">
          <p className="text-[11px] font-semibold uppercase text-[var(--af-text-tertiary)]">
            Anti-FOMO
          </p>
        </div>
        <nav ref={navRef} className="flex flex-1 items-center justify-start gap-1.5 overflow-x-auto md:justify-end">
          {navItems.map((item) => {
            const active = isActive(pathname, item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`af-btn af-nav-chip shrink-0 px-3 py-1.5 text-[13px] ${
                  active ? "af-nav-chip-active" : "af-nav-chip-idle"
                }`}
                data-active={active ? "true" : undefined}
              >
                <AppIcon name={item.icon} className="h-3.5 w-3.5 shrink-0" />
                {t(item.labelKey, item.fallback)}
              </Link>
            );
          })}

          <input
            type="search"
            placeholder={t("common.searchPlaceholder", "搜索")}
            className="af-input ml-1 hidden w-36 py-1.5 text-[13px] md:block"
          />
          <Link
            href="/settings"
            aria-label={t("common.settings", "设置")}
            className="af-glass-orb-btn ml-1"
          >
            <AppIcon name="settings" className="h-4 w-4" />
          </Link>
          <div className="af-glass-orb-badge ml-1" aria-label="Anti-FOMO badge">
            AF
          </div>
        </nav>
      </div>
    </header>
  );
}
