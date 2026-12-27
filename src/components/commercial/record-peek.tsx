"use client";

import { useEffect, useId, useRef } from "react";
import type { Opportunity } from "@/lib/api/commercial-business";
import { stageLabels } from "./business-shared";
import { CommercialIcon } from "./icons";
import styles from "./record-list.module.css";

const date = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  dateStyle: "medium",
  timeStyle: "short",
  hourCycle: "h23",
});
function When({ at }: { at?: string | null }) {
  return at && Number.isFinite(Date.parse(at)) ? (
    <time dateTime={at}>{date.format(new Date(at))}</time>
  ) : (
    <>时间待核</>
  );
}

type Props = {
  account: (o: Opportunity) => string;
  owner: (id: string) => string;
  list: Opportunity[];
  index: number;
  pick: (id: string) => void;
  close: (opening: boolean) => void;
  open: (id: string) => void;
  collaborate?: (id: string) => void;
};

// A read-only view of records in the current, authorized list. No extra detail cache.
export function RecordPeek({
  account,
  owner,
  list,
  index,
  pick,
  close,
  open,
  collaborate,
}: Props) {
  const row = list[index],
    name = useId();
  const panel = useRef<HTMLDialogElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const shift = (step: number) => {
    if (list[index + step]) pick(list[index + step].id);
  };
  useEffect(() => {
    const node = panel.current!;
    if (typeof node.showModal === "function") node.showModal();
    else node.setAttribute("open", "");
    node
      .querySelector<HTMLButtonElement>("header > button")
      ?.focus({ preventScroll: true });
    return () => {
      if (node.open) node.close?.();
    };
  }, []);
  useEffect(() => {
    if (body.current) body.current.scrollTop = 0;
  }, [row.id]);
  const events = [...(row.stage_events || [])].sort(
    (a, b) => Date.parse(b.created_at) - Date.parse(a.created_at),
  );
  const leave = (action?: (id: string) => void) => {
    // Native dialogs make the background inert. Release it before moving
    // focus back to the last viewed record, including after arrow navigation.
    if (panel.current?.open) panel.current.close?.();
    close(!!action);
    action?.(row.id);
  };
  return (
    <dialog
      ref={panel}
      className={styles.sheet}
      aria-labelledby={name}
      aria-keyshortcuts="ArrowLeft ArrowRight Escape"
      onCancel={(e) => {
        e.preventDefault();
        leave();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) leave();
      }}
      onKeyDown={(e) => {
        if (
          e.ctrlKey ||
          e.metaKey ||
          e.altKey ||
          e.shiftKey ||
          e.nativeEvent.isComposing
        )
          return;
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          leave();
        }
        if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
          e.preventDefault();
          shift(e.key === "ArrowLeft" ? -1 : 1);
        }
      }}
    >
      <div className={styles.sheetContents}>
        <header>
          <strong className={styles.peekTitle}>
            <CommercialIcon name="business" size={19} />
            商机速览
          </strong>
          <span
            className={styles.counter}
            aria-live="polite"
            aria-atomic="true"
          >
            {index + 1} / {list.length}
          </span>
          <div className={styles.pager}>
            <button
              type="button"
              aria-label="上一条商机"
              title="上一条（←）"
              aria-disabled={!index}
              onClick={() => shift(-1)}
            >
              <CommercialIcon name="chevron" size={18} />
            </button>
            <button
              type="button"
              aria-label="下一条商机"
              title="下一条（→）"
              aria-disabled={index === list.length - 1}
              onClick={() => shift(1)}
            >
              <CommercialIcon name="chevron" size={18} />
            </button>
          </div>
          <button
            type="button"
            aria-label="关闭速览"
            title="关闭（Esc）"
            onClick={() => leave()}
          >
            <CommercialIcon name="close" size={18} />
          </button>
        </header>
        <div
          ref={body}
          className={styles.sheetBody}
          tabIndex={0}
          role="region"
          aria-label="商机摘要"
        >
          <span className={styles.tag} data-stage={row.stage}>
            {stageLabels[row.stage]}
          </span>
          <h2 aria-live="polite" id={name}>
            {row.title}
          </h2>
          <p>{account(row)}</p>
          <section>
            <h3>
              <CommercialIcon name="arrow" size={15} />
              下一步
            </h3>
            <p>{row.next_action || "待安排"}</p>
          </section>
          <dl>
            <dt>商机主责</dt>
            <dd>{owner(row.owner_id)}</dd>
            <dt>跟进时间</dt>
            <dd>
              <When at={row.deadline} /> {row.deadline && "· 北京"}
            </dd>
            {row.queue_context?.package_number && (
              <>
                <dt>包号</dt>
                <dd>{row.queue_context.package_number}</dd>
              </>
            )}
            <dt>档案版本</dt>
            <dd>{row.revision ? "第 " + row.revision + " 版" : "待核"}</dd>
          </dl>
          <h3>阶段记录</h3>
          {events.length ? (
            <ol>
              {events.map((event) => (
                <li key={event.id}>
                  <div>
                    <strong>
                      {Object.hasOwn(stageLabels, event.to_stage)
                        ? stageLabels[event.to_stage as Opportunity["stage"]]
                        : "阶段待核"}
                    </strong>{" "}
                    <When at={event.created_at} />
                  </div>
                  <p>{event.reason || "暂无变更说明"}</p>
                </li>
              ))}
            </ol>
          ) : (
            <p>当前列表没有可显示的变更记录。</p>
          )}
        </div>
        <footer>
          {collaborate && (
            <button type="button" onClick={() => leave(collaborate)}>
              进入协同
            </button>
          )}
          <button type="button" onClick={() => leave(open)}>
            打开完整档案 <CommercialIcon name="arrow" size={16} />
          </button>
        </footer>
      </div>
    </dialog>
  );
}
