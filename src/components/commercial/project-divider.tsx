"use client";

import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from "react";
import styles from "./project-divider.module.css";

// A presentation preference only. No workspace, project, user or draft identifiers.
const storageKey = "af.project-rail.width.v1";
const minimum = 232;
const limit = 448;
function preference() {
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (raw && /^\d{3}$/.test(raw) && +raw >= minimum && +raw <= limit)
      return +raw;
  } catch {
    /* Storage can be unavailable in private browsing. */
  }
  return null;
}

type Gesture = {
  id: number;
  x: number;
  y: number;
  width: number;
  moved: boolean;
};
export function ProjectDivider({
  en,
  collapsed,
  controls,
}: {
  en: boolean;
  collapsed: boolean;
  controls: string;
}) {
  const node = useRef<HTMLDivElement>(null);
  const grip = useRef<HTMLDivElement>(null);
  const choices = useRef<HTMLDivElement>(null);
  const drag = useRef<Gesture | null>(null);
  const [available, measure] = useState(0);
  const [saved, remember] = useState(preference);
  const [preview, resize] = useState<number | null>(null);
  const [menu, showMenu] = useState<number | null>(null);
  const hint = useId();

  // A narrower window constrains the rendered width, not the saved preference.
  const max = Math.max(
    minimum,
    Math.min(limit, Math.floor(available * 0.36), available - 548),
  );
  const clamp = (value: number) =>
    Math.min(max, Math.max(minimum, Math.round(value)));
  const normal = Math.min(304, Math.max(252, Math.round(available * 0.195)));
  const width = clamp(preview ?? saved ?? normal);
  const visible = !collapsed && available > 800;
  const value = en ? width + " pixels" : width + " 像素";
  const label = en ? "Opportunity list width" : "商机队列宽度";
  const instruction = en
    ? "Drag to resize or click to choose a width. Use left and right arrows, Home or End. Enter resets. Escape cancels a drag. Space opens width options."
    : "拖动调整，点击选择宽度。可用左右方向键、Home 和 End。回车复位，Esc 取消拖动，空格打开宽度选项。";

  const presets = [
    { label: en ? "Compact" : "紧凑", value: minimum },
    { label: en ? "Automatic" : "恢复自动宽度", value: null },
    { label: en ? "Wide" : "加宽", value: max },
  ];
  function cancel() {
    const current = drag.current;
    drag.current = null;
    if (current && grip.current?.hasPointerCapture?.(current.id))
      grip.current.releasePointerCapture(current.id);
    resize(null);
    showMenu(null);
  }
  useLayoutEffect(() => {
    const parent = node.current!.parentElement!;
    let last = 0;
    function update() {
      if (last === parent.clientWidth) return;
      last = parent.clientWidth;
      cancel();
      measure(last);
    }
    update();
    const observer =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(update) : null;
    observer?.observe(parent);
    window.addEventListener("resize", update);
    window.addEventListener("blur", cancel);
    document.addEventListener("visibilitychange", cancel);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", update);
      window.removeEventListener("blur", cancel);
      document.removeEventListener("visibilitychange", cancel);
    };
  }, [collapsed]);
  useLayoutEffect(() => {
    const parent = node.current!.parentElement!;
    if (visible) parent.style.setProperty("--project-rail-width", width + "px");
    return () => {
      parent.style.removeProperty("--project-rail-width");
    };
  }, [visible, width]);
  useEffect(() => {
    if (menu === null) return;
    function outside(e: Event) {
      if (!node.current?.contains(e.target as Node)) showMenu(null);
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
    };
  }, [menu]);

  function commit(next: number | null) {
    cancel();
    remember(next);
    try {
      if (next === null) window.localStorage.removeItem(storageKey);
      else window.localStorage.setItem(storageKey, String(next));
    } catch {
      /* Keep the selection in memory when storage is disabled. */
    }
    grip.current?.focus({ preventScroll: true });
  }

  function key(e: KeyboardEvent<HTMLDivElement>) {
    if (e.nativeEvent.isComposing || e.altKey || e.metaKey || e.ctrlKey) return;
    const edit = e.key === "Escape" && (!!drag.current || menu !== null);
    if (menu !== null && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
      const options = Array.from(
        choices.current?.querySelectorAll("button") ?? [],
      );
      if (!options.length) return;
      const current = options.indexOf(e.target as HTMLButtonElement);
      const next =
        current < 0 && e.key === "ArrowUp"
          ? options.length - 1
          : (current + (e.key === "ArrowUp" ? -1 : 1) + options.length) %
            options.length;
      options[next]?.focus();
      e.preventDefault();
      e.stopPropagation();
      return;
    }
    if (!edit && (drag.current || e.target !== grip.current)) return;
    const step = e.shiftKey ? 1 : 8;
    switch (e.key) {
      case "Escape":
        if (!edit) return;
        cancel();
        grip.current?.focus({ preventScroll: true });
        break;
      case "ArrowLeft":
        commit(clamp(width - step));
        break;
      case "ArrowRight":
        commit(clamp(width + step));
        break;
      case "Home":
        commit(minimum);
        break;
      case "End":
        commit(max);
        break;
      case "Enter":
        commit(null);
        break;
      case " ":
        showMenu(menu === null ? window.innerHeight / 2 : null);
        break;
      default:
        return;
    }
    e.preventDefault();
    e.stopPropagation();
  }
  function down(e: PointerEvent<HTMLDivElement>) {
    if (!visible || drag.current || e.button !== 0 || !e.isPrimary) return;
    e.preventDefault();
    e.currentTarget.focus({ preventScroll: true });
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      width,
      moved: false,
    };
  }
  function move(e: PointerEvent<HTMLDivElement>, finish = false) {
    const start = drag.current;
    if (!start || e.pointerId !== start.id) return;
    const delta = e.clientX - start.x;
    if (Math.abs(delta) >= 3) start.moved = true;
    const next = clamp(start.width + delta);
    if (!finish) {
      if (start.moved) {
        showMenu(null);
        resize(next);
      }
      return;
    }
    drag.current = null;
    if (start.moved) commit(next);
    else if (Math.abs(e.clientY - start.y) < 5)
      showMenu(menu === null ? e.clientY : null);
  }
  return (
    <div ref={node} className={styles.track} hidden={!visible} onKeyDown={key}>
      <div
        ref={grip}
        className={styles.grip}
        role="separator"
        tabIndex={0}
        aria-label={label}
        aria-orientation="vertical"
        aria-controls={controls}
        aria-valuemin={minimum}
        aria-valuemax={max}
        aria-valuenow={width}
        aria-valuetext={value}
        aria-describedby={hint}
        title={instruction}
        data-dragging={preview !== null || undefined}
        onPointerDown={down}
        onPointerMove={(e) => move(e)}
        onPointerUp={(e) => move(e, true)}
        onPointerCancel={(e) => {
          if (drag.current?.id === e.pointerId) cancel();
        }}
        onLostPointerCapture={(e) => {
          if (drag.current?.id === e.pointerId) cancel();
        }}
        onDoubleClick={() => commit(null)}
      >
        <span aria-hidden="true" className={styles.handle}>
          {menu === null && <span className={styles.badge}>{width} px</span>}
        </span>
      </div>
      <span hidden id={hint}>
        {instruction}
      </span>
      {menu !== null && (
        <div
          ref={choices}
          role="group"
          aria-label={label}
          className={styles.choices}
          style={{
            top:
              "clamp(min(110px,50dvh), " +
              menu +
              "px, max(calc(100dvh - 110px), 50dvh))",
          }}
        >
          <strong>
            {label} · {width} px
          </strong>
          {presets.map((option) => (
            <button
              key={option.label}
              type="button"
              onClick={() => commit(option.value)}
              aria-pressed={saved === option.value}
              aria-label={
                option.label + " · " + (option.value ?? normal) + " px"
              }
            >
              {option.label}
              <span aria-hidden="true">{option.value ?? normal} px</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
