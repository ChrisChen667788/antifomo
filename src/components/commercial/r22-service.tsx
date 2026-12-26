"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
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
import styles from "./r22-service.module.css";

function stamp(when?: string | null) {
  return when
    ? new Date(when).toISOString().slice(0, 19).replace("T", " ") + " UTC"
    : "—";
}
function local(i: number) {
  return (cn: string, en: string) => (i ? en : cn);
}

function Details({ e, i }: { e: History; i: number }) {
  const t = local(i);
  return (
    <li>
      <strong>{actions[e.action][i]}</strong>
      {" · "}
      {e.by || t("原成员", "Former member")}
      <small>
        {stamp(e.at)}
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

function Row({ item, i }: { item: Case; i: number }) {
  const t = local(i),
    c = item.clocks;
  return (
    <>
      <div className={styles.line}>
        <h3>{item.title}</h3>
        <span className={item.attention === "late" ? styles.alert : styles.sub}>
          {states[item.state][i]} · {urgency[item.attention][i]}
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
          <dt>{t("首响", "First response")}</dt>
          <dd>
            {c.first_response_minutes == null
              ? stamp(c.response_due_at)
              : c.first_response_minutes + " min"}
          </dd>
        </div>
        <div>
          <dt>{t("处理余量", "SLA remaining")}</dt>
          <dd>
            {c.remaining_minutes == null ? "—" : c.remaining_minutes + " min"}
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
      <div className={styles.box}>
        <strong>
          {item.received
            ? t("销售已接收续约依据", "Sales handoff accepted")
            : item.reviewed
              ? t("续约依据已复核，待销售接收", "Reviewed, awaiting sales")
              : item.risk.length
                ? t("本单续约前需核实", "Check before renewal")
                : t("待负责人复核续约依据", "Awaiting lead review")}
        </strong>
        <p>{item.risk.map((r) => risks[r][i]).join(" · ")}</p>
        <small>
          {t(
            "仅限所选工单。记录不能替代客户签署、续约决定或已核实的投资回报。",
            "Selected case only. Entries do not prove customer sign-off, a renewal decision or realised ROI.",
          )}
        </small>
      </div>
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
          </summary>
          <ol className={styles.history}>
            {item.history.map((e) => (
              <Details key={e.at + e.action} e={e} i={i} />
            ))}
          </ol>
        </details>
      )}
      <details>
        <summary>
          {t("最近的正式工单状态", "Recent formal case events")}
        </summary>
        <ol className={styles.history}>
          {item.events.map((e, k) => (
            <li key={k}>
              {actions[e.action as Action]?.[i] ?? states[e.state][i]} ·{" "}
              {stamp(e.at)}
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
  const request = useCallback(
    async (body?: Record<string, unknown>, decision?: Action) => {
      if (document.hidden) return;
      const rev = ++version.current;
      lock(true);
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
        if (board.selected) select(board.selected);
        choose(undefined);
        change(false);
        release();
        if (decision) previous.current = null;
        done(decision);
      } catch (err) {
        if (rev !== version.current) return;
        const code = err instanceof CommercialApiError ? err.status : 500;
        warn(code);
        if (code === 401) auth.current.onExpired();
        if (
          code === 403 &&
          err instanceof CommercialApiError &&
          err.code === "source_access_denied"
        )
          auth.current.onForbidden("source");
        if (code === 401 || code === 403 || code === 404) {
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
  const row = data?.cases.find((x) => x.id === selection) ?? data?.cases[0];
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!data || !action || busy || (!row && action !== "open")) return;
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
    if (
      (fields.start &&
        fields.end &&
        Date.parse(String(fields.start)) >= Date.parse(String(fields.end))) ||
      Object.values(fields).includes("")
    ) {
      warn(422);
      return;
    }
    const value = JSON.stringify(fields);
    if (previous.current?.value !== value)
      previous.current = { value, key: crypto.randomUUID() };
    void request({ ...fields, idempotency_key: previous.current.key }, action);
  }
  function edit(a: Action) {
    choose(a);
    done(undefined);
    warn(0);
    requestAnimationFrame(() => formTitle.current?.focus());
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
    <article className={styles.panel} aria-busy={busy}>
      <div className={styles.line}>
        <h2>{t("验收与服务", "Acceptance & service")}</h2>
        <button type="button" disabled={locked} onClick={() => void request()}>
          {busy ? t("正在核对…", "Checking…") : t("刷新", "Refresh")}
        </button>
      </div>
      {data && (
        <>
          <small>
            {t("服务端快照", "Server snapshot")} · {stamp(data.observed_at)}
          </small>
          <div className={styles.line}>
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
          <div className={styles.tools}>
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
                disabled={locked}
                onClick={() => edit("open")}
              >
                {actions.open[i]}
              </button>
            )}
          </div>
          {row && (
            <>
              <label>
                {t(
                  "同合同可见工单，紧急在前",
                  "Visible contract cases, least time first",
                )}{" "}
                · {data.cases.length}
                <select
                  value={row.id}
                  disabled={locked}
                  onChange={(e) => {
                    select(e.target.value);
                    done(undefined);
                    warn(0);
                  }}
                >
                  {data.cases.map((c) => (
                    <option key={c.id} value={c.id}>
                      {states[c.state][i]} · {c.title} · {c.id.slice(0, 8)}
                    </option>
                  ))}
                </select>
              </label>
              {action !== "open" && (
                <>
                  <Row item={row} i={i} />
                  {!action && (
                    <div className={styles.tools}>
                      {row.actions.map((a) => (
                        <button
                          key={a}
                          disabled={busy}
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
          {!row && !action && !data.missing.length && (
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
              onChange={() => change(true)}
              className={styles.form}
            >
              <h3 tabIndex={-1} ref={formTitle}>
                {actions[action][i]}
              </h3>
              {hints[action] && <small>{hints[action][i]}</small>}
              <Extra action={action} i={i} board={data} />
              <label>
                {t("说明与依据", "Notes and evidence")}
                <textarea name="note" maxLength={600} required />
              </label>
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
                  disabled={busy || error === 409}
                >
                  {t("确认登记", "Confirm record")}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    choose(undefined);
                    change(false);
                    release();
                    warn(0);
                  }}
                >
                  {t("取消", "Cancel")}
                </button>
              </div>
            </form>
          )}
        </>
      )}
      {error !== 0 && (
        <p role="alert" className={styles.alert}>
          {failureText(lang, error)}{" "}
          {error === 409 && action
            ? t("请取消后刷新。", "Cancel and refresh.")
            : ""}
        </p>
      )}
      {saved && (
        <p role="status">
          {actions[saved][i]} · {t("已登记", "Recorded")}
        </p>
      )}
    </article>
  );
}

export function ServicePanel(p: TeamPanelProps) {
  return (
    <Panel
      key={[p.space.space_id, p.opportunity.id, p.userId].join("/")}
      {...p}
    />
  );
}
