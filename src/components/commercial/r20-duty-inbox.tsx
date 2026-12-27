"use client";

import { useEffect, useEffectEvent, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { CommercialIcon } from "./icons";
import type { AuthBoundary } from "./use-commercial-action";
import {
  useNavigationSession,
  useWorkspaceNavigation,
} from "./workspace-navigation";
import styles from "./r20-duty.module.css";

type Duty = {
  opportunity_id: string;
  title: string;
  revision: number;
  start: string;
  end: string;
  requester: string;
  kind: "named" | "mine" | "pool" | "escalated";
  expired: boolean;
  stale: boolean;
};
type Inbox = { items: Duty[]; more: boolean };
type Props = AuthBoundary & { token: string; spaceId: string; userId?: string };

export function readDutyInbox(
  token: string,
  spaceId: string,
  signal: AbortSignal,
  number = 1,
) {
  return commercialRequest<Inbox>(
    "/api/commercial/spaces/" +
      encodeURIComponent(spaceId) +
      "/pursuit-requests" +
      (number === 1 ? "" : "?page=" + number),
    token,
    { signal },
  );
}

export function R20DutyInbox(props: Props) {
  const { modern } = useWorkspaceNavigation();
  return modern && props.userId && props.spaceId && props.token ? (
    <LiveInbox
      key={[props.userId, props.spaceId, props.token].join("/")}
      {...props}
    />
  ) : null;
}

function LiveInbox({ spaceId, token, onExpired, onForbidden }: Props) {
  const [page, show] = useState<Inbox>();
  const [all, expand] = useState(false);
  const [number, setNumber] = useState(1);
  const [attempt, retry] = useState(0);
  const [unavailable, problem] = useState(false);
  const store = useNavigationSession();
  const { go } = useWorkspaceNavigation();
  const handle = useEffectEvent((e: unknown) => {
    if (e instanceof CommercialApiError && e.status === 401) onExpired();
    else if (e instanceof CommercialApiError && e.status === 403) {
      if (e.code !== "commercial_legacy_route_disabled") onForbidden();
    } else problem(true);
  });
  useEffect(() => {
    let current: AbortController | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    function clear() {
      current?.abort();
      clearTimeout(timer);
    }
    function hide() {
      clear();
      show(undefined);
      problem(false);
    }
    async function refresh() {
      hide();
      if (document.hidden) return;
      const controller = new AbortController();
      current = controller;
      try {
        const result = await readDutyInbox(
          token,
          spaceId,
          controller.signal,
          number,
        );
        if (controller.signal.aborted || document.hidden) return;
        if (!result || !Array.isArray(result.items)) return;
        if (!result.items.length && number > 1) {
          setNumber(1);
          return;
        }
        show(result);
        const delay = Math.min(
          120000,
          ...result.items
            .filter((r) => !r.expired)
            .map((r) =>
              Math.max(3000, Date.parse(r.start) - Date.now() + 1500),
            ),
        );
        timer = setTimeout(refresh, delay);
      } catch (error) {
        if (!controller.signal.aborted) handle(error);
      }
    }
    const load = () => void refresh();
    const kickoff = setTimeout(load, 0);
    document.addEventListener("visibilitychange", load);
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", load);
    return () => {
      clearTimeout(kickoff);
      clear();
      document.removeEventListener("visibilitychange", load);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", load);
    };
  }, [token, spaceId, attempt, number]);
  function turn(target: number) {
    show(undefined);
    expand(true);
    setNumber(target);
  }
  function open(row: Duty) {
    const previous = store.entry;
    if (row.kind === "escalated") {
      go({
        tab: "collaboration",
        opportunityId: row.opportunity_id,
        tool: "people",
      });
      return;
    }
    go({
      tab: "business",
      opportunityId: row.opportunity_id,
      section: "presales",
      tool: "meetings",
    });
    if (
      store.entry !== previous &&
      store.entry.route.opportunityId === row.opportunity_id
    )
      store.entry.values.set("r20-duty-focus", true);
  }
  if (unavailable)
    return (
      <div className={styles.failure}>
        售前值班暂不可用{" "}
        <button type="button" onClick={() => retry((n) => n + 1)}>
          重试
        </button>
      </div>
    );
  if (!page?.items.length) return null;
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const fmt = new Intl.DateTimeFormat("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  return (
    <section aria-label="售前值班" className={styles.inbox}>
      <header>
        <strong>
          <CommercialIcon name="people" size={16} />
          售前值班
        </strong>
        <span>
          {number > 1 || page.more ? "第 " + number + " 页 · " : ""}
          {page.items.length} 项 · {zone}
        </span>
        <button type="button" onClick={() => retry((n) => n + 1)}>
          刷新值班
        </button>
      </header>
      {(all ? page.items : page.items.slice(0, 3)).map((r) => (
        <button
          type="button"
          data-return-focus={"duty-" + r.opportunity_id}
          className={styles.item}
          key={r.opportunity_id}
          onClick={() => open(r)}
        >
          <span data-kind={r.expired || r.stale ? "warning" : r.kind}>
            {r.stale
              ? "待重核"
              : r.expired
                ? "待改期"
                : r.kind === "escalated"
                  ? "待协调"
                  : r.kind === "mine"
                    ? "我的申请"
                    : r.kind === "named"
                      ? "指定给我"
                      : "可认领"}
          </span>
          <span title={r.title}>{r.title}</span>
          <time dateTime={r.start}>
            {fmt.formatRange(new Date(r.start), new Date(r.end))}
          </time>
          <CommercialIcon name="chevron" size={16} />
        </button>
      ))}
      {(page.items.length > 3 || page.more || number > 1) && (
        <footer>
          {page.items.length > 3 && (
            <button
              type="button"
              aria-expanded={all}
              onClick={() => expand(!all)}
            >
              {all ? "收起" : "展开本页其余 " + (page.items.length - 3) + " 项"}
            </button>
          )}
          {number > 1 && (
            <button type="button" onClick={() => turn(number - 1)}>
              上一页
            </button>
          )}
          {page.more && (
            <button type="button" onClick={() => turn(number + 1)}>
              下一页
            </button>
          )}
        </footer>
      )}
    </section>
  );
}
