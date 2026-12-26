"use client";

import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  CommercialApiError,
  type CommercialMe,
  type CommercialSpace,
} from "@/lib/api/commercial";
import { businessApi, type Opportunity } from "@/lib/api/commercial-business";
import { useWorkspaceNavigation, useReturnState } from "./workspace-navigation";
import {
  type TeamPanelProps,
  type Language,
  stageName,
  failureText,
} from "./r21-shared";
import { CommercialIcon } from "./icons";
import { PeoplePanel, OrganizationPanel } from "./r21-people";
import { PromisesPanel } from "./r21-promises";
import { ChannelsPanel } from "./r21-channels";
import { Intake, OpportunityWork, SourceReview, Transfer } from "./r21-work";
import { DailyQueue } from "./r22-daily";
import { PracticePanel } from "./r22-practice";
import { BidsPanel } from "./r22-bids";
import { DealsPanel } from "./r22-deals";
import { ServicePanel } from "./r22-service";
import { LearningPanel } from "./r21-learning";

interface Props extends Omit<
  TeamPanelProps,
  "space" | "opportunity" | "persona" | "userId"
> {
  me: CommercialMe;
  space?: CommercialSpace;
  busy: boolean;
  blocked: boolean;
  initialProject?: string;
  onLanguage: (lang: Language) => void;
  onExit: () => void;
  onSwitch: (id: string) => void;
  onRefresh: () => void;
  onLogout: () => void;
}
const sections = [
  ["work", "跟进", "Overview"],
  ["dealroom", "客户推进", "Deal plan"],
  ["source", "依据与资格", "Evidence & bids"],
  ["bidroom", "投标核对", "Bid review"],
  ["people", "售前与分工", "Staffing"],
  ["terms", "会签与履约", "Reviews & delivery"],
  ["fulfilment", "验收与服务", "Acceptance & service"],
  ["channels", "地区与伙伴", "Markets & partners"],
  ["practice", "岗位带教", "Coaching"],
  ["learning", "经验复盘", "Lessons"],
  ["handoff", "交接单", "Handoff"],
] as const;

export function TeamDesk(p: Props) {
  const { lang, space, me, token } = p,
    en = lang === "en";
  const { modern, route, go, canLeave } = useWorkspaceNavigation();
  const [manual, setManual] = useState({ id: p.initialProject, tool: "work" });
  const id = modern ? route.opportunityId : manual.id;
  const tool = (modern ? route.tool : manual.tool) ?? "work";
  const [search, find] = useReturnState("team-search", "");
  const [personal, mine] = useReturnState("team-mine", false);
  const [data, setData] = useState<{ rows: Opportunity[]; error?: number }>();
  const [refresh, increment] = useState(0);
  const [hidden, hide] = useState(false);
  const sid = space?.space_id;
  const [zone, setZone] = useState<"Asia/Singapore" | "Europe/London">(
    "Asia/Singapore",
  );
  const [expanded, expand] = useState(false);
  const content = useRef<HTMLElement>(null);
  const focus = () =>
    requestAnimationFrame(() =>
      content.current?.focus({ preventScroll: true }),
    );
  const sectionIndex = sections.findIndex(([name]) => name === tool);
  const request = useCallback(
    (oid?: string, next = "work") => {
      if (modern) {
        if (go({ tab: "collaboration", opportunityId: oid, tool: next }))
          focus();
      } else if (canLeave()) {
        setManual({ id: oid, tool: next });
        focus();
      }
    },
    [modern, go, canLeave],
  );
  const { onExpired } = p;
  useEffect(() => {
    if (!sid || p.blocked) return;
    let live = true,
      seq = 0;
    function read() {
      const stamp = ++seq;
      if (document.hidden) {
        hide(true);
        return;
      }
      businessApi
        .opportunities(token, sid!)
        .then((rows) => {
          if (!live || stamp !== seq) return;
          setData({ rows: rows.filter((r) => r.space_id === sid) });
          hide(false);
        })
        .catch((err) => {
          if (!live || stamp !== seq) return;
          if (err instanceof CommercialApiError && err.status === 401) {
            onExpired();
            return;
          }
          setData({
            rows: [],
            error: err instanceof CommercialApiError ? err.status : 500,
          });
          hide(false);
        });
    }
    read();
    document.addEventListener("visibilitychange", read);
    return () => {
      live = false;
      document.removeEventListener("visibilitychange", read);
    };
  }, [token, sid, p.blocked, onExpired, refresh]);
  const valid = space && !p.blocked;
  const rows = data?.rows ?? [];
  const current = rows.find((x) => x.id === id);
  const context = valid
    ? {
        token,
        lang,
        space,
        userId: me.user_id,
        persona: me.persona,
        onExpired,
        onForbidden: p.onForbidden,
      }
    : null;
  const props =
    context && current ? { ...context, opportunity: current } : null;
  const filtered = rows.filter(
    (r) =>
      (!personal || r.owner_id === me.user_id) &&
      search
        .trim()
        .normalize("NFKC")
        .toLowerCase()
        .split(/\s+/)
        .every((term) =>
          [
            r.title,
            r.queue_context?.account_name,
            r.queue_context?.package_number,
            r.next_action,
            stageName(r.stage, lang),
          ]
            .join(" ")
            .normalize("NFKC")
            .toLowerCase()
            .includes(term),
        ),
  );
  const administrative =
    tool === "organization" || tool === "intake" || tool === "priorities";
  const refreshList = () => increment((n) => n + 1);
  const saved = (r: Opportunity) => {
    if (r.space_id !== sid) return;
    setData((old) => ({
      rows: [r, ...(old?.rows ?? []).filter((item) => item.id !== r.id)],
    }));
    if (!id || r.id !== id) request(r.id);
  };
  return (
    <div data-r21="" lang={lang} className="r21-root">
      <a className="r21-jump" href="#collaboration-main">
        {en ? "Skip to project" : "跳到项目"}
      </a>
      <header className="r21-header">
        <button type="button" className="r21-brand" onClick={() => request()}>
          <Image src="/icon.svg" width={27} height={27} alt="" unoptimized />
          Anti-FOMO
        </button>
        <select
          aria-label={en ? "Workspace" : "工作空间"}
          value={sid ?? ""}
          disabled={p.blocked || p.busy}
          onChange={(e) => p.onSwitch(e.target.value)}
        >
          {me.spaces.map((s) => (
            <option key={s.space_id} value={s.space_id}>
              {s.name}
            </option>
          ))}
        </select>
        <div className="r21-spacer" />
        <button type="button" onClick={() => p.onLanguage(en ? "zh" : "en")}>
          {en ? "简体中文" : "English"}
        </button>
        {valid && (
          <button type="button" onClick={p.onExit}>
            {en ? "Chinese workspace" : "返回工作台"}
          </button>
        )}
        <button type="button" disabled={p.busy} onClick={p.onRefresh}>
          {en ? "Refresh access" : "刷新权限"}
        </button>
        <button type="button" onClick={p.onLogout}>
          {en ? "Sign out" : "退出"}
        </button>
      </header>
      {!context ? (
        <div className="r21-empty" role="alert">
          {en
            ? "No access. Refresh your permissions or sign out."
            : "当前空间不可用，请刷新权限或退出。"}
        </div>
      ) : (
        <div
          className="r21-body"
          style={{ visibility: hidden ? "hidden" : "visible" }}
        >
          {(current || administrative) && (
            <button
              className="r21-mobile"
              aria-expanded={expanded}
              aria-controls="r21-queue"
              onClick={() => expand(!expanded)}
            >
              {expanded
                ? en
                  ? "Close list"
                  : "收起列表"
                : en
                  ? "Switch project"
                  : "切换项目"}{" "}
              · {rows.length}
            </button>
          )}
          <aside
            id="r21-queue"
            className={
              "r21-rail" +
              (!expanded && (current || administrative) ? " collapsed" : "")
            }
            onClickCapture={(event) => {
              if (
                (event.target as HTMLElement).closest(
                  "nav button,.r21-rail > button",
                )
              )
                expand(false);
            }}
          >
            <div className="r21-line">
              <h2>{en ? "Opportunities" : "商机队列"}</h2>
              <button
                aria-label={en ? "Reload list" : "刷新列表"}
                type="button"
                onClick={() => {
                  if (canLeave()) {
                    setData(undefined);
                    refreshList();
                  }
                }}
              >
                {en ? "Reload" : "刷新"}
              </button>
            </div>
            <button
              aria-current={tool === "priorities" ? "page" : undefined}
              onClick={() => request(undefined, "priorities")}
            >
              <CommercialIcon name="board" size={16} />
              {en ? "My worklist" : "我的待办"}
            </button>
            <input
              type="search"
              aria-label={en ? "Find an opportunity" : "搜索商机"}
              placeholder={
                en ? "Account, project or next step" : "客户、项目或下一步"
              }
              value={search}
              onChange={(e) => find(e.target.value)}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing) return;
                if (e.key === "Escape") find("");
                if (e.key === "Enter" && filtered.length === 1) {
                  expand(false);
                  request(filtered[0].id);
                }
              }}
            />
            <div className="r21-line">
              <button
                type="button"
                aria-pressed={personal}
                onClick={() => mine(!personal)}
              >
                {en ? "Assigned to me" : "由我负责"}
              </button>
              <span className="r21-muted">
                {filtered.length} / {rows.length}
              </span>
            </div>
            {context.space.role !== "viewer" && (
              <button
                className="primary"
                onClick={() => request(undefined, "intake")}
              >
                {en ? "+ New opportunity" : "＋ 新建商机"}
              </button>
            )}
            <nav aria-label={en ? "Project list" : "项目列表"}>
              {filtered.map((o) => (
                <button
                  key={o.id}
                  aria-current={o.id === id ? "page" : undefined}
                  onClick={() => request(o.id)}
                >
                  <b>{o.title}</b>
                  <span>
                    {stageName(o.stage, lang)} ·{" "}
                    {o.deadline
                      ? new Intl.DateTimeFormat(en ? "en-GB" : "zh-CN", {
                          timeZone: zone,
                          month: "short",
                          day: "numeric",
                          year: "numeric",
                        }).format(new Date(o.deadline))
                      : en
                        ? "No date"
                        : "日期待核"}
                  </span>
                </button>
              ))}
            </nav>
            {data && !data.error && !filtered.length && (
              <p className="r21-muted">
                {en ? "No matching projects" : "没有匹配项目"}
              </p>
            )}
            <button
              aria-current={tool === "organization" ? "page" : undefined}
              onClick={() => request(undefined, "organization")}
            >
              <CommercialIcon name="people" size={16} />
              {en ? "Organisation & roles" : "组织与岗位"}
            </button>
          </aside>
          <main ref={content} id="collaboration-main" tabIndex={-1}>
            <div className="r21-line r21-topline">
              <span>
                {en ? "Project desk" : "项目协同"}
                {current ? "　/　" + stageName(current.stage, lang) : ""}
              </span>
              <select
                aria-label={en ? "Display time zone" : "显示时区"}
                value={zone}
                onChange={(e) => setZone(e.target.value as typeof zone)}
              >
                {["Asia/Singapore", "Europe/London"].map((z) => (
                  <option key={z}>{z}</option>
                ))}
              </select>
            </div>
            <h1>
              {tool === "priorities"
                ? en
                  ? "My worklist"
                  : "我的待办"
                : tool === "organization"
                  ? en
                    ? "Organisation & roles"
                    : "组织与岗位"
                  : tool === "intake"
                    ? en
                      ? "New opportunity"
                      : "新建商机"
                    : (current?.title ?? (en ? "Project desk" : "项目协同"))}
            </h1>
            {current && !administrative && (
              <div className="r22-switch">
                <nav
                  className="r21-nav"
                  aria-label={en ? "Project tools" : "项目协同工具"}
                >
                  {sections.map(([key, cn, us]) => (
                    <button
                      key={key}
                      type="button"
                      aria-current={tool === key ? "page" : undefined}
                      onClick={() => request(current.id, key)}
                    >
                      {en ? us : cn}
                    </button>
                  ))}
                </nav>
                <div className="r22-picker">
                  <button
                    type="button"
                    aria-label={en ? "Previous workflow" : "上一流程"}
                    disabled={sectionIndex <= 0}
                    onClick={() =>
                      request(current.id, sections[sectionIndex - 1][0])
                    }
                  >
                    ←
                  </button>
                  <select
                    aria-label={en ? "Jump to workflow" : "切换流程"}
                    value={tool}
                    onChange={(e) => request(current.id, e.target.value)}
                  >
                    {sections.map(([key, cn, us]) => (
                      <option key={key} value={key}>
                        {en ? us : cn}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    aria-label={en ? "Next workflow" : "下一流程"}
                    disabled={sectionIndex >= sections.length - 1}
                    onClick={() =>
                      request(current.id, sections[sectionIndex + 1][0])
                    }
                  >
                    →
                  </button>
                </div>
              </div>
            )}
            <div
              className="r21-page"
              key={[me.user_id, sid, id, tool].join("/")}
            >
              {tool === "organization" ? (
                <OrganizationPanel {...context} />
              ) : tool === "intake" ? (
                <Intake {...context} saved={saved} />
              ) : !data ? (
                <p role="status">{en ? "Loading…" : "读取中…"}</p>
              ) : data.error ? (
                <p role="alert">{failureText(lang, data.error)}</p>
              ) : tool === "priorities" ? (
                <DailyQueue
                  {...context}
                  projects={filtered}
                  open={request}
                  zone={zone}
                />
              ) : !props ? (
                <section className="r21-empty">
                  <h2>
                    {id
                      ? en
                        ? "Project no longer available"
                        : "当前项目已不可读"
                      : en
                        ? "Choose an opportunity"
                        : "选择要跟进的商机"}
                  </h2>
                  <p>
                    {en
                      ? "Review source evidence, assign responsibilities and check commitments before delivery."
                      : "从项目原文开始，安排岗位分工，核对承诺与交付结果。"}
                  </p>
                  {filtered.slice(0, 4).map((r) => (
                    <button key={r.id} onClick={() => request(r.id)}>
                      <strong>{r.title}</strong>
                      {r.next_action}
                    </button>
                  ))}
                </section>
              ) : tool === "practice" ? (
                <PracticePanel
                  {...props}
                  zone={zone}
                  next={(next) => request(id, next)}
                />
              ) : tool === "dealroom" ? (
                <DealsPanel {...props} />
              ) : tool === "bidroom" ? (
                <BidsPanel {...props} />
              ) : tool === "fulfilment" ? (
                <ServicePanel {...props} />
              ) : tool === "people" ? (
                <PeoplePanel {...props} />
              ) : tool === "terms" ? (
                <PromisesPanel {...props} />
              ) : tool === "channels" ? (
                <ChannelsPanel {...props} />
              ) : tool === "learning" ? (
                <LearningPanel {...props} />
              ) : tool === "source" ? (
                <SourceReview {...props} saved={saved} />
              ) : tool === "handoff" ? (
                <Transfer {...props} zone={zone} />
              ) : (
                <OpportunityWork
                  {...props}
                  zone={zone}
                  saved={saved}
                  next={(next) => request(id, next)}
                />
              )}
            </div>
          </main>
        </div>
      )}
    </div>
  );
}
