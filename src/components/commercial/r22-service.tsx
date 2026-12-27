"use client";

import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { ContractPortfolio } from "./contract-portfolio";
import { failureText, type TeamPanelProps } from "./r21-shared";

import {
  useWorkspaceNavigation,
  useWorkspaceUnsaved,
} from "./workspace-navigation";
import {
  actions,
  changes,
  gates,
  hints,
  risks,
  states,
  urgency,
  type Action,
  type Board,
  type Case,
  type History,
} from "./r22-service-copy";
import { CommercialIcon } from "./icons";
import { AppIcon } from "@/components/ui/app-icon";
import styles from "./r22-service.module.css";

import { CaseFinder, Monitor } from "./r22-service-desk";
import {
  dateIssue,
  eventLabel,
  evidenceScopes,
  inScope,
  previousRound,
  stamp,
  type EvidenceScope,
} from "./r22-service-policy";

function local(i: number) {
  return (cn: string, en: string) => (i ? en : cn);
}

function Details({ e, i, item }: { e: History; i: number; item: Case }) {
  const t = local(i);
  return (
    <li>
      <strong>{actions[e.action][i]}</strong>
      {" · "}
      {e.by || t("原成员", "Former member")}
      <small>
        {stamp(e.at)}
        {previousRound(e, item) &&
          " · " +
            t(
              "往轮记录，请勿作为本轮凭据",
              "Prior round. Do not use for current acceptance",
            )}
        {e.action === "receipt" &&
          (!item.accepted ||
            item.history.find(
              (x) => x.action === "receipt" || x.action === "dispute",
            ) !== e) &&
          " · " + t("历史凭据", "Historical receipt")}
        {e.action === "value" &&
          (!item.accepted ||
            item.risk.includes("value") ||
            item.history.find((x) => x.action === "value") !== e) &&
          " · " + t("历史测量", "Historical measurement")}
        {!e.valid && " · " + t("岗位授权已失效", "Role no longer valid")}
      </small>
      <p>{e.note}</p>
      {e.risk && (
        <>
          <p>
            {t("风险", "Risk")} ·{" "}
            {
              {
                low: t("低", "Low"),
                medium: t("中", "Medium"),
                high: t("高", "High"),
              }[e.risk]
            }
          </p>
          <p>
            {stamp(e.start)} → {stamp(e.end)}
          </p>
          <p>
            {t("复测方法", "Retest")} · {e.test}
          </p>
          <p>
            {t("回退方法", "Rollback")} · {e.rollback_plan}
          </p>
        </>
      )}
      {e.reference && (
        <p>
          {e.reference} · {stamp(e.received_at)}
        </p>
      )}
      {e.countermeasure && (
        <p>
          {e.countermeasure} · {stamp(e.due)}
        </p>
      )}
      {e.metric && (
        <>
          <p>
            {e.metric} · {e.before} → {e.after} {e.unit} (
            {e.direction === "lower"
              ? t("越低越好", "Lower is better")
              : t("越高越好", "Higher is better")}
            )
          </p>
          <p>
            {t("按目标方向改善", "Improvement toward goal")} {e.improvement}{" "}
            {e.unit} ·{" "}
            {e.improvement_pct == null
              ? t("基线为零，不计算比例", "Zero baseline, no percentage")
              : e.improvement_pct + "%"}
          </p>
          <small>
            {stamp(e.start)} → {stamp(e.end)}
          </small>
        </>
      )}
    </li>
  );
}

function Extra({
  action,
  i,
  board,
}: {
  action: Action;
  i: number;
  board: Board;
}) {
  const t = local(i);
  const [id, pick] = useState(board.choices[0]?.item_id);
  const dt = (name: string, label: string) => (
    <label>
      {label} (UTC)
      <input type="datetime-local" step="1" required name={name} />
    </label>
  );
  if (action === "open")
    return (
      <>
        <label>
          {t("已接收的冻结交付项", "Accepted item in frozen scope")}
          <select
            name="item_id"
            required
            value={id}
            onChange={(e) => pick(e.target.value)}
          >
            {board.choices.map((item) => (
              <option key={item.item_id} value={item.item_id}>
                {item.title} · v{item.delivery_revision}
              </option>
            ))}
          </select>
        </label>
        <small>
          {t("交付验收条件", "Delivery criteria")} ·{" "}
          {board.choices.find((x) => x.item_id === id)?.criteria}
        </small>
        <label>
          {t("工单标题", "Case title")}
          <input name="title" required maxLength={120} />
        </label>
      </>
    );
  if (action === "plan")
    return (
      <>
        <label>
          {t("影响风险", "Risk level")}
          <select required name="risk" defaultValue="">
            <option value="" disabled>
              {t("选择风险", "Select risk")}
            </option>
            <option value="high">{t("高", "High")}</option>
            <option value="medium">{t("中", "Medium")}</option>
            <option value="low">{t("低", "Low")}</option>
          </select>
        </label>
        <div className={styles.grid}>
          {dt("start", t("窗口开始", "Window opens"))}
          {dt("end", t("窗口结束", "Window closes"))}
        </div>
        <label>
          {t("复测方法与通过条件", "Retest and pass condition")}
          <textarea name="test" required maxLength={600} />
        </label>
        <label>
          {t("回退条件与步骤", "Rollback trigger and steps")}
          <textarea name="rollback_plan" required maxLength={600} />
        </label>
      </>
    );
  if (action === "receipt" || action === "dispute")
    return (
      <>
        <label>
          {t("客户凭据编号", "Customer reference")}
          <input required name="reference" maxLength={120} />
        </label>
        {dt("received_at", t("收到时间", "Received"))}
      </>
    );
  if (action === "prevent")
    return (
      <>
        <label>
          {t("整改措施与验证方法", "Corrective action and validation")}
          <textarea name="countermeasure" required maxLength={600} />
        </label>
        {dt("due", t("完成期限", "Due"))}
      </>
    );
  if (action === "value")
    return (
      <>
        <div className={styles.grid}>
          <label>
            {t("指标", "Metric")}
            <input required name="metric" maxLength={120} />
          </label>
          <label>
            {t("同一单位", "Common unit")}
            <input required name="unit" maxLength={120} />
          </label>
          <label>
            {t("目标方向", "Target direction")}
            <select name="direction">
              <option value="lower">{t("越低越好", "Lower is better")}</option>
              <option value="higher">
                {t("越高越好", "Higher is better")}
              </option>
            </select>
          </label>
        </div>
        <div className={styles.grid}>
          <label>
            {t("改进前", "Before")}
            <input name="before" type="number" required step="0.001" min="0" />
          </label>
          {dt("start", t("基线时间", "Baseline time"))}
        </div>
        <div className={styles.grid}>
          <label>
            {t("改进后", "After")}
            <input name="after" type="number" required step="0.001" min="0" />
          </label>
          {dt("end", t("后测时间", "Follow-up time"))}
        </div>
      </>
    );
  return null;
}

function Row({
  item,
  i,
  observed,
}: {
  item: Case;
  i: number;
  observed: string;
}) {
  const t = local(i),
    c = item.clocks;
  return (
    <>
      <div className={styles.line}>
        <h3
          tabIndex={-1}
          data-selected-case=""
          aria-live="polite"
          aria-atomic="true"
        >
          {item.title}
        </h3>
        <span data-attention={item.attention} className={styles.badge}>
          {states[item.state][i]}
          {item.attention !== "closed" && " · " + urgency[item.attention][i]}
        </span>
      </div>
      <small>
        {item.owner || t("需重新分派", "Reassign owner")} · {item.item} ·{" "}
        {item.linked
          ? t("关联本次承诺", "Linked to this release")
          : t("同合同工单，需核对关联", "Same contract, verify link")}
      </small>
      <p>
        {t("冻结验收条件", "Frozen criteria")} · {item.criteria}
      </p>
      <dl className={styles.facts}>
        <div>
          <dt>
            {c.first_response_minutes == null
              ? t("首响截止", "First response due")
              : t("首响用时", "First response time")}
          </dt>
          <dd>
            {c.first_response_minutes == null
              ? stamp(c.response_due_at)
              : c.first_response_minutes + t(" 分钟", " min")}
          </dd>
        </div>
        <div>
          <dt>{t("处理余量", "SLA remaining")}</dt>
          <dd data-attention={item.attention}>
            {c.remaining_minutes == null
              ? "—"
              : c.remaining_minutes + t(" 分钟", " min")}
          </dd>
        </div>
        <div>
          <dt>{t("处理期限", "Due")}</dt>
          <dd>{stamp(c.due_at)}</dd>
        </div>
        <div>
          <dt>{t("复开次数", "Reopens")}</dt>
          <dd>{c.reopen_count}</dd>
        </div>
      </dl>
      <Monitor item={item} observed={observed} i={i} />
      <p>
        {changes[item.change][i]}
        {item.escalation !== "none" &&
          " · " +
            (item.escalation === "taken"
              ? t("负责人已接手升级", "Escalation acknowledged")
              : t("已升级，待负责人接手", "Escalated, awaiting lead"))}
      </p>
      {!item.current && (
        <p className={styles.alert}>
          {t(
            "冻结版本已变更，请回到交付范围核查。",
            "The freeze has changed. Check the delivery scope.",
          )}
        </p>
      )}
      {item.breach && (
        <p className={styles.alert}>
          {t(
            "本单有首响或处理超时记录",
            "This case missed a response or service target",
          )}
        </p>
      )}
      {item.prevention_late && (
        <p className={styles.alert}>
          {t("防复发措施已逾期", "Corrective action overdue")}
        </p>
      )}
      <div
        className={styles.box}
        data-receipt={
          item.received ? "received" : item.risk.length ? "risk" : "pending"
        }
      >
        <strong>
          <CommercialIcon
            name={
              item.received ? "check" : item.risk.length ? "warning" : "clock"
            }
            size={16}
          />
          {item.received
            ? t("销售已接收续约依据", "Sales handoff accepted")
            : item.reviewed
              ? t("续约依据已复核，待销售接收", "Reviewed, awaiting sales")
              : item.risk.length
                ? t("本单续约前需核实", "Check before renewal")
                : t("待负责人复核续约依据", "Awaiting lead review")}
        </strong>
        {item.risk.length > 0 && (
          <ul className={styles.risks}>
            {item.risk.map((r) => (
              <li key={r}>{risks[r][i]}</li>
            ))}
          </ul>
        )}
        <small>
          {t(
            "仅限所选工单。记录不能替代客户签署、续约决定或已核实的投资回报。",
            "Selected case only. Entries do not prove customer sign-off, a renewal decision or realised ROI.",
          )}
        </small>
      </div>
    </>
  );
}

function CaseHistory({ item, i }: { item: Case; i: number }) {
  const t = local(i);
  const [query, setQuery] = useState("");
  const [scope, pick] = useState<EvidenceScope>("all");
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const records = item.history.filter(
    (e) =>
      inScope(e, item, scope) &&
      terms.every((term) =>
        [
          actions[e.action][i],
          e.by,
          e.note,
          stamp(e.at),
          e.reference,
          e.metric,
          e.test,
          e.countermeasure,
          e.rollback_plan,
          e.unit,
          e.before,
          e.after,
          e.improvement,
          stamp(e.received_at),
          stamp(e.start),
          stamp(e.end),
          stamp(e.due),
        ].some((s) => s?.toLowerCase().includes(term)),
      ),
  );
  const search = useRef<HTMLInputElement>(null);
  const historyList = useRef<HTMLOListElement>(null);
  const evidence = [
    item.history.some((e) => e.risk && e.rollback_plan) &&
      t("回退方法", "Rollback plan"),
    item.history.some((e) => e.action === "receipt") &&
      t("验收凭据", "Acceptance receipt"),
    item.history.some((e) => e.action === "value") &&
      t("业务指标", "Outcome measures"),
  ].filter(Boolean);
  const timeline = [
    item.events.some((e) => e.action === "respond") &&
      t("首响", "First response"),
    item.events.some((e) => e.action === "resolve") &&
      t("复验", "Verification"),
    item.events.some((e) => e.action === "verify") && t("关单", "Closure"),
    item.events.some((e) => e.action === "reopen") && t("复开", "Reopening"),
  ].filter(Boolean);

  return (
    <>
      {item.history.length > 0 && (
        <details
          open={["pending", "ready", "testing", "rollback_due"].includes(
            item.change,
          )}
        >
          <summary>
            {t(
              "变更、验收与续约记录",
              "Change, acceptance and renewal records",
            )}{" "}
            · {item.history.length}
            {evidence.length > 0 && (
              <small className={styles.indexHint}>{evidence.join(" · ")}</small>
            )}
          </summary>
          <div className={styles.find}>
            <input
              type="search"
              ref={search}
              onKeyDown={(event) => {
                if (event.nativeEvent.isComposing) return;
                if (event.key === "Escape" && query) {
                  event.preventDefault();
                  event.stopPropagation();
                  setQuery("");
                }
                if (event.key === "Enter" && records.length) {
                  event.preventDefault();
                  historyList.current?.focus();
                }
              }}
              aria-label={t("搜索本单记录", "Search case history")}
              placeholder={t(
                "按办理人、材料编号或记录内容筛选",
                "Filter by author, reference or notes",
              )}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <span role="status">
              {records.length} / {item.history.length}
            </span>
            {query && (
              <button
                type="button"
                onClick={() => {
                  setQuery("");
                  search.current?.focus();
                }}
              >
                {t("清除", "Clear")}
              </button>
            )}
          </div>
          <div
            role="group"
            aria-label={t("记录范围", "History scope")}
            className={styles.segments}
          >
            {(Object.keys(evidenceScopes) as EvidenceScope[]).map((k) => {
              const count = item.history.filter((e) =>
                inScope(e, item, k),
              ).length;
              if (k !== "all" && !count && scope !== k) return null;
              return (
                <button
                  type="button"
                  key={k}
                  aria-pressed={scope === k}
                  onClick={() => pick(k)}
                >
                  {evidenceScopes[k][i]} · {count}
                </button>
              );
            })}
          </div>
          <small>
            {t(
              "仅检索最近 24 条记录，当前验收和续约以本轮核查结果为准。",
              "Search covers the last 24 entries. Use the current checks for acceptance and renewal.",
            )}
          </small>
          {!records.length && (
            <p>
              {t(
                "没有匹配的记录，请更换关键词。",
                "No matches. Try a different term.",
              )}
            </p>
          )}
          <ol
            className={styles.history}
            ref={historyList}
            tabIndex={records.length ? 0 : undefined}
            aria-label={t("验收记录", "Acceptance records")}
          >
            {records.map((e, idx) => (
              <Details key={e.at + e.action + idx} e={e} i={i} item={item} />
            ))}
          </ol>
        </details>
      )}
      <details>
        <summary>
          {t("最近的正式工单状态", "Recent formal case events")}
          {timeline.length > 0 && (
            <small className={styles.indexHint}>{timeline.join(" · ")}</small>
          )}
        </summary>
        {item.events.length > 0 && (
          <small>
            {t(
              "仅列最近 5 条。等待对象及暂停批复请查工单详情。",
              "Latest 5 only. Check the full case for the waiting party and pause approval.",
            )}
          </small>
        )}
        {!item.events.length && (
          <p>{t("暂无状态记录。", "No recent case events.")}</p>
        )}
        <ol
          className={styles.history}
          tabIndex={item.events.length ? 0 : undefined}
          aria-label={t("工单记录", "Case events")}
        >
          {item.events.map((e, k) => (
            <li key={k}>
              {eventLabel(e.action, i) ??
                actions[e.action as Action]?.[i] ??
                states[e.state][i]}{" "}
              · {stamp(e.at)}
            </li>
          ))}
        </ol>
      </details>
    </>
  );
}

function Panel(p: TeamPanelProps) {
  const { token, opportunity, onExpired, onForbidden, lang } = p;
  const i = lang === "en" ? 1 : 0,
    t = local(i);
  const path = projectPath(opportunity.id) + "/fulfilment";
  const nav = useWorkspaceNavigation();
  const [data, set] = useState<Board>();
  const [selection, select] = useState("");
  const [action, choose] = useState<Action>();
  const [saved, done] = useState<Action>();
  const [error, warn] = useState(0);
  const [dateError, setDateError] = useState<ReturnType<typeof dateIssue>>();
  const [stale, flagStale] = useState(false);
  const current = useRef<HTMLElement>(null);
  const queueOrigin = useRef<HTMLButtonElement | null>(null);
  const [fromFinder, setFromFinder] = useState(false);
  const [busy, lock] = useState(false);
  const [dirty, change] = useState(false);
  const release = useWorkspaceUnsaved(dirty);
  const previous = useRef<{ value: string; key: string } | null>(null);
  const version = useRef(0);
  const auth = useRef({ onExpired, onForbidden });
  useEffect(() => {
    auth.current = { onExpired, onForbidden };
  }, [onExpired, onForbidden]);
  const formTitle = useRef<HTMLHeadingElement>(null);
  const actionBar = useRef<HTMLDivElement>(null);
  const opening = useRef<HTMLButtonElement>(null);
  const confirmation = useRef<HTMLParagraphElement>(null);
  // Move focus in the same React commit as the user's navigation. A delayed
  // title callback could steal focus from the first field or validation error.
  const [focus, requestFocus] = useState<
    | { to: "editor" }
    | { to: "current" }
    | { to: "refresh" }
    | { to: "trigger"; prior: Action }
  >();
  useLayoutEffect(() => {
    if (!focus) return;
    if (focus.to === "editor") formTitle.current?.focus();
    else if (focus.to === "current")
      current.current
        ?.querySelector<HTMLElement>("[data-selected-case]")
        ?.focus();
    else if (focus.to === "refresh")
      current.current
        ?.querySelector<HTMLButtonElement>("[data-refresh-service]")
        ?.focus();
    else {
      const trigger =
        focus.prior === "open"
          ? opening.current
          : actionBar.current?.querySelector<HTMLButtonElement>(
              '[data-command="' + focus.prior + '"]',
            );
      trigger?.focus();
    }
  }, [focus]);
  useLayoutEffect(() => {
    if (saved) confirmation.current?.focus();
  }, [saved]);
  const request = useCallback(
    async (body?: Record<string, unknown>, decision?: Action) => {
      if (document.hidden) return;
      const rev = ++version.current;
      lock(true);
      setDateError(undefined);
      warn(0);
      done(undefined);
      try {
        const board = await commercialRequest<Board>(
          path,
          token,
          body ? sendJSON(body) : undefined,
        );
        if (rev !== version.current || document.hidden) return;
        set(board);
        flagStale(false);
        select((prior) => board.selected || prior || board.cases[0]?.id || "");
        if (decision === "open") setFromFinder(false);
        choose(undefined);
        change(false);
        release();
        if (decision) previous.current = null;
        done(decision);
      } catch (err) {
        if (rev !== version.current) return;
        const code = err instanceof CommercialApiError ? err.status : 500;
        warn(code);
        if (code === 409 || !body) flagStale(true);
        if (code === 401) auth.current.onExpired();
        if (
          code === 403 &&
          err instanceof CommercialApiError &&
          err.code === "source_access_denied"
        )
          auth.current.onForbidden("source");
        if ([401, 403, 404, 410].includes(code)) {
          previous.current = null;
          queueOrigin.current = null;
          setFromFinder(false);
          select("");
          set(undefined);
          change(false);
          choose(undefined);
          release();
        }
      } finally {
        if (rev === version.current) lock(false);
      }
    },
    [path, token, release],
  );
  useEffect(() => {
    let live = true;
    function visibility() {
      if (document.hidden) {
        ++version.current;
        queueOrigin.current = null;
        setFromFinder(false);
        setDateError(undefined);
        set(undefined);
        previous.current = null;
        done(undefined);
        choose(undefined);
        change(false);
        lock(false);
        release();
      } else if (live) void request();
    }
    void Promise.resolve().then(() => {
      if (live) visibility();
    });
    document.addEventListener("visibilitychange", visibility);
    return () => {
      live = false;
      version.current += 1;
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [request, release]);
  // A withdrawn case must not silently transfer the operator to another customer issue.
  const row = data?.cases.find((x) => x.id === selection);
  const caseIndex = data && row ? data.cases.indexOf(row) : -1;
  function switchCase(id: string, origin?: HTMLButtonElement) {
    if (busy || action) return;
    queueOrigin.current = origin ?? null;
    setFromFinder(!!origin);
    if (origin) requestFocus({ to: "current" });
    select(id);
    done(undefined);
    warn(0);
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (
      !data ||
      !action ||
      busy ||
      stale ||
      (action === "open" ? !data.may_open : !row?.actions.includes(action))
    )
      return;
    const form = new FormData(e.currentTarget);
    const fields: Record<string, unknown> = {
      action,
      basis: data.basis,
      expected_revision: 0,
    };
    if (action !== "open" && row)
      Object.assign(fields, {
        expected_revision: row.revision,
        case_revision: row.case_revision,
        case_id: row.id,
      });
    for (const [name, value] of form.entries()) {
      const s = String(value).trim();
      fields[name] = ["start", "end", "due", "received_at"].includes(name)
        ? s + "Z"
        : s;
    }
    const issue = dateIssue(fields, action, data, row);
    setDateError(issue);
    if (issue || Object.values(fields).includes("")) {
      warn(422);
      if (issue)
        e.currentTarget
          .querySelector<HTMLInputElement>('[name="' + issue.name + '"]')
          ?.focus();
      return;
    }
    const value = JSON.stringify(fields);
    if (previous.current?.value !== value)
      previous.current = { value, key: crypto.randomUUID() };
    void request({ ...fields, idempotency_key: previous.current.key }, action);
  }
  function edit(a: Action) {
    if (stale || busy) return;
    choose(a);
    done(undefined);
    warn(0);
    requestFocus({ to: "editor" });
  }
  function dismiss() {
    if (
      !action ||
      busy ||
      (dirty &&
        !window.confirm(t("放弃尚未登记的修改？", "Discard unsaved edits?")))
    )
      return;
    const prior = action;
    choose(undefined);
    change(false);
    release();
    warn(0);
    setDateError(undefined);
    if (stale) {
      previous.current = null;
      requestFocus({ to: "refresh" });
    } else requestFocus({ to: "trigger", prior });
  }
  const link = (name: "terms" | "delivery" | "service") =>
    nav.go({
      tab: name === "terms" ? "collaboration" : "business",
      section: name === "terms" ? undefined : "delivery",
      tool: name,
      opportunityId: opportunity.id,
      caseId: name === "service" ? row?.id : undefined,
    });
  const locked = busy || !!action;
  return (
    <article ref={current} className={styles.panel} aria-busy={busy}>
      <div className={styles.line}>
        <h2>{t("验收与服务", "Acceptance & service")}</h2>
        {data && (
          <small className={styles.clock}>
            <CommercialIcon name="clock" size={15} />
            {t("服务端快照", "Server snapshot")} · {stamp(data.observed_at)}
          </small>
        )}
        <button
          type="button"
          data-refresh-service=""
          disabled={locked}
          onClick={() => void request()}
        >
          <AppIcon name="refresh" width={15} height={15} aria-hidden="true" />
          {busy ? t("正在核对…", "Checking…") : t("刷新", "Refresh")}
        </button>
      </div>
      {data && stale && !action && (
        <p role="status" className={styles.alert}>
          {t(
            "快照未更新。请先刷新，再登记操作。",
            "Snapshot out of date. Refresh before recording an action.",
          )}
        </p>
      )}
      {data && (
        <>
          <div className={styles.references}>
            <strong>
              {data.reference || t("未提报", "No proposal")}
              {data.release_revision && " · v" + data.release_revision}
            </strong>
            <span>
              {data.contract
                ? data.contract_ref + " · v" + data.contract.revision
                : t("未绑定合同", "No pinned contract")}
            </span>
            {data.internal_ticket && (
              <span>
                {t("内部交接单", "Internal ticket")} ·{" "}
                {states[data.internal_ticket][i]}
              </span>
            )}
          </div>
          {data.criteria && (
            <p>
              {t("承诺的验收依据", "Promised criteria")} · {data.criteria}
            </p>
          )}
          {data.missing.length > 0 && (
            <div className={styles.box}>
              <strong>
                {t("开单前先完成", "Before opening a formal case")}
              </strong>
              <ul>
                {data.missing.map((g) => (
                  <li key={g}>{gates[g][i]}</li>
                ))}
              </ul>
            </div>
          )}
          <div className={styles.tools + " " + styles.links}>
            {nav.modern && (
              <>
                <button
                  type="button"
                  disabled={locked}
                  onClick={() => link("terms")}
                >
                  {t("会签与履约", "Reviews & delivery")}
                </button>
                <button
                  type="button"
                  disabled={locked}
                  onClick={() => link("delivery")}
                >
                  {t("交付范围", "Delivery scope (ZH)")}
                </button>
                {row && (
                  <button
                    type="button"
                    disabled={locked}
                    onClick={() => link("service")}
                  >
                    {t("工单详情", "Case details (ZH)")}
                  </button>
                )}
              </>
            )}
            {data.may_open && (
              <button
                type="button"
                className="primary"
                ref={opening}
                disabled={locked || stale}
                onClick={() => edit("open")}
              >
                {actions.open[i]}
              </button>
            )}
          </div>
          {row && (
            <>
              {data.cases.length > 1 && (
                <CaseFinder
                  board={data}
                  item={row}
                  i={i}
                  locked={locked}
                  select={switchCase}
                />
              )}
              <div className={styles.switcher}>
                {data.cases.length === 1 ? (
                  <small className={styles.caseRef}>
                    <CommercialIcon name="ticket" size={16} />
                    {t("合同工单", "Contract case")} · {row.id.slice(0, 8)}
                  </small>
                ) : (
                  <label>
                    {t(
                      "同合同工单 · 紧急在前",
                      "Contract cases · most urgent first",
                    )}{" "}
                    · {caseIndex + 1} / {data.cases.length}
                    <select
                      value={row.id}
                      disabled={locked}
                      onChange={(e) => switchCase(e.target.value)}
                    >
                      {data.cases.map((c) => (
                        <option key={c.id} value={c.id}>
                          {states[c.state][i]} · {c.title} · {c.id.slice(0, 8)}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                {data.cases.length > 1 && (
                  <div
                    className={styles.tools}
                    role="group"
                    aria-label={t("切换工单", "Switch case")}
                  >
                    <button
                      type="button"
                      disabled={locked || caseIndex === 0}
                      onClick={() => switchCase(data.cases[caseIndex - 1].id)}
                    >
                      {t("上一单", "Previous case")}
                    </button>
                    <button
                      type="button"
                      disabled={locked || caseIndex + 1 >= data.cases.length}
                      onClick={() => switchCase(data.cases[caseIndex + 1].id)}
                    >
                      {t("下一单", "Next case")}
                    </button>
                  </div>
                )}
              </div>
              {action !== "open" && (
                <>
                  {fromFinder && data.cases.length > 1 && !action && (
                    <button
                      type="button"
                      className={styles.returnToQueue}
                      onClick={() => {
                        const origin = queueOrigin.current;
                        if (
                          origin?.isConnected &&
                          origin.closest("details")?.open
                        )
                          origin.focus();
                        else
                          current.current
                            ?.querySelector<HTMLElement>(
                              "[data-review-summary]",
                            )
                            ?.focus();
                      }}
                    >
                      {t("返回交班核查", "Return to shift review")}
                    </button>
                  )}
                  <Row
                    key={row.id}
                    item={row}
                    i={i}
                    observed={data.observed_at}
                  />
                  {!action && row.actions.length > 0 && (
                    <div
                      className={styles.tools}
                      ref={actionBar}
                      aria-label={t("办理操作", "Case actions")}
                      role="group"
                    >
                      {row.actions.map((a) => (
                        <button
                          key={a}
                          data-command={a}
                          disabled={busy || stale}
                          type="button"
                          onClick={() => edit(a)}
                        >
                          {actions[a][i]}
                        </button>
                      ))}
                    </div>
                  )}
                </>
              )}
            </>
          )}
          {!row && !action && data.cases.length > 0 && (
            <label>
              {t(
                "原工单当前不可用，请重新选择",
                "Previous case unavailable. Select another case",
              )}
              <select
                disabled={locked}
                value=""
                onChange={(e) => switchCase(e.target.value)}
              >
                <option value="" disabled>
                  {t("选择工单", "Select a case")}
                </option>
                {data.cases.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.title} · {c.id.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {!row && !action && !data.cases.length && !data.missing.length && (
            <p>
              {t(
                "未见本合同版本的正式工单。由项目服务岗核对冻结条目并开单。",
                "No visible formal cases for this contract version. A project service member can open one against a frozen item.",
              )}
            </p>
          )}
          {action && (
            <form
              key={action}
              onSubmit={submit}
              onChange={() => {
                change(true);
                if (dateError) {
                  setDateError(undefined);
                  warn(0);
                }
              }}
              onKeyDown={(e) => {
                if (
                  e.key === "Escape" &&
                  !e.nativeEvent.isComposing &&
                  !(e.target instanceof HTMLSelectElement) &&
                  !e.defaultPrevented
                ) {
                  e.preventDefault();
                  e.stopPropagation();
                  dismiss();
                }
              }}
              className={styles.form}
            >
              <h3 tabIndex={-1} ref={formTitle}>
                {actions[action][i]}
              </h3>
              {hints[action] && <small>{hints[action][i]}</small>}
              {row && ["receipt", "dispute", "value"].includes(action) && (
                <small>
                  {t("本轮核实关单时间", "Current verified closure")} ·{" "}
                  {stamp(row.clocks.last_verified_at)}
                </small>
              )}
              {row &&
                (row.reviewed || row.received) &&
                !["open", "receive"].includes(action) && (
                  <p className={styles.alert}>
                    {t(
                      "本次登记可能使已复核或接收的续约依据失效，请先核实。",
                      "This entry can invalidate the reviewed or accepted renewal evidence. Check before saving.",
                    )}
                  </p>
                )}
              <fieldset disabled={busy}>
                <Extra action={action} i={i} board={data} />
                <label>
                  {t("说明与依据", "Notes and evidence")}
                  <textarea name="note" maxLength={600} required />
                </label>
              </fieldset>
              <small>
                {t(
                  "切到后台会清除未保存内容。",
                  "Leaving this tab clears unsaved fields.",
                )}
              </small>
              <div className={styles.tools}>
                <button
                  type="submit"
                  className="primary"
                  disabled={busy || stale}
                >
                  {t("确认登记", "Confirm record")}
                </button>
                <button type="button" disabled={busy} onClick={dismiss}>
                  {t("取消", "Cancel")}
                </button>
              </div>
            </form>
          )}
        </>
      )}
      {error !== 0 && (
        <p role="alert" className={styles.alert}>
          {dateError?.text[i] ?? failureText(lang, error)}{" "}
          {error === 409 && action
            ? t("请取消后刷新。", "Cancel and refresh.")
            : ""}
        </p>
      )}
      {saved && (
        <p role="status" tabIndex={-1} ref={confirmation}>
          {actions[saved][i]} · {t("已登记", "Recorded")}
        </p>
      )}
      {row && action !== "open" && (
        <CaseHistory key={row.id} item={row} i={i} />
      )}
    </article>
  );
}

export function ServicePanel(p: TeamPanelProps) {
  return (
    <>
      <Panel key={[p.space.space_id, p.opportunity.id, p.userId].join("/")} {...p} />
      <ContractPortfolio key={JSON.stringify([p.space.space_id,p.opportunity.id,p.userId,p.token,p.space.role])} {...p}/>
    </>
  );
}
