"use client";

import { proseLanguage } from "./r39-content";
import { keepEditingFieldVisible } from "./r43-viewport";

import { revealFocusedItem } from "./horizontal-focus";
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
import { CommercialIcon, type CommercialIconName } from "./icons";
import { Launcher } from "./r20-launcher";
import { preferLanguage, reviewLinks } from "./wave-links";
import { useFollowupRoster } from "./use-followup-session";
import { WorkflowDirectory } from "./workflow-directory";
import { RailToggle, WorkflowStrip } from "./workspace-controls";
import { ProjectDivider } from "./project-divider";
import divider from "./project-divider.module.css";
import { ProjectLayoutPicker, type ProjectLayout } from "./r46-project-layout";
import layoutStyles from "./r46-project-layout.module.css";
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

const symbols: Record<(typeof sections)[number][0], CommercialIconName> = {
  work: "board",
  dealroom: "network",
  source: "folder",
  bidroom: "review",
  people: "people",
  terms: "agreement",
  fulfilment: "ticket",
  channels: "globe",
  practice: "coaching",
  learning: "outcomes",
  handoff: "handoff",
};

export function TeamDesk(p: Props) {
  useEffect(keepEditingFieldVisible, []);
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
  const workspaceName = me.spaces.find((s) => s.space_id === sid)?.name;
  const [zone, setZone] = useState<"Asia/Singapore" | "Europe/London">(
    "Asia/Singapore",
  );
  const [accountOpen, setAccountOpen] = useState(false);
  const accountBar = useRef<HTMLDivElement>(null);
  const accountButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!accountOpen) return;
    function close(e: Event) {
      if (!accountBar.current?.contains(e.target as Node))
        setAccountOpen(false);
    }
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape" && !e.isComposing) {
        setAccountOpen(false);
        accountButton.current?.focus();
      }
    }
    document.addEventListener("pointerdown", close);
    document.addEventListener("focusin", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("focusin", close);
      document.removeEventListener("keydown", escape);
    };
  }, [accountOpen]);
  const [railCollapsed, toggleRail] = useState(false);
  const [layout, setLayout] = useState<ProjectLayout>("standard");
  const [expanded, expand] = useState(false);
  const projectSearch = useRef<HTMLInputElement>(null);
  const projectList = useRef<HTMLElement>(null);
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
  const reconcileDrafts = useFollowupRoster();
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
          const authorized = rows.filter((r) => r.space_id === sid);
          reconcileDrafts(authorized);
          setData({ rows: authorized });
          hide(false);
        })
        .catch((err) => {
          if (!live || stamp !== seq) return;
          if (err instanceof CommercialApiError && err.status === 401) {
            onExpired();
            return;
          }
          if (
            err instanceof CommercialApiError &&
            [403, 404, 410].includes(err.status)
          )
            reconcileDrafts([]);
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
  }, [token, sid, p.blocked, onExpired, refresh, reconcileDrafts]);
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
  // Temporarily free the full canvas without overwriting the user's queue
  // size or collapse setting. The project switcher must work even on errors.
  const activeLayout = current && !administrative ? layout : "standard";
  const narrow = railCollapsed || activeLayout !== "standard";
  // Reveal the selected project within the local rail without stealing focus.
  const selectedVisible = filtered.some((row) => row.id === id);
  useEffect(() => {
    const list = projectList.current;
    if (!list || !selectedVisible || narrow) return;
    const reveal = () => {
      const current = list.querySelector<HTMLElement>('[aria-current="page"]');
      if (!current || !list.clientHeight) return;
      const row = current.getBoundingClientRect(),
        clip = list.getBoundingClientRect();
      if (row.top < clip.top) list.scrollTop += row.top - clip.top;
      else if (row.bottom > clip.bottom)
        list.scrollTop += row.bottom - clip.bottom;
    };
    reveal();
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(reveal);
    observer?.observe(list);
    return () => observer?.disconnect();
  }, [id, selectedVisible, narrow, expanded, search, personal]);
  const reviews = modern && current && space && !administrative && !p.blocked
    ? reviewLinks(space, current.id, en) : [];
  const actions = [
    {
      key: "priorities",
      label: en ? "My worklist" : "我的待办",
      icon: "today",
      group: en ? "Desk" : "项目协同",
    },
    {
      key: "organization",
      label: en ? "Organisation & roles" : "组织与岗位",
      icon: "people",
      group: en ? "Desk" : "项目协同",
    },
    ...(current && !administrative
      ? sections.map(([key, cn, us]) => ({
          key,
          label: en ? us : cn,
          icon: symbols[key],
          group: en ? "This project" : "当前项目",
          keywords: cn + " " + us,
        }))
      : []),
    ...reviews,
    ...filtered.map((o) => ({
      key: "open/" + o.id,
      label: o.title,
      icon: "business" as const,
      group: stageName(o.stage, lang),
      keywords: [
        o.queue_context?.account_name,
        o.queue_context?.package_number,
      ].join(" "),
    })),
  ] satisfies {
    key: string;
    label: string;
    icon: CommercialIconName;
    group: string;
    keywords?: string;
  }[];
  const refreshList = () => increment((n) => n + 1);
  const saved = (r: Opportunity) => {
    if (r.space_id !== sid) return;
    setData((old) => ({
      rows: [r, ...(old?.rows ?? []).filter((item) => item.id !== r.id)],
    }));
    if (!id || r.id !== id) request(r.id);
  };
  return (
    <div
      data-r21=""
      data-narrow={narrow || undefined}
      lang={lang}
      className="r21-root"
    >
      <a className="r21-jump" href="#collaboration-main">
        {en ? "Skip to project" : "跳到项目"}
      </a>
      {current && !administrative && sections[sectionIndex] && (
        <a className="r21-jump" href="#active-workflow">
          {en ? "Skip to workflow" : "跳到当前流程"} · {sections[sectionIndex][en ? 2 : 1]}
        </a>
      )}
      <header className="r21-header">
        <button
          type="button"
          className="r21-brand"
          aria-label={en ? "Anti-FOMO · Projects" : "Anti-FOMO · 项目协同"}
          onClick={() => request()}
        >
          <Image src="/icon.svg" width={27} height={27} alt="" unoptimized />
          Anti-FOMO
        </button>
        {valid && (
          <RailToggle
            project
            en={en}
            narrow={narrow}
            onChange={() => {
              setLayout("standard");
              toggleRail(!narrow);
            }}
          />
        )}
        <select
          title={workspaceName}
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
        <span className="desk-space-label" aria-hidden="true">
          {workspaceName}
          <CommercialIcon
            name="chevron"
            size={13}
            style={{ transform: "rotate(90deg)" }}
          />
        </span>
        <div className="r21-spacer" />
        {valid && !hidden && (
          <Launcher
            en={en}
            project
            entries={actions}
            go={(key) => {
              if (key.startsWith("review/")) {
                const entry = reviews.find((item) => item.key === key);
                if (entry && go(entry.route)) preferLanguage(lang);
                return;
              }
              if (key.startsWith("open/")) {
                const target = key.slice(5);
                if (filtered.some((r) => r.id === target)) request(target);
              } else if (key === "priorities" || key === "organization")
                request(undefined, key);
              else if (current) request(current.id, key);
            }}
          />
        )}
        <button
          type="button"
          className="desk-language"
          lang={en ? "zh-Hans" : "en"}
          onClick={() => p.onLanguage(en ? "zh" : "en")}
        >
          <CommercialIcon name="globe" size={16} />
          {en ? "简体中文" : "English"}
        </button>
        <div className="r23-account" ref={accountBar}>
          <button
            className="r23-overflow"
            type="button"
            ref={accountButton}
            aria-controls="r23-account-items"
            aria-expanded={accountOpen}
            aria-label={en ? "Workspace actions" : "空间操作"}
            onClick={() => setAccountOpen((v) => !v)}
          >
            <CommercialIcon name="more" size={18} />
          </button>
          <div
            id="r23-account-items"
            data-open={accountOpen || undefined}
            onClick={() => setAccountOpen(false)}
          >
            {valid && (
              <button type="button" onClick={p.onExit}>
                <CommercialIcon name="home" size={16} />
                {en ? "Chinese workspace" : "返回工作台"}
              </button>
            )}
            <button type="button" disabled={p.busy} onClick={p.onRefresh}>
              <CommercialIcon name="refresh" size={15} />
              {en ? "Refresh access" : "刷新权限"}
            </button>
            <button type="button" onClick={p.onLogout}>
              <CommercialIcon name="logout" size={15} />
              {en ? "Sign out" : "退出"}
            </button>
          </div>
        </div>
      </header>
      {!context ? (
        <div className="r21-empty" role="alert">
          {en
            ? "No access. Refresh your permissions or sign out."
            : "当前空间不可用，请刷新权限或退出。"}
        </div>
      ) : (
        <div
          className={"r21-body " + divider.split}
          style={{ visibility: hidden ? "hidden" : "visible" }}
        >
          <ProjectDivider en={en} collapsed={narrow} controls="r21-queue" />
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
            <div className="r21-line r23-queue-heading">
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
                <CommercialIcon name="refresh" size={15} />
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
            <div className="r23-find">
              <CommercialIcon name="search" size={16} />
              <input
                ref={projectSearch}
                type="search"
                aria-label={en ? "Find an opportunity" : "搜索商机"}
                placeholder={
                  en ? "Account, project or next step" : "客户、项目或下一步"
                }
                value={search}
                onChange={(e) => find(e.target.value)}
                onKeyDown={(e) => {
                  if (
                    e.nativeEvent.isComposing ||
                    e.ctrlKey ||
                    e.metaKey ||
                    e.altKey ||
                    e.shiftKey
                  )
                    return;
                  if (
                    (e.key === "ArrowDown" || e.key === "ArrowUp") &&
                    filtered.length
                  ) {
                    e.preventDefault();
                    const buttons =
                      projectList.current?.querySelectorAll("button");
                    if (buttons)
                      buttons[
                        e.key === "ArrowDown" ? 0 : buttons.length - 1
                      ]?.focus();
                  }
                  if (e.key === "Escape" && search) {
                    e.preventDefault();
                    e.stopPropagation();
                    find("");
                  }
                  if (e.key === "Enter" && filtered.length === 1) {
                    e.preventDefault();
                    expand(false);
                    request(filtered[0].id);
                  }
                }}
              />
            </div>
            <div className="r21-line r23-filter">
              <button
                type="button"
                aria-pressed={personal}
                onClick={() => mine(!personal)}
              >
                <CommercialIcon
                  name={personal ? "check" : "people"}
                  size={16}
                />
                {en ? "Assigned to me" : "由我负责"}
              </button>
              {(search || personal) && (
                <button
                  type="button"
                  className="r23-clear"
                  onClick={() => {
                    find("");
                    mine(false);
                  }}
                >
                  {en ? "Clear" : "清除筛选"}
                </button>
              )}
              <span className="r21-muted" role="status">
                {filtered.length} / {rows.length}
              </span>
            </div>
            {context.space.role !== "viewer" && (
              <button
                className="primary"
                onClick={() => request(undefined, "intake")}
              >
                <CommercialIcon name="plus" size={16} />
                {en ? "New opportunity" : "新建商机"}
              </button>
            )}
            <nav
              ref={projectList}
              aria-label={en ? "Project list" : "项目列表"}
              onFocus={revealFocusedItem}
              onKeyDown={(e) => {
                if (
                  e.defaultPrevented ||
                  e.nativeEvent.isComposing ||
                  e.ctrlKey ||
                  e.metaKey ||
                  e.altKey ||
                  e.shiftKey
                )
                  return;
                const buttons = [...e.currentTarget.querySelectorAll("button")];
                const index = buttons.indexOf(e.target as HTMLButtonElement);
                if (index < 0) return;
                if (e.key === "Escape" || (e.key === "ArrowUp" && !index)) {
                  e.preventDefault();
                  e.stopPropagation();
                  projectSearch.current?.focus();
                  return;
                }
                const to = (
                  {
                    ArrowDown: index + 1,
                    ArrowUp: index - 1,
                    Home: 0,
                    End: buttons.length - 1,
                  } as Record<string, number>
                )[e.key];
                if (to === undefined) return;
                e.preventDefault();
                buttons[to]?.focus();
              }}
            >
              {filtered.map((o) => (
                <button
                  key={o.id}
                  aria-keyshortcuts="ArrowDown ArrowUp Home End Escape"
                  data-stage={o.stage}
                  data-return-focus={"team-" + o.id}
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
          <main
            ref={content}
            id="collaboration-main"
            tabIndex={-1}
            className={layoutStyles.canvas}
            data-project-layout={activeLayout}
          >
            <div className="r21-line r21-topline">
              <span className="r23-path">
                <CommercialIcon
                  name={
                    current && !administrative
                      ? symbols[sections[sectionIndex]?.[0] ?? "work"]
                      : tool === "priorities"
                        ? "today"
                        : tool === "organization"
                          ? "people"
                          : "business"
                  }
                  size={16}
                />
                {en ? "Project desk" : "项目协同"}
                {current && !administrative && (
                  <>
                    <CommercialIcon name="chevron" size={12} />
                    {current.queue_context?.account_name && (
                      <>
                        <span className="desk-client">
                          {current.queue_context.account_name}
                        </span>
                        <CommercialIcon name="chevron" size={12} />
                      </>
                    )}
                    <span className="r23-stage" data-stage={current.stage}>
                      {stageName(current.stage, lang)}
                    </span>
                  </>
                )}
              </span>
              <div className="r23-time">
                {!en && modern && current && !administrative && (
                  <button
                    type="button"
                    className="r23-archive"
                    onClick={() =>
                      go({
                        tab: "business",
                        opportunityId: current.id,
                        section: "overview",
                      })
                    }
                  >
                    <CommercialIcon name="folder" size={15} />
                    商机档案
                  </button>
                )}
                <select
                  title={zone}
                  aria-label={en ? "Display time zone" : "显示时区"}
                  value={zone}
                  onChange={(e) => setZone(e.target.value as typeof zone)}
                >
                  {["Asia/Singapore", "Europe/London"].map((z) => (
                    <option value={z} key={z} title={z}>
                      {z === "Asia/Singapore"
                        ? en
                          ? "Singapore"
                          : "新加坡"
                        : en
                          ? "London"
                          : "伦敦"}
                    </option>
                  ))}
                </select>
                {current && !administrative && (
                  <ProjectLayoutPicker
                    en={en}
                    value={activeLayout}
                    onChange={setLayout}
                  />
                )}
              </div>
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
                    : current?.title
                      ? <bdi lang={proseLanguage(current.title)}>{current.title}</bdi>
                      : (en ? "Project desk" : "项目协同")}
            </h1>
            {current && !administrative && (
              <div className="r22-switch">
                <WorkflowStrip
                  active={tool}
                  projectTitle={current.title}
                  en={en}
                  chooser={
                    <WorkflowDirectory
                      key={current.id}
                      items={sections}
                      icons={symbols}
                      en={en}
                      active={tool}
                      onChoose={(key) => request(current.id, key)}
                    />
                  }
                >
                  {sections.map(([key, cn, us]) => (
                    <button
                      key={key}
                      type="button"
                      data-divider={
                        key === "people" || key === "practice" || undefined
                      }
                      aria-current={tool === key ? "page" : undefined}
                      onClick={() => request(current.id, key)}
                    >
                      {en ? us : cn}
                    </button>
                  ))}
                </WorkflowStrip>
                <div className="r22-picker">
                  <button
                    type="button"
                    aria-label={en ? "Previous workflow" : "上一流程"}
                    title={sections[sectionIndex - 1]?.[en ? 2 : 1]}
                    disabled={sectionIndex <= 0}
                    onClick={() =>
                      request(current.id, sections[sectionIndex - 1][0])
                    }
                  >
                    <CommercialIcon
                      name="arrow"
                      size={16}
                      style={{ transform: "rotate(180deg)" }}
                    />
                  </button>
                  <div className="desk-mobile-switch">
                    <span aria-hidden="true">
                      {sections[sectionIndex]?.[en ? 2 : 1]}
                      <CommercialIcon
                        name="chevron"
                        size={16}
                        style={{ transform: "rotate(90deg)" }}
                      />
                    </span>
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
                  </div>
                  <button
                    type="button"
                    aria-label={en ? "Next workflow" : "下一流程"}
                    title={sections[sectionIndex + 1]?.[en ? 2 : 1]}
                    disabled={sectionIndex >= sections.length - 1}
                    onClick={() =>
                      request(current.id, sections[sectionIndex + 1][0])
                    }
                  >
                    <CommercialIcon name="arrow" size={16} />
                  </button>
                </div>
              </div>
            )}
            <div
              id="active-workflow"
              tabIndex={-1}
              role={current && !administrative ? "region" : undefined}
              aria-label={current && !administrative ? sections[sectionIndex]?.[en ? 2 : 1] + (en ? " workflow" : "流程") : undefined}
              data-workflow={tool}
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
                  {filtered.length === 0 && (search || personal) && (
                    <button
                      type="button"
                      onClick={() => {
                        find("");
                        mine(false);
                      }}
                    >
                      {en ? "Clear filters" : "清除筛选条件"}
                    </button>
                  )}
                  {filtered.slice(0, 4).map((r) => (
                    <button key={r.id} onClick={() => request(r.id)}>
                      <strong>{r.title}</strong>
                      <span>{r.next_action}</span>
                      <CommercialIcon name="arrow" size={16} />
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
