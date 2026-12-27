"use client";

import { useEffect, useId, useRef } from "react";
import { CommercialIcon, type CommercialIconName } from "./icons";
import styles from "./workflow-directory.module.css";

const guide = {
  work: ["确认负责人和下一步", "Owner, deadline and next step"],
  dealroom: ["核对关键人、行动与预测", "Stakeholders, actions and forecast"],
  source: ["查原文及资格条件", "Source material and qualifications"],
  bidroom: ["逐条检查响应与证明", "Requirements and supporting proof"],
  people: ["安排售前与项目分工", "Availability and responsibilities"],
  terms: ["核对报价、会签与承诺", "Quote, approvals and commitments"],
  fulfilment: ["跟进验收、工单与续约", "Acceptance, tickets and renewal"],
  channels: ["核对地区与合作分工", "Regional and partner responsibilities"],
  practice: ["练习下一次客户沟通", "Practice a customer conversation"],
  learning: ["查看已复核的团队经验", "Reviewed team experience"],
  handoff: ["整理接手人需要的材料", "Prepare a project transfer"],
} as const;
const groups = [
  ["项目推进", "Pursuit", ["work", "dealroom", "source", "bidroom"]],
  ["资源与交付", "Delivery", ["people", "terms", "fulfilment", "channels"]],
  ["经验与交接", "Knowledge", ["practice", "learning", "handoff"]],
] as const;
type Tool = keyof typeof guide;
type Entry = readonly [Tool, string, string];
type Props = {
  items: readonly Entry[];
  icons: Record<Tool, CommercialIconName>;
  active: string;
  en: boolean;
  onChoose: (key: Tool) => void;
};

// The small-screen switcher remains a native select. The desktop directory
// adds task descriptions without putting another row of controls on every page.
export function WorkflowDirectory({
  items,
  icons,
  active,
  en,
  onChoose,
}: Props) {
  const title = useId();
  const box = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const lang = en ? 1 : 0;
  const dismiss = () => {
    box.current?.close();
    opener.current?.focus({ preventScroll: true });
  };
  useEffect(() => {
    const dialog = box.current;
    const query = window.matchMedia?.("(max-width: 800px)");
    const close = () => {
      if (!dialog?.open) return;
      dialog.close();
      dialog
        .closest("main")
        ?.querySelector<HTMLSelectElement>(".r22-picker select")
        ?.focus();
    };
    query?.addEventListener("change", close);
    return () => query?.removeEventListener("change", close);
  }, []);
  return (
    <>
      <button
        type="button"
        className={styles.launch}
        ref={opener}
        aria-label={en ? "Browse project tools" : "浏览全部流程"}
        aria-haspopup="dialog"
        onClick={() => {
          const dialog = box.current;
          if (!dialog || dialog.open) return;
          dialog.showModal();
          dialog
            .querySelector<HTMLButtonElement>('[aria-current="page"]')
            ?.focus();
        }}
      >
        <CommercialIcon name="directory" size={16} />
        {en ? "All tools" : "全部流程"}
      </button>
      <dialog
        ref={box}
        className={styles.directory}
        aria-labelledby={title}
        onCancel={(event) => {
          event.preventDefault();
          dismiss();
        }}
        onClick={(e) => {
          if (e.target === e.currentTarget) dismiss();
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
          if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            dismiss();
            return;
          }
          const buttons = Array.from(
            e.currentTarget.querySelectorAll<HTMLButtonElement>(
              "[data-choice]",
            ),
          );
          const index = buttons.indexOf(e.target as HTMLButtonElement);
          if (index === -1) return;
          const next = (
            {
              ArrowDown: index + 1,
              ArrowUp: index - 1,
              Home: 0,
              End: buttons.length - 1,
            } as Record<string, number>
          )[e.key];
          if (typeof next === "number") {
            e.preventDefault();
            buttons[(next + buttons.length) % buttons.length].focus();
          } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
            const columns = Array.from(
              e.currentTarget.querySelectorAll("section"),
            );
            const column = buttons[index].closest("section")!;
            const row = Array.from(column.querySelectorAll("button")).indexOf(
              buttons[index],
            );
            const to =
              columns[
                (columns.indexOf(column) +
                  (e.key === "ArrowLeft" ? -1 : 1) +
                  columns.length) %
                  columns.length
              ].querySelectorAll("button");
            e.preventDefault();
            to[Math.min(row, to.length - 1)]?.focus();
          }
        }}
      >
        <div className={styles.body}>
          <div className={styles.heading}>
            <h2 id={title}>{en ? "Project tools" : "项目流程"}</h2>
            <button
              type="button"
              aria-label={en ? "Close" : "关闭"}
              onClick={dismiss}
            >
              <CommercialIcon name="close" size={18} />
            </button>
          </div>
          <div className={styles.groups}>
            {groups.map(([cn, us, keys]) => (
              <section key={us}>
                <h3>{en ? us : cn}</h3>
                {keys.map((key) => {
                  const entry = items.find((item) => item[0] === key);
                  if (!entry) return null;
                  return (
                    <button
                      type="button"
                      data-choice={key}
                      key={key}
                      aria-current={active === key ? "page" : undefined}
                      onClick={() => {
                        box.current?.close();
                        if (key !== active) onChoose(key);
                        else opener.current?.focus();
                      }}
                    >
                      <span className={styles.symbol}>
                        <CommercialIcon name={icons[key]} size={20} />
                      </span>
                      <span>
                        <b>{entry[lang + 1]}</b>
                        <small>{guide[key][lang]}</small>
                      </span>
                      {active === key && (
                        <CommercialIcon name="check" size={16} />
                      )}
                    </button>
                  );
                })}
              </section>
            ))}
          </div>
          <footer>
            {en
              ? "Arrow keys to move · Enter to open · Esc to close"
              : "方向键移动　回车打开　Esc 关闭"}
          </footer>
        </div>
      </dialog>
    </>
  );
}
