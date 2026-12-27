"use client";
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { revealItem } from "./horizontal-focus";
import { CommercialIcon } from "./icons";

export function RailToggle({
  narrow,
  onChange,
  en = false,
  project = false,
}: {
  narrow: boolean;
  onChange: () => void;
  en?: boolean;
  project?: boolean;
}) {
  const label = en
    ? narrow
      ? "Show sidebar"
      : "Hide sidebar"
    : narrow
      ? "展开侧栏"
      : "收起侧栏";
  return (
    <button
      type="button"
      className="r23-rail-toggle"
      title={label}
      aria-label={label}
      aria-controls={project ? "r21-queue" : "commercial-navigation"}
      aria-expanded={!narrow}
      onClick={onChange}
    >
      <CommercialIcon name={narrow ? "expand" : "collapse"} size={18} />
    </button>
  );
}

// Maintain a single reading line even with translated labels and zoom. Only the
// strip scrolls when a command opens an item outside the current viewport.
export function WorkflowStrip({
  children,
  chooser,
  active,
  projectTitle,
  en,
}: {
  children: ReactNode;
  chooser?: ReactNode;
  active: string;
  projectTitle?: string;
  en: boolean;
}) {
  const nav = useRef<HTMLElement>(null);
  const strip = useRef<HTMLDivElement>(null);
  const [pinned, setPinned] = useState(false);
  useEffect(() => {
    const target = strip.current?.closest("main")?.querySelector("h1");
    if (!target || typeof IntersectionObserver === "undefined") return;
    const watch = new IntersectionObserver(([entry]) =>
      setPinned(!entry.isIntersecting && entry.boundingClientRect.bottom <= 0),
    );
    watch.observe(target);
    return () => watch.disconnect();
  }, []);
  const [edges, setEdges] = useState({ left: false, right: false });
  useEffect(() => {
    const bar = nav.current!;
    const update = () => {
      const left = bar.scrollLeft > 2;
      const right = bar.scrollLeft + bar.clientWidth + 2 < bar.scrollWidth;
      setEdges((prev) =>
        prev.left === left && prev.right === right ? prev : { left, right },
      );
    };
    const reveal = () => {
      revealItem(
        bar,
        bar.querySelector("button:focus") ??
          bar.querySelector('[aria-current="page"]'),
        34,
      );
      update();
    };
    const observer =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(reveal) : null;
    observer?.observe(bar);
    bar.querySelectorAll("button").forEach((item) => observer?.observe(item));
    bar.addEventListener("scroll", update);
    const frame = requestAnimationFrame(reveal);
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
      bar.removeEventListener("scroll", update);
    };
  }, [en, active]);
  return (
    <div ref={strip} className="r23-strip" data-pinned={pinned || undefined}>
      {pinned && projectTitle && (
        <span className="desk-context" title={projectTitle}>
          {projectTitle}
        </span>
      )}
      <div className="r24-scroll">
        <nav
          ref={nav}
          className="r21-nav"
          aria-label={en ? "Project tools" : "项目协同工具"}
          onFocus={(e) => {
            if (e.target.matches("button:focus-visible"))
              revealItem(e.currentTarget, e.target, 34);
          }}
          onKeyDown={(e) => {
            if (
              e.altKey ||
              e.ctrlKey ||
              e.metaKey ||
              e.shiftKey ||
              e.nativeEvent.isComposing
            )
              return;
            const buttons = Array.from(
              e.currentTarget.querySelectorAll("button"),
            );
            const current = buttons.indexOf(e.target as HTMLButtonElement);
            if (current < 0) return;
            const i = (
              {
                ArrowRight: current + 1,
                ArrowLeft: current - 1,
                Home: 0,
                End: buttons.length - 1,
              } as Record<string, number>
            )[e.key];
            if (typeof i !== "number") return;
            e.preventDefault();
            const next = buttons[(i + buttons.length) % buttons.length];
            next.focus({ preventScroll: true });
            revealItem(e.currentTarget, next, 34);
          }}
        >
          {children}
        </nav>
        {(["left", "right"] as const).map(
          (dir) =>
            edges[dir] && (
              <button
                key={dir}
                type="button"
                className={"r23-more " + dir}
                aria-label={
                  dir === "left"
                    ? en
                      ? "Show earlier tools"
                      : "显示前面的工具"
                    : en
                      ? "Show more tools"
                      : "显示更多工具"
                }
                onClick={() => {
                  const bar = nav.current!;
                  bar.scrollLeft +=
                    bar.clientWidth * 0.72 * (dir === "left" ? -1 : 1);
                }}
              >
                <CommercialIcon name="chevron" size={15} />
              </button>
            ),
        )}
      </div>
      {chooser}
      {pinned && (
        <button
          type="button"
          className="desk-return"
          title={en ? "Back to project title" : "返回项目标题"}
          aria-label={en ? "Back to project title" : "返回项目标题"}
          onClick={() => {
            const main = strip.current?.closest("main");
            main?.focus({ preventScroll: true });
            window.scrollTo({ top: 0, behavior: "instant" });
          }}
        >
          <CommercialIcon
            name="arrow"
            size={16}
            style={{ transform: "rotate(-90deg)" }}
          />
        </button>
      )}
    </div>
  );
}
