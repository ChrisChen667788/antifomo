"use client";
import {
  useState,
  useRef,
  useCallback,
  useEffect,
  type FormEvent,
} from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { useIdempotency } from "./use-commercial-action";
import { failureText, type TeamPanelProps } from "./r21-shared";
import {
  actions,
  errors,
  fields,
  labels,
  obstacles,
  prompts,
  reasons,
  seats,
  type Mode,
  type Room,
} from "./r22-deals-data";
import { CommercialIcon } from "./icons";
import { AppIcon } from "@/components/ui/app-icon";
import css from "./r22-deals.module.css";

const roleSymbols = {
  sponsor: "flag",
  economic: "portfolio",
  technical: "settings",
  security: "quality",
  procurement: "business",
  legal: "certificate",
} as const;

type Seat = (typeof seats)[number];

export function DealsPanel(p: TeamPanelProps) {
  return (
    <Workspace
      key={[p.space.space_id, p.opportunity.id, p.userId].join("/")}
      {...p}
    />
  );
}

function Workspace(p: TeamPanelProps) {
  const { token, lang, onExpired, onForbidden } = p;
  const url = projectPath(p.opportunity.id) + "/dealroom";
  const i = lang === "en" ? 1 : 0;
  const t = (zh: string, en: string) => (i ? en : zh);
  const [data, load] = useState<Room>();
  const [mode, edit] = useState<Mode>();
  const [error, fail] = useState<{ code: string; status: number }>();
  const [busy, pending] = useState(false);
  const [dirty, mark] = useState(false);
  const [trace, setTrace] = useState<{ origin: Seat; destination: Seat }>();
  const [showMap, toggleMap] = useState(false);
  const [attentionOnly, setAttention] = useState(false);
  const [openOnly, setOpenOnly] = useState(false);
  const [stepQuery, setStepQuery] = useState("");
  const search = useRef<HTMLInputElement>(null);
  const originAction = useRef<{ id: string; action: string } | null>(null);
  const release = useWorkspaceUnsaved(dirty);
  const key = useIdempotency();
  const seq = useRef(0);
  const invalidate = useCallback(() => {
    seq.current += 1;
  }, []);
  const region = useRef<HTMLElement>(null);
  const from = useRef<string | null>(null);
  const focusSection = useCallback((key?: string | null) => {
    const section =
      key &&
      region.current?.querySelector<HTMLElement>(
        '[data-section="' + key + '"]',
      );
    const sourceAction = originAction.current;
    const actionTrigger =
      key === "steps" &&
      section &&
      sourceAction &&
      Array.from(
        section.querySelectorAll<HTMLButtonElement>("button[data-step-id]"),
      ).find(
        (el) =>
          el.dataset.stepId === sourceAction.id &&
          el.dataset.stepAction === sourceAction.action &&
          !el.disabled,
      );
    // A save can remove the edited seat from the follow-up filter.
    const destination =
      actionTrigger ||
      section ||
      (key?.startsWith("seat-") &&
        region.current?.querySelector<HTMLElement>(
          '[data-section="contacts"]',
        )) ||
      region.current;
    destination?.focus({ preventScroll: true });
    destination?.scrollIntoView?.({ block: "start" });
  }, []);
  const transact = useCallback(
    async (payload?: Record<string, unknown>) => {
      const n = ++seq.current;
      pending(true);
      fail(undefined);
      try {
        const result = await commercialRequest<Room>(
          url,
          token,
          payload ? sendJSON(payload) : undefined,
        );
        if (n !== seq.current || document.hidden) return;
        load(result);
        edit(undefined);
        mark(false);
        release();
        if (payload)
          requestAnimationFrame(() => {
            focusSection(from.current);
            originAction.current = null;
          });
      } catch (e) {
        if (n !== seq.current) return;
        const status = e instanceof CommercialApiError ? e.status : 500;
        const code = e instanceof CommercialApiError ? e.code : "";
        if (status === 401) onExpired();
        if (code === "source_access_denied") onForbidden("source");
        if ([401, 403, 404, 409, 410].includes(status) || !payload) {
          load(undefined);
          edit(undefined);
          mark(false);
          release();
        }
        fail({ status, code });
      } finally {
        if (n === seq.current) pending(false);
      }
    },
    [url, token, onExpired, onForbidden, release, focusSection],
  );
  useEffect(() => {
    let live = true;
    const update = () => {
      if (!live) return;
      if (document.hidden) {
        invalidate();
        setStepQuery("");
        originAction.current = null;
        load(undefined);
        edit(undefined);
        mark(false);
        release();
        pending(false);
      } else void transact();
    };
    void Promise.resolve().then(update);
    document.addEventListener("visibilitychange", update);
    return () => {
      live = false;
      invalidate();
      document.removeEventListener("visibilitychange", update);
    };
  }, [transact, release, invalidate]);
  function open(next?: Mode, trigger?: HTMLButtonElement) {
    if (
      !next &&
      dirty &&
      !window.confirm(t("放弃尚未保存的修改？", "Discard unsaved edits?"))
    )
      return;
    if (next) {
      originAction.current = next.item
        ? { id: next.item, action: next.action }
        : null;
      from.current =
        trigger?.closest("[data-section]")?.getAttribute("data-section") ??
        null;
    }
    edit(next);
    mark(false);
    release();
    fail(undefined);
    requestAnimationFrame(() => {
      focusSection(next ? "editor" : from.current);
      if (!next) originAction.current = null;
    });
  }
  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!data || !mode || busy) return;
    const body = fields(event.currentTarget, mode, data);
    void transact({ ...body, idempotency_key: key(body) });
  }
  const alert = error ? (
    <p role="alert">
      {errors[error.code]?.[i] ?? failureText(lang, error.status)}
    </p>
  ) : null;
  const refresh = (
    <button disabled={busy} onClick={() => void transact()}>
      <AppIcon name="refresh" width={15} height={15} aria-hidden="true" />
      {t("重新读取", "Reload")}
    </button>
  );
  if (!data)
    return (
      <article>
        {alert ?? (
          <span role="status">{t("正在读取客户计划…", "Loading plan…")}</span>
        )}
        {refresh}
      </article>
    );
  const d = data,
    {
      seats: contacts = {},
      steps = [],
      target,
      trial,
      forecast,
      outcome,
      history = [],
    } = d.ledger;
  const next = steps.find((s) => s.id === d.next_id);
  const date = (iso: string) =>
    new Date(iso).toLocaleString(i ? "en-GB" : "zh-CN", {
      dateStyle: "medium",
      timeStyle: "short",
    });
  const label = (k: string) => labels[k]?.[i] ?? k;
  const choices = (keys: readonly string[]) =>
    keys.map((k) => (
      <option key={k} value={k}>
        {label(k)}
      </option>
    ));
  const button = (action: string, item?: string, seat?: string) => (
    <button
      type="button"
      disabled={busy}
      data-step-id={item}
      data-step-action={item ? action : undefined}
      onClick={(e) => open({ action, item, seat }, e.currentTarget)}
    >
      {actions[action][i]}
    </button>
  );
  const source = (entry: {
    note: string;
    span_id?: string;
    owner: string | null;
    at: string;
    valid: boolean;
  }) => (
    <details>
      <summary>
        {t("依据和记录人", "Evidence and author")} · {entry.owner ?? "—"}
      </summary>
      <p>{entry.note}</p>
      {entry.span_id && (
        <blockquote className={css.quote} tabIndex={0}>
          {d.spans.find((s) => s.id === entry.span_id)?.text ?? "—"}
        </blockquote>
      )}
      <small>
        {date(entry.at)} {!entry.valid && t("· 岗位已失效", "· Role expired")}
      </small>
    </details>
  );
  const status = (
    kind: string,
    entry: NonNullable<Room["ledger"]["trial" | "forecast" | "outcome"]>,
  ) => (
    <>
      <div className={css.bar}>
        <span className={entry.accepted ? css.label : css.warn}>
          {!entry.current
            ? t("依据已变，需重提", "Out of date · resubmit")
            : entry.accepted
              ? t("已独立复核", "Independently reviewed")
              : entry.review
                ? t("已退回，请重提", "Returned · revise")
                : t("待他人复核", "Pending independent review")}
        </span>
        {entry.may_review && button("check_" + kind)}
      </div>
      {source(entry)}
      {entry.review && (
        <p className={css.detail}>
          {entry.review.owner} · {entry.review.note}
        </p>
      )}
    </>
  );
  const available = seats.filter((k) => d.paths[k]?.length);
  const attention = seats.filter(
    (k) =>
      !contacts[k]?.valid ||
      !d.paths[k]?.length ||
      contacts[k].stance !== "backing",
  );
  // Use only complete routes returned by the server. Never infer a contact
  // from a stale "via" field when an upstream role no longer has authority.
  const routes = available.filter((k) => {
    const path = d.paths[k];
    return (
      path.at(-1) === k &&
      new Set(path).size === path.length &&
      path.every(
        (id) => seats.some((seat) => seat === id) && contacts[id]?.valid,
      )
    );
  });
  const direct = routes.filter((k) => d.paths[k].length === 1);
  const indirect = routes.length - direct.length;
  const openSteps = steps.filter((s) => s.state !== "done");
  const filterContacts =
    !trace &&
    attentionOnly &&
    attention.length > 0 &&
    attention.length < seats.length;
  const followPath = (origin: Seat, destination?: Seat) => {
    // Preserve the reader's starting point across multiple hops, including
    // when the introducer would normally be hidden by the follow-up filter.
    setTrace(
      destination
        ? { origin: trace?.origin ?? origin, destination }
        : undefined,
    );
    requestAnimationFrame(() => {
      const seat = destination ?? origin;
      focusSection(
        !destination &&
          attentionOnly &&
          attention.length &&
          !attention.includes(seat)
          ? "contacts"
          : "contact-" + seat,
      );
    });
  };
  const filterSteps =
    openOnly && openSteps.length > 0 && openSteps.length < steps.length;
  const terms = stepQuery.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const visibleSteps = (filterSteps ? openSteps : steps).filter((step) => {
    if (!terms.length) return true;
    const text = [
      step.note,
      step.owner,
      step.customer_task,
      label(step.seat),
      label(step.state),
      contacts[step.seat]?.alias,
      step.receipt?.note,
    ]
      .join(" ")
      .toLowerCase();
    return terms.every((term) => text.includes(term));
  });
  const sales = d.roles.includes("sales");
  const action = mode?.action;
  const item = steps.find((s) => s.id === mode?.item);
  const review = action?.startsWith("check_");
  const reason = (
    <label>
      {t("主要因素", "Main factor")}
      <select name="reason" required defaultValue="">
        <option disabled value="">
          {t("请选择", "Select")}
        </option>
        {choices(reasons)}
      </select>
    </label>
  );
  function numeric(name: string, caption: string, initial?: number) {
    return (
      <label>
        {caption}
        <input
          type="number"
          min={name === "sample" ? 1 : 0}
          max={name === "sample" ? 10000000 : 1000000000}
          step="1"
          name={name}
          defaultValue={initial}
          required
        />
      </label>
    );
  }
  const contact = mode?.seat ? contacts[mode.seat] : null;
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const reviewItem =
    action === "check_trial"
      ? trial
      : action === "check_outcome"
        ? outcome
        : forecast;
  const dateInput = (key: string, title: string) => (
    <label>
      {title} · {zone}
      <input name={key} type="datetime-local" required />
    </label>
  );
  return (
    <section
      className={css.room}
      aria-label={t("客户推进", "Deal plan")}
      ref={region}
      tabIndex={-1}
      aria-busy={busy}
    >
      {!mode && alert}
      {mode && action ? (
        <form
          className={css.editor}
          data-section="editor"
          tabIndex={-1}
          aria-label={actions[action][i]}
          onSubmit={save}
          onKeyDown={(event) => {
            if (
              event.key !== "Escape" ||
              event.nativeEvent.isComposing ||
              event.defaultPrevented ||
              busy
            )
              return;
            if (event.target instanceof HTMLSelectElement) return;
            event.preventDefault();
            event.stopPropagation();
            open();
          }}
          onChange={() => mark(true)}
        >
          <div className={css.bar}>
            <h2>{actions[action][i]}</h2>
            <button type="button" disabled={busy} onClick={() => open()}>
              {t("取消", "Cancel")}
            </button>
          </div>
          <fieldset disabled={busy}>
            {item && (
              <p>
                {item.note} · {item.customer_task} · {date(item.due)}
              </p>
            )}
            {action === "seat" && (
              <>
                <h3>{label(mode.seat!)}</h3>
                <input type="hidden" name="seat" value={mode.seat} />
                <label>
                  {t(
                    "部门或角色代称，勿填私人联系方式",
                    "Team or role alias, no personal contact details",
                  )}
                  <input
                    name="alias"
                    required
                    maxLength={60}
                    defaultValue={contact?.alias}
                  />
                </label>
                <div className={css.groups}>
                  <label>
                    {t("态度", "Position")}
                    <select
                      name="stance"
                      defaultValue={contact?.stance ?? "unknown"}
                    >
                      {choices(["unknown", "backing", "concern", "veto"])}
                    </select>
                  </label>
                  <label>
                    {t("引荐人", "Introduction via")}
                    <select name="via" defaultValue={contact?.via ?? ""}>
                      <option value="">
                        {t("直接联系", "Direct contact")}
                      </option>
                      {choices(
                        available.filter(
                          (k) =>
                            k !== mode.seat && !d.paths[k].includes(mode.seat!),
                        ),
                      )}
                    </select>
                  </label>
                </div>
              </>
            )}
            {action === "target" && (
              <>
                <p>
                  {t(
                    "采用同一周期和样本。处理量要提高，耗时或缺陷数要降低。",
                    "Use a common period and sample. Aim for greater throughput or fewer defects or hours.",
                  )}
                </p>
                <div className={css.groups}>
                  <label>
                    {t("衡量单位", "Metric unit")}
                    <select name="unit" defaultValue={target?.unit}>
                      {choices(["minutes", "hours", "defects", "cases"])}
                    </select>
                  </label>
                  {numeric(
                    "sample",
                    t("样本量", "Sample size"),
                    target?.sample,
                  )}
                  {numeric("current", t("当前值", "Baseline"), target?.current)}
                  {numeric("goal", t("目标值", "Goal"), target?.goal)}
                </div>
              </>
            )}
            {action === "step" && (
              <>
                <div className={css.groups}>
                  <label>
                    {t("客户对接岗", "Customer counterpart")}
                    <select name="seat">{choices(available)}</select>
                  </label>
                  <label>
                    {t("前置行动", "Dependency")}
                    <select name="depends">
                      <option value="">{t("无前置", "None")}</option>
                      {steps.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.note} · {date(s.due)}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <label>
                  {t("客户配合事项", "Customer action")}
                  <input
                    name="customer_task"
                    minLength={2}
                    maxLength={300}
                    required
                  />
                </label>
                {dateInput("due", t("双方约定期限", "Agreed deadline"))}
              </>
            )}
            {action === "reschedule" && (
              <>
                {reason}
                {dateInput("due", t("新期限", "New deadline"))}
                <small>
                  {t(
                    "延期时，先调整依赖此项的后续行动。",
                    "Move later dependencies first when postponing.",
                  )}
                </small>
              </>
            )}
            {action === "compare" && target && (
              <>
                <p>
                  {t(
                    "请按同一批样本、同一指标对照",
                    "Use the same sample and metric",
                  )}{" "}
                  · {target.note} · n={target.sample} · {target.goal}{" "}
                  {label(target.unit)}
                </p>
                <label>
                  {t("替代方案", "Alternative")}
                  <select name="alternative">
                    {choices(["status_quo", "internal", "supplier"])}
                  </select>
                </label>
                <div className={css.groups}>
                  {numeric("ours", t("我方结果", "Our result"))}
                  {numeric("theirs", t("对照结果", "Alternative result"))}
                </div>
                <label>
                  {t("反例或适用限制", "Counterexample or limitation")}
                  <input
                    name="limitation"
                    required
                    minLength={2}
                    maxLength={300}
                  />
                </label>
              </>
            )}
            {action === "forecast" && (
              <>
                <label>
                  {t("内部预测档位", "Internal forecast")}
                  <select name="category">{choices(d.categories)}</select>
                </label>
                {dateInput("closes", t("预计成交", "Expected close"))}
                <small>
                  {t(
                    "内部承诺不得超出报价有效期。争取及以上要覆盖未完行动。",
                    "A commit must precede quote expiry. Best case and commit must allow for open actions.",
                  )}
                  {d.expiry && " · " + date(d.expiry)}
                </small>
              </>
            )}
            {action === "outcome" && (
              <>
                <strong>{label(d.stage)}</strong>
                {reason}
                <label>
                  {t("下次具体怎么做", "What to do differently")}
                  <textarea
                    name="correction"
                    required
                    minLength={2}
                    maxLength={300}
                  />
                </label>
              </>
            )}
            {review && reviewItem && (
              <>
                <h3>{reviewItem.note}</h3>
                {trial && action === "check_trial" && (
                  <p>
                    {trial.ours} / {trial.theirs} {label(trial.unit)} · n=
                    {trial.sample} · {trial.limitation}
                  </p>
                )}
                {forecast && action === "check_forecast" && (
                  <p>
                    {label(forecast.category)} · {date(forecast.closes)}
                  </p>
                )}
                {outcome && action === "check_outcome" && (
                  <p>
                    {label(d.stage)} · {label(outcome.reason)} ·{" "}
                    {outcome.correction}
                  </p>
                )}
                <blockquote className={css.quote} tabIndex={0}>
                  {d.spans.find((s) => s.id === reviewItem.span_id)?.text}
                </blockquote>
                <label>
                  {t("复核意见", "Review decision")}
                  <select name="decision" required defaultValue="">
                    <option value="" disabled>
                      {t("请选择", "Select")}
                    </option>
                    {choices(["return", "accept"])}
                  </select>
                </label>
              </>
            )}
            {action === "rebase" && (
              <p>
                {t(
                  "新计划将从空白开始。旧记录保留在历史版本中，不会自动复制到新依据下。",
                  "Start with an empty plan. Earlier revisions stay archived and are not copied into this edition.",
                )}
              </p>
            )}
            <label>
              {action === "step"
                ? t("我方行动，由本人负责", "Our action, owned by me")
                : action === "done"
                  ? t(
                      "客户回执编号和结果",
                      "Customer receipt reference and result",
                    )
                  : action === "target"
                    ? t(
                        "指标、周期和取样范围",
                        "Metric, period and sample scope",
                      )
                    : t("具体依据或原因", "Evidence or rationale")}
              <textarea name="note" required minLength={2} maxLength={300} />
            </label>
            {!review && !["rebase", "reschedule"].includes(action) && (
              <Evidence spans={d.spans} en={!!i} version={d.source_version} />
            )}
            {alert}
            <div className={css.tools}>
              <button className="primary" type="submit">
                {busy
                  ? t("保存中…", "Saving…")
                  : t("保存到项目", "Save to project")}
              </button>
              <small>
                {t(
                  "仅供内部核查，请勿把未确认的判断当成客户承诺。",
                  "Internal records only. Do not treat assumptions as buyer commitments.",
                )}
              </small>
            </div>
          </fieldset>
        </form>
      ) : (
        <>
          <article className={css.summary} data-section="summary" tabIndex={-1}>
            <div className={css.bar}>
              <h2>
                {d.closed
                  ? t("成交复盘", "Outcome review")
                  : t("客户推进", "Deal plan")}
              </h2>
              {refresh}
            </div>
            {d.changed ? (
              <>
                <p className={css.warn}>
                  {t(
                    "客户或情报已换版。旧计划已隔离，请负责人重新建档。",
                    "Account or source changed. The previous plan is isolated. Ask a manager to restart.",
                  )}
                </p>
                {d.roles.includes("manager") && button("rebase")}
              </>
            ) : (
              <>
                {d.closed ? (
                  <strong>{label(d.stage)}</strong>
                ) : (
                  <>
                    <strong>
                      {next
                        ? next.note
                        : !contacts.sponsor
                          ? t(
                              "先找到支持项目的业务发起人",
                              "Identify a business sponsor",
                            )
                          : t(
                              "核实下一步客户配合事项",
                              "Check the next customer action",
                            )}
                    </strong>
                    {next && (
                      <div className={css.next}>
                        <div className={css.accountable}>
                          <span className={css.label} data-stage={next.state}>
                            {label(next.state)}
                          </span>
                          <span>
                            <CommercialIcon name="people" size={15} />
                            {next.owner}
                          </span>
                          <span>
                            <CommercialIcon name="clock" size={15} />
                            {date(next.due)}
                          </span>
                        </div>
                        <p>
                          <small>{t("客户配合", "Customer action")}</small>{" "}
                          {next.customer_task}
                        </p>
                      </div>
                    )}
                    {d.blockers.length ? (
                      <div className={css.checks}>
                        <span>
                          <CommercialIcon name="warning" size={15} />
                          {t("进入内部承诺前还需", "Before committing")} ·{" "}
                          {d.blockers.length}
                        </span>
                        <ul>
                          {d.blockers.map((k) => (
                            <li key={k}>{obstacles[k]?.[i] ?? k}</li>
                          ))}
                        </ul>
                      </div>
                    ) : (
                      <p className={css.detail}>
                        {t(
                          "承诺条件已满足，仍需负责人独立复核。",
                          "Commit conditions met. Manager review is still required.",
                        )}
                      </p>
                    )}
                  </>
                )}
                <nav
                  className={css.shortcuts}
                  aria-label={t("跳至客户计划", "Jump to plan section")}
                >
                  {[
                    [
                      "contacts",
                      attention.length
                        ? t("待跟进角色", "Roles to follow up")
                        : t("可联系角色", "Reachable roles"),
                      (attention.length || available.length) +
                        " / " +
                        seats.length,
                    ],
                    ["steps", t("未结行动", "Open actions"), openSteps.length],
                    [
                      "value",
                      t("对照结果", "Comparison"),
                      !trial
                        ? "—"
                        : !trial.current
                          ? t("需重提", "Out of date")
                          : trial.met
                            ? t("已达标", "Met")
                            : t("待改进", "Shortfall"),
                    ],
                    [
                      "forecast",
                      t("预测档位", "Forecast"),
                      forecast?.current ? label(forecast.category) : "—",
                    ],
                  ].map(([key, title, number]) => (
                    <button
                      type="button"
                      key={key}
                      onClick={() => {
                        if (key === "contacts") {
                          setTrace(undefined);
                          setAttention(
                            attention.length > 0 &&
                              attention.length < seats.length,
                          );
                        }
                        if (key === "steps") {
                          setStepQuery("");
                          setOpenOnly(
                            openSteps.length > 0 &&
                              openSteps.length < steps.length,
                          );
                        }
                        focusSection(String(key));
                      }}
                    >
                      <span>{title}</span>
                      <b>{number}</b>
                      <span aria-hidden="true">
                        <CommercialIcon
                          name="arrow"
                          size={16}
                          style={{ transform: "rotate(90deg)" }}
                        />
                      </span>
                    </button>
                  ))}
                </nav>
                <small>
                  {t(
                    "仅内部可见，不改变商机阶段或代替客户签字。",
                    "Internal only. Does not change sales stage or replace a customer signature.",
                  )}{" "}
                  · {t("原文", "Source")} v{d.source_version} ·{" "}
                  {t("计划", "Plan")} v{d.revision}
                </small>
              </>
            )}
          </article>
          {!d.changed && (
            <>
              {d.closed && (
                <article>
                  <div className={css.bar}>
                    <h2>{t("赢输原因", "Outcome factors")}</h2>
                    {sales && button("outcome")}
                  </div>
                  {outcome ? (
                    <>
                      <p>
                        {label(outcome.reason)} · {outcome.correction}
                      </p>
                      {status("outcome", outcome)}
                    </>
                  ) : (
                    <p>
                      {t(
                        "销售登记后，由另一名负责人复核。",
                        "Sales records a reason. A different manager reviews it.",
                      )}
                    </p>
                  )}
                </article>
              )}
              <article data-section="contacts" tabIndex={-1}>
                <div className={css.bar}>
                  <div className={css.committee}>
                    <h2>{t("决策关系", "Buying committee")}</h2>
                    <small>
                      {t("可联系", "Reachable")} {available.length} /{" "}
                      {seats.length}
                    </small>
                  </div>
                  {attention.length > 0 && attention.length < seats.length && (
                    <button
                      type="button"
                      aria-pressed={filterContacts}
                      onClick={() => {
                        setTrace(undefined);
                        setAttention(!filterContacts);
                      }}
                    >
                      {filterContacts && (
                        <CommercialIcon name="check" size={14} />
                      )}
                      {t("只看待跟进", "Needs follow-up")} · {attention.length}
                    </button>
                  )}
                </div>
                {filterContacts && (
                  <small role="status">
                    {t(
                      "仅列出尚未核实、联系中断或尚未明确支持的角色。",
                      "Showing unverified, unreachable or non-supporting roles.",
                    )}
                  </small>
                )}
                {indirect > 0 && !filterContacts && (
                  <div className={css.network}>
                    <button
                      type="button"
                      aria-expanded={showMap}
                      className={css.routeToggle}
                      onClick={() => toggleMap(!showMap)}
                    >
                      <CommercialIcon name="studio" size={16} />
                      <b>{t("引荐路径", "Introductions")}</b>
                      <span>
                        {t("直接", "Direct")} {direct.length} ·{" "}
                        {t("经引荐", "Introduced")} {indirect}
                      </span>
                      <CommercialIcon name="chevron" size={14} />
                    </button>
                    {showMap && (
                      <div className={css.branches}>
                        {direct.map((root) => {
                          const via = routes.filter(
                            (k) => k !== root && d.paths[k][0] === root,
                          );
                          if (!via.length) return null;
                          return (
                            <div
                              key={root}
                              className={css.route}
                              data-route={root}
                            >
                              <button
                                type="button"
                                onClick={() => focusSection("contact-" + root)}
                              >
                                <CommercialIcon
                                  name={roleSymbols[root]}
                                  size={16}
                                />
                                <span>
                                  <small>{label(root)}</small>
                                  <b>{contacts[root].alias}</b>
                                </span>
                              </button>
                              <ul>
                                {via.map((k) => (
                                  <li key={k}>
                                    <button
                                      type="button"
                                      onClick={() =>
                                        focusSection("contact-" + k)
                                      }
                                      aria-label={[
                                        ...d.paths[k].map(
                                          (id) => contacts[id].alias,
                                        ),
                                        label(k),
                                        label(contacts[k].stance),
                                      ].join(" → ")}
                                    >
                                      <span className={css.hops}>
                                        {d.paths[k].slice(1).map((id) => (
                                          <span key={id}>
                                            <CommercialIcon
                                              name="arrow"
                                              size={14}
                                            />
                                            <span>{contacts[id].alias}</span>
                                          </span>
                                        ))}
                                      </span>
                                      <small className={css.contact}>
                                        <span data-stance={contacts[k].stance}>
                                          {label(contacts[k].stance)}
                                        </span>
                                      </small>
                                    </button>
                                  </li>
                                ))}
                              </ul>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
                <div className={css.groups}>
                  {(filterContacts ? attention : seats).map((k) => {
                    const entry = contacts[k];
                    return (
                      <section
                        key={k}
                        className={css.group}
                        data-section={"contact-" + k}
                        tabIndex={-1}
                        aria-label={label(k)}
                        data-traced={trace?.destination === k || undefined}
                      >
                        <div className={css.bar}>
                          <h3 className={css.seatTitle}>
                            <CommercialIcon name={roleSymbols[k]} size={16} />
                            {label(k)}
                          </h3>
                          {!d.closed && (
                            <button
                              data-section={"seat-" + k}
                              aria-label={actions.seat[i] + " · " + label(k)}
                              onClick={(e) =>
                                open(
                                  { action: "seat", seat: k },
                                  e.currentTarget,
                                )
                              }
                            >
                              {entry ? t("更新", "Edit") : t("补充", "Add")}
                            </button>
                          )}
                        </div>
                        {entry ? (
                          <>
                            <div className={css.contact}>
                              <b>{entry.alias}</b>
                              <span data-stance={entry.stance}>
                                {label(entry.stance)}
                              </span>
                            </div>
                            {!d.paths[k]?.length ? (
                              <small className={css.warn}>
                                {t("路径失效", "Path unavailable")}
                              </small>
                            ) : (
                              d.paths[k].length > 1 && (
                                <div className={css.path}>
                                  <span>{t("经由", "Via")}</span>
                                  {d.paths[k].slice(0, -1).map((id, index) => {
                                    const seat = seats.find(
                                      (value) => value === id,
                                    );
                                    if (!seat) return null;
                                    const name =
                                      contacts[seat]?.alias || label(seat);
                                    return (
                                      <span key={seat}>
                                        {index > 0 && (
                                          <CommercialIcon
                                            name="chevron"
                                            size={12}
                                          />
                                        )}
                                        <button
                                          type="button"
                                          aria-label={
                                            t("定位联系人", "Locate contact") +
                                            " · " +
                                            name +
                                            " · " +
                                            label(seat)
                                          }
                                          onClick={() => followPath(k, seat)}
                                        >
                                          {name}
                                        </button>
                                      </span>
                                    );
                                  })}
                                </div>
                              )
                            )}
                            {!entry.valid && (
                              <span className={css.warn}>
                                {t("岗位已失效", "Role expired")}
                              </span>
                            )}
                            {source(entry)}
                          </>
                        ) : (
                          <small>{t("尚未核实", "Unverified")}</small>
                        )}
                        {trace?.destination === k && (
                          <button
                            type="button"
                            className={css.returnPath}
                            onClick={() => followPath(trace.origin)}
                          >
                            <CommercialIcon
                              name="arrow"
                              size={14}
                              style={{ transform: "rotate(180deg)" }}
                            />
                            {t("返回", "Return to")} {label(trace.origin)}
                          </button>
                        )}
                      </section>
                    );
                  })}
                </div>
              </article>
              <article data-section="steps" tabIndex={-1}>
                <div className={css.bar}>
                  <h2>{t("客户与我方行动", "Joint action plan")}</h2>
                  <div className={css.tools}>
                    {openSteps.length > 0 &&
                      openSteps.length < steps.length && (
                        <button
                          type="button"
                          aria-pressed={filterSteps}
                          onClick={() => setOpenOnly(!filterSteps)}
                        >
                          {t("只看未结", "Open only")} · {openSteps.length}
                        </button>
                      )}
                    {!d.closed &&
                      available.length > 0 &&
                      steps.length < 60 &&
                      button("step")}
                  </div>
                </div>
                {!steps.length && (
                  <p>
                    {available.length
                      ? t(
                          "约定对接岗、双方动作和期限。",
                          "Agree the counterpart, both tasks and a deadline.",
                        )
                      : t(
                          "先核实一名可联系的客户角色。",
                          "Map an accessible customer role first.",
                        )}
                  </p>
                )}
                {(steps.length > 1 || stepQuery) && (
                  <div className={css.findActions}>
                    <label>
                      <CommercialIcon name="search" size={16} />
                      <input
                        type="search"
                        ref={search}
                        value={stepQuery}
                        aria-label={t("搜索共同行动", "Search joint actions")}
                        placeholder={t(
                          "行动、负责人或回执",
                          "Task, owner or receipt",
                        )}
                        onChange={(event) =>
                          setStepQuery(event.currentTarget.value)
                        }
                        onKeyDown={(event) => {
                          if (
                            event.nativeEvent.isComposing ||
                            event.defaultPrevented
                          )
                            return;
                          if (event.key === "Escape" && stepQuery) {
                            event.preventDefault();
                            event.stopPropagation();
                            setStepQuery("");
                          } else if (
                            event.key === "Enter" &&
                            visibleSteps.length === 1
                          ) {
                            event.preventDefault();
                            const row =
                              region.current?.querySelector<HTMLElement>(
                                "[data-plan-row]",
                              );
                            row?.focus({ preventScroll: true });
                            row?.scrollIntoView?.({ block: "nearest" });
                          }
                        }}
                      />
                    </label>
                    <span role="status" aria-atomic="true">
                      {visibleSteps.length} / {steps.length}{" "}
                      {t("项", "actions")}
                    </span>
                  </div>
                )}
                {steps.length > 0 && !visibleSteps.length && (
                  <div className={css.noMatches}>
                    <span>
                      {t(
                        "当前范围没有匹配行动。",
                        "No action matches the current filters.",
                      )}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setStepQuery("");
                        setOpenOnly(false);
                        search.current?.focus();
                      }}
                    >
                      {t("清除筛选", "Clear filters")}
                    </button>
                  </div>
                )}
                <ul
                  className={css.list}
                  aria-label={t("共同行动明细", "Action details")}
                >
                  {visibleSteps.map((s) => (
                    <li
                      key={s.id}
                      data-plan-row=""
                      tabIndex={-1}
                      data-next={s.id === d.next_id}
                    >
                      <div className={css.bar}>
                        <b>{s.note}</b>
                        <span className={css.label} data-stage={s.state}>
                          {label(s.state)}
                        </span>
                      </div>
                      <p>
                        {label(s.seat)} · {s.customer_task}
                      </p>
                      <small>
                        {s.owner} · {date(s.due)}
                        {s.depends &&
                          " · " +
                            t("前置", "After") +
                            " " +
                            steps.find((v) => v.id === s.depends)?.note}
                      </small>
                      {s.state === "done" &&
                      s.receipt?.action === "done" &&
                      s.receipt.valid &&
                      s.valid ? (
                        <details>
                          <summary>
                            {t("查看回执与依据", "View receipt and evidence")}
                          </summary>
                          <p>{s.receipt.note}</p>
                          {source(s.receipt)}
                          {source(s)}
                        </details>
                      ) : (
                        <>
                          {source(s)}
                          {s.receipt && (
                            <div>
                              {s.state === s.receipt.action
                                ? label(s.receipt.action)
                                : t(
                                    "历史回执，需重核",
                                    "Earlier receipt · recheck",
                                  )}{" "}
                              · {s.receipt.note}
                              {source(s.receipt)}
                            </div>
                          )}
                        </>
                      )}
                      {!!s.moves.length && (
                        <details>
                          <summary>
                            {t("期限变更", "Schedule changes")} ·{" "}
                            {s.moves.length}
                          </summary>
                          {s.moves.map((m) => (
                            <p key={m.at}>
                              {date(m.previous)} · {label(m.reason)} · {m.note}
                            </p>
                          ))}
                        </details>
                      )}
                      {s.can_move && !d.closed && s.state !== "done" && (
                        <div className={css.tools}>
                          {s.state !== "waiting" && (
                            <>
                              {button("done", s.id)}
                              {button("block", s.id)}
                            </>
                          )}
                          {button("reschedule", s.id)}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
                {steps.length > 1 && (
                  <button
                    className={css.back}
                    type="button"
                    onClick={() => focusSection("summary")}
                  >
                    <CommercialIcon
                      name="arrow"
                      size={15}
                      style={{ transform: "rotate(-90deg)" }}
                    />
                    {t("返回计划摘要", "Back to plan summary")}
                  </button>
                )}
              </article>
              <article data-section="value" tabIndex={-1}>
                <div className={css.bar}>
                  <h2>{t("价值与替代方案", "Value and alternatives")}</h2>
                  {!d.closed && button("target")}
                </div>
                {target ? (
                  <>
                    <b>
                      {target.current} → {target.goal} {label(target.unit)} · n=
                      {target.sample}
                    </b>
                    <p>{target.note}</p>
                    {source(target)}
                    {!d.closed && target.valid && button("compare")}
                  </>
                ) : (
                  <p>
                    {t(
                      "先明确客户希望改善的指标及样本范围。",
                      "Set a customer metric and sample scope before comparing.",
                    )}
                  </p>
                )}
                {trial && (
                  <>
                    <div className={css.comparison}>
                      <small>
                        {t("当次对照", "Comparison")} · {label(trial.unit)} · n=
                        {trial.sample}
                      </small>
                      <dl>
                        <div>
                          <dt>{t("我方", "Ours")}</dt>
                          <dd>{trial.ours}</dd>
                        </div>
                        <div>
                          <dt>{label(trial.alternative)}</dt>
                          <dd>{trial.theirs}</dd>
                        </div>
                        <div>
                          <dt>{t("当次目标", "Target at test")}</dt>
                          <dd>{trial.goal}</dd>
                        </div>
                      </dl>
                    </div>
                    <b>
                      {trial.met
                        ? t("达到目标", "Target met")
                        : t("未达目标", "Target missed")}{" "}
                      ·{" "}
                      {trial.delta === 0
                        ? t("持平", "Equal")
                        : trial.delta > 0
                          ? t("领先 ", "Ahead by ") + trial.delta
                          : t("落后 ", "Behind by ") + Math.abs(trial.delta)}
                    </b>
                    <p>{trial.limitation}</p>
                    {status("trial", trial)}
                  </>
                )}
              </article>
              <article data-section="forecast" tabIndex={-1}>
                <div className={css.bar}>
                  <h2>{t("本单预测", "Deal forecast")}</h2>
                  {sales && !d.closed && button("forecast")}
                </div>
                {forecast ? (
                  <>
                    <p>
                      {label(forecast.category)} · {date(forecast.closes)}
                    </p>
                    {status("forecast", forecast)}
                  </>
                ) : (
                  <p>
                    {t(
                      "由销售选择当前可申报的档位，经理独立复核。",
                      "Sales chooses an eligible category for separate manager review.",
                    )}
                  </p>
                )}
                {!!history.length && (
                  <details>
                    <summary>
                      {t("历史预测", "Previous forecasts")} · {history.length}
                    </summary>
                    {history.map((h) => (
                      <p key={h.at}>
                        {date(h.at)} · {label(h.category)} → {date(h.closes)} ·{" "}
                        {h.decision ? label(h.decision) : "—"}{" "}
                        {h.slipped && t("后续延期", "Slipped later")}
                      </p>
                    ))}
                  </details>
                )}
              </article>
            </>
          )}
          <details className={css.outcomes} open={d.patterns.length > 0}>
            <summary>
              {t("其他项目的复核经验", "Reviewed outcomes in other projects")} ·{" "}
              {d.patterns.length}
            </summary>
            <p className={css.detail}>
              {t(
                "最多核对同空间最近更新的 30 个其他计划，仅统计当前可读且经独立复核的已结项目。",
                "Up to 30 recently updated plans in this workspace. Only accessible, independently reviewed outcomes count.",
              )}
            </p>
            {d.patterns.length ? (
              d.patterns.map((x) => (
                <p key={x.stage + x.reason}>
                  <strong>
                    {label(x.stage)} · {label(x.reason)} × {x.count}
                  </strong>
                  <br />
                  {t("本单可追问", "Question for this deal")} ·{" "}
                  {prompts[x.reason]?.[i]}
                </p>
              ))
            ) : (
              <p>{t("暂无可用记录", "No eligible outcomes")}</p>
            )}
          </details>
        </>
      )}
    </section>
  );
}

function Evidence({
  spans,
  en,
  version,
}: {
  spans: Room["spans"];
  en: boolean;
  version: number;
}) {
  const [choice, select] = useState(spans.length === 1 ? spans[0].id : "");
  return (
    <>
      <label>
        {en ? "Project evidence" : "项目原文"} · v{version}
        <select
          name="span_id"
          required
          value={choice}
          onChange={(e) => select(e.target.value)}
        >
          <option disabled value="">
            {en ? "Select a passage" : "选择原文段落"}
          </option>
          {spans.map((s, k) => (
            <option key={s.id} value={s.id}>
              {k + 1} · {s.text.slice(0, 80)}
            </option>
          ))}
        </select>
      </label>
      {choice && (
        <blockquote className={css.quote} tabIndex={0}>
          {spans.find((s) => s.id === choice)?.text}
        </blockquote>
      )}
    </>
  );
}
