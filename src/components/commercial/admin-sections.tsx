"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { CommercialIcon, type CommercialIconName } from "./icons";
import { Panel } from "./ui";
import sections from "./admin-navigation.module.css";
import css from "./admin-sections.module.css";

export function focusAdminPart(target?: HTMLElement | null) {
  if (!target) return;
  if (target instanceof HTMLDetailsElement) target.open = true;
  target.focus({ preventScroll: true });
  target.scrollIntoView?.({ block: "start" });
}

export function AdminJump({
  label,
  items,
  compact = false,
}: {
  compact?: boolean;
  label: string;
  items: [string, string, boolean?][];
}) {
  const options = items.filter(([, , visible]) => visible !== false);
  const [active, setActive] = useState("");
  const [chosen, setChosen] = useState("");
  const nav = useRef<HTMLElement>(null);
  const ids = options.map(([id]) => id).join(" ");
  useEffect(() => {
    const page = nav.current?.closest<HTMLElement>("[data-admin-page]");
    if (!page) return;
    const parts = Array.from(
      page.querySelectorAll<HTMLElement>("[data-admin-part]"),
    );
    const positions = () => {
      const boundary = Math.min(180, window.innerHeight / 3);
      const current = parts
        .filter((el) => el.getBoundingClientRect().top <= boundary)
        .at(-1);
      setActive((current ?? parts[0])?.dataset.adminPart ?? "");
    };
    if (typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(positions, {
      rootMargin: "-88px 0px -45% 0px",
    });
    parts.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, [ids]);
  if (options.length < 2) return null;
  const selected = options.some(([id]) => id === chosen)
    ? chosen
    : options.some(([id]) => id === active)
      ? active
      : options[0][0];
  function openPart(id: string) {
    const target = nav.current
      ?.closest("[data-admin-page]")
      ?.querySelector<HTMLElement>('[data-admin-part="' + id + '"]');
    if (!target) return;
    setActive(id);
    setChosen("");
    focusAdminPart(target);
  }
  return (
    <nav
      ref={nav}
      className={compact ? sections.navigation : css.jump}
      aria-label={label}
      onKeyDown={(e) => {
        if (
          e.nativeEvent.isComposing ||
          e.ctrlKey ||
          e.metaKey ||
          e.altKey ||
          e.shiftKey ||
          !(e.target instanceof HTMLButtonElement) ||
          !e.target.hasAttribute("data-section-link")
        )
          return;
        const links = Array.from(
          e.currentTarget.querySelectorAll<HTMLButtonElement>(
            "[data-section-link]",
          ),
        );
        const index = links.indexOf(e.target);
        const next =
          e.key === "Home"
            ? 0
            : e.key === "End"
              ? links.length - 1
              : e.key === "ArrowRight"
                ? (index + 1) % links.length
                : e.key === "ArrowLeft"
                  ? (index - 1 + links.length) % links.length
                  : -1;
        if (next !== -1) {
          e.preventDefault();
          links[next].focus();
        }
      }}
    >
      {compact && options.length > 3 && (
        <div className={sections.picker}>
          <select
            aria-label={label}
            value={selected}
            onChange={(e) => setChosen(e.target.value)}
          >
            {options.map(([id, caption]) => (
              <option key={id} value={id}>
                {caption}
              </option>
            ))}
          </select>
          <button type="button" onClick={() => openPart(selected)}>
            前往
          </button>
        </div>
      )}
      {options.map(([id, caption]) => (
        <button
          type="button"
          key={id}
          data-section-link={id}
          aria-current={
            id === (active || options[0][0]) ? "location" : undefined
          }
          onClick={() => openPart(id)}
        >
          {caption}
        </button>
      ))}
    </nav>
  );
}

export function AdminPanel({
  part,
  title,
  description,
  focusOnMount = false,
  children,
}: {
  part: string;
  title: string;
  description?: string;
  focusOnMount?: boolean;
  children: ReactNode;
}) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (focusOnMount) focusAdminPart(container.current);
  }, [focusOnMount]);
  return (
    <div
      ref={container}
      role="group"
      aria-label={title}
      tabIndex={-1}
      data-admin-part={part}
      className={css.part}
    >
      <Panel title={title} description={description}>
        {children}
      </Panel>
    </div>
  );
}

export function AdminEmpty({
  title,
  children,
  icon = "folder",
}: {
  icon?: CommercialIconName;
  title: string;
  children: ReactNode;
}) {
  return (
    <div className={sections.empty}>
      <CommercialIcon name={icon} size={20} />
      <p>{title}</p>
      <span>{children}</span>
    </div>
  );
}

/** Show a distinct first-read state. The panel's own refresh control retries
 * the read; failed writes still use the existing action notice. */
export function AdminReadState({
  subject,
  error,
}: {
  subject: string;
  error?: string;
}) {
  return (
    <div
      className={sections.read}
      role={error ? "alert" : "status"}
      data-failed={!!error}
    >
      <CommercialIcon name={error ? "warning" : "clock"} size={18} />
      <div>
        <strong>
          {error ? subject + "读取失败" : "正在读取" + subject + "…"}
        </strong>
        {error && <p>{error}</p>}
      </div>
    </div>
  );
}
