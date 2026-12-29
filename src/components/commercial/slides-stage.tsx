"use client";

// The fixed stage, resize fitting and keyboard navigation are adapted from
// zarazhangrui/frontend-slides (MIT, copyright 2025 Zara Zhang).
// See docs/slide-studio/licenses/Frontend-Slides.txt.
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { SlidePreview } from "./slides-editor";
import type { SlideDeck, SlideTransition } from "./slides-types";
import styles from "./slides-stage.module.css";

type Props = {
  deck: SlideDeck;
  start: number;
  lang: "zh" | "en";
  onExit: (at: number) => void;
  onEffect: (at: number, effect: SlideTransition | undefined) => void;
};
export function SlidesStage({ deck, start, lang, onExit, onEffect }: Props) {
  const shell = useRef<HTMLDialogElement>(null),
    frame = useRef<HTMLDivElement>(null),
    stage = useRef<HTMLDivElement>(null);
  const swipe = useRef<{ x: number; y: number } | null>(null);
  const [index, setIndex] = useState(start),
    [notes, setNotes] = useState(false);
  const [clock, setClock] = useState(0),
    [running, tick] = useState(false);
  const page = deck.slides[index],
    n = deck.slides.length;
  const t = (zh: string, en: string) => (lang === "zh" ? zh : en);
  const pad = (n: number) => String(n).padStart(2, "0");
  useEffect(() => {
    const d = shell.current!,
      view = frame.current!,
      canvas = stage.current!;
    const fit = () => {
      const scale = Math.min(view.clientWidth / 1920, view.clientHeight / 1080);
      if (scale > 0) canvas.style.transform = "scale(" + scale + ")";
    };
    if (d.showModal) d.showModal();
    else d.setAttribute("open", "");
    fit();
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(fit);
    observer?.observe(view);
    window.addEventListener("resize", fit);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", fit);
      if (d.close) d.close();
      else d.removeAttribute("open");
    };
  }, []);
  useEffect(() => {
    if (!running) return;
    const initial = Date.now();
    let last = 0;
    const id = window.setInterval(() => {
      const current = Math.floor((Date.now() - initial) / 1000);
      const delta = current - last;
      if (delta > 0) {
        last = current;
        setClock((c) => c + delta);
      }
    }, 250);
    return () => window.clearInterval(id);
  }, [running]);
  function go(at: number) {
    setIndex(Math.max(0, Math.min(n - 1, at)));
  }
  function handle(e: KeyboardEvent<HTMLDialogElement>) {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      onExit(index);
      return;
    }
    if (
      e.altKey ||
      e.metaKey ||
      e.ctrlKey ||
      e.target instanceof HTMLSelectElement
    )
      return;
    switch (e.key) {
      case "Home":
        go(0);
        break;
      case "End":
        go(n - 1);
        break;
      case "PageUp":
      case "ArrowLeft":
        go(index - 1);
        break;
      case "PageDown":
      case "ArrowRight":
        go(index + 1);
        break;
      default:
        return;
    }
    e.preventDefault();
    e.stopPropagation();
  }
  return (
    <dialog
      className={styles.dialog}
      ref={shell}
      aria-label={t("试讲预览", "Rehearsal")}
      onCancel={(e) => {
        e.preventDefault();
        onExit(index);
      }}
      onKeyDown={handle}
    >
      <header>
        <strong>{t("试讲", "Rehearse")}</strong>
        <span className={styles.deckTitle}>{deck.title}</span>
        <button
          type="button"
          aria-pressed={running}
          onClick={() => tick(!running)}
        >
          <span className={styles.timer}>
            {pad(Math.floor(clock / 60))}:{pad(clock % 60)}
          </span>{" "}
          {running ? t("暂停", "Pause") : t("计时", "Time")}
        </button>
        <button
          type="button"
          onClick={() => setNotes(!notes)}
          aria-pressed={notes}
        >
          {t("讲稿", "Notes")}
        </button>
        <button
          type="button"
          className={styles.exit}
          onClick={() => onExit(index)}
        >
          {t("回到编辑", "Edit slide")}
        </button>
      </header>
      <div
        className={styles.view}
        ref={frame}
        onTouchStart={(e) => {
          const p = e.touches[0];
          swipe.current =
            e.touches.length === 1 ? { x: p.clientX, y: p.clientY } : null;
        }}
        onTouchCancel={() => {
          swipe.current = null;
        }}
        onTouchEnd={(e) => {
          const p = e.changedTouches[0],
            a = swipe.current;
          swipe.current = null;
          if (
            a &&
            p &&
            Math.abs(p.clientX - a.x) >
              Math.max(45, Math.abs(p.clientY - a.y) * 1.5)
          )
            go(index + (p.clientX < a.x ? 1 : -1));
        }}
      >
        <div ref={stage} className={styles.stage}>
          <div
            key={index + "-" + (page.transition ?? "off")}
            className={styles.page}
            data-effect={page.transition}
          >
            <SlidePreview
              slide={page}
              index={index}
              total={n}
              theme={deck.theme}
              brand={deck.brand}
              lang={lang}
            />
          </div>
        </div>
      </div>
      {notes && (
        <div
          tabIndex={0}
          role="region"
          aria-label={t("演讲备注", "Speaker notes")}
          className={styles.notes}
          key={index}
        >
          <b>
            {t(
              "仅试讲时查看，投屏前请关闭",
              "Visible here. Hide before screen sharing.",
            )}
          </b>
          <p>{page.notes || t("本页没有讲稿。", "No notes for this slide.")}</p>
        </div>
      )}
      <footer>
        <div>
          <button type="button" disabled={!index} onClick={() => go(index - 1)}>
            {t("上一页", "Previous")}
          </button>
          <span aria-live="polite" aria-atomic="true">
            {pad(index + 1)} / {pad(n)}
          </span>
          <button
            type="button"
            disabled={index === n - 1}
            onClick={() => go(index + 1)}
          >
            {t("下一页", "Next")}
          </button>
        </div>
        <label>
          {page.locked ? t("已锁定", "Locked") : t("本页转场", "Transition")}
          <select
            disabled={page.locked}
            value={page.transition ?? ""}
            aria-label={t("本页转场", "Transition")}
            onChange={(e) =>
              onEffect(
                index,
                (e.target.value || undefined) as SlideTransition | undefined,
              )
            }
          >
            <option value="">{t("无", "None")}</option>
            <option value="fade">{t("淡入", "Fade")}</option>
            <option value="push">{t("推进", "Push")}</option>
            <option value="wipe">{t("擦除", "Wipe")}</option>
          </select>
        </label>
      </footer>
    </dialog>
  );
}
