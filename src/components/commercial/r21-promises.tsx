"use client";

import { proseLanguage } from "./r39-content";
import { useState, useRef, useEffect, useId, type FormEvent } from "react";
import { FormCompletion } from "./r41-form-completion";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { type TeamPanelProps, failureText } from "./r21-shared";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import styles from "./r21-promises.module.css";
import {
  PromiseContinuity,
  formatInstant,
  type ReviewPlan,
} from "./promise-continuity";
import { RevisionReview, reviewImpact, type Policy } from "./revision-review";
import { ClauseReader } from "./clause-reader";
import { CommercialIcon } from "./icons";

const fields = {
  quote_ref: ["报价编号 / 版本", "Quote reference / edition"],
  amount: ["报价金额", "Amount"],
  payment: ["付款日期与条件", "Payment schedule and conditions"],
  clause: ["非标条款", "Non-standard clause"],
  objective: ["客户目标", "Customer outcome"],
  schedule: ["交付工期", "Delivery schedule"],
  exclusions: ["不含范围", "Exclusions"],
  acceptance: ["验收标准与凭据", "Acceptance criteria and proof"],
  customer_tasks: ["客户责任", "Customer obligations"],
  risk: ["遗留风险", "Open risks"],
  scope: ["签发适用范围", "Authorisation scope"],
};
const sections = ["finance", "legal", "delivery"] as const;
type Department = (typeof sections)[number];
const reviewField = {
  finance: "payment",
  legal: "clause",
  delivery: "acceptance",
} as const satisfies Record<Department, keyof typeof fields>;
const names: Record<string, string[]> = {
  legal: ["法务", "Legal"],
  finance: ["财务", "Finance"],
  delivery: ["交付", "Delivery"],
  empty: ["待提报", "New"],
  review: ["待会签", "Under review"],
  blocked: ["已退回", "Returned"],
  ready: ["待签发", "Ready to authorise"],
  issued: ["内部已签发", "Authorised internally"],
  stale: ["需重新核对", "Recheck required"],
  offered: ["待交付接手", "Awaiting delivery"],
  accepted: ["交付已接手", "Received by delivery"],
  returned: ["交付退回", "Rejected by delivery"],
  approve: ["通过", "Approve"],
  return: ["退回修改", "Request changes"],
  submit: ["提交会签", "Submit for review"],
  issue: ["签发当前版本", "Authorise this version"],
  withdraw: ["撤回会签", "Withdraw review"],
  offer: ["提交交付预审", "Request delivery handoff"],
  reject: ["退回指定项", "Return selected field"],
  receive: ["接手交付", "Accept handoff"],
  recall: ["撤回交接", "Recall handoff"],
  sign: ["登记客户签字", "Record customer signature"],
  pay: ["登记回款", "Record payment"],
  open: ["发起服务交接工单", "Open transition ticket"],
  shift: ["提请换班", "Request shift transfer"],
  cancel_shift: ["撤回换班", "Cancel transfer"],
  accept_shift: ["确认接班", "Take over shift"],
  return_shift: ["退回换班", "Decline transfer"],
  respond: ["登记首响", "Record first response"],
  wait: ["等待内部支持", "Wait for internal help"],
  resume: ["恢复办理", "Resume work"],
  resolve: ["提交复验", "Request verification"],
  verify: ["确认复验并关闭", "Confirm verification and close"],
  reopen: ["重新打开", "Reopen"],
  waiting: ["内部等待", "Waiting internally"],
  verifying: ["复验中", "Verifying"],
  closed: ["已关闭", "Closed"],
  contract: ["合同换版", "Contract changed"],
  project: ["项目变化", "Project changed"],
  expiry: ["超过有效期", "Expired"],
  evidence: ["原文更新", "Source changed"],
  ...fields,
};
type Pin = { id: string; revision: number };
type Contract = Pin & { ref: string; calendar: string; minutes: number };
type Terms = Record<keyof typeof fields, string> & {
  currency: string;
  quote: string;
  span_id: string;
  author: string;
  expiry: string;
  contract: Pin | null;
};
type Mark = {
  actor: string;
  revision: number;
  at: string;
  note?: string;
  decision?: string;
  department?: string;
  action: string;
};
type Ticket = {
  title: string;
  owner_id: string;
  state: string;
  pending: string | null;
  contract: Pin;
  current_revision: number;
  contract_ref: string;
  calendar: string;
  sla_minutes: number;
  contract_terms: { opens: string; closes: string; weekdays: number[] };
  events: Mark[];
  clocks: {
    remaining_minutes: number | null;
    charged_minutes: number;
    overdue: boolean;
    first_response_minutes: number | null;
    reopen_count: number;
    due_at: string | null;
  };
};
export type Board = {
  review_plan?: ReviewPlan | null;
  local_check_enabled?: boolean;
  local_runner_migrated?: boolean;
  review_fields?: Policy;
  revision: number;
  roles: string[];
  state: string;
  reason: string;
  usable: boolean;
  stage: string;
  members: { id: string; name: string; service: boolean }[];
  signal: {
    title: string;
    revision_id: string;
    version: number;
    spans: { id: string; text: string }[];
  };
  proposal: Terms | null;
  contracts: Contract[];
  reviews: Record<string, Mark>;
  release: Mark | null;
  handoff: (Mark & { status: string; field?: string; owner: string }) | null;
  signed: boolean;
  paid: boolean;
  receipts: Record<string, Mark>;
  ticket: Ticket | null;
  events: Mark[];
  linked_cases: {
    id: string;
    title: string;
    revision: number;
    state: string;
    charged_minutes: number;
  }[];
};
type Payload = Record<string, unknown>;
type Failure = { status: number; code: string };
const translate = (en: boolean) => (cn: string, english: string) =>
  en ? english : cn;
function valueOf(pin: Pin | null) {
  return pin ? pin.id + "#" + pin.revision : "";
}
function pinFor(value: string) {
  if (!value) return null;
  const [id, revision] = value.split("#");
  return { id, revision: Number(revision) };
}
const status = (en: boolean, key: string) => names[key]?.[en ? 1 : 0] ?? "—";

export function PromisesPanel(p: TeamPanelProps) {
  return (
    <Workspace
      key={[p.space.space_id, p.opportunity.id, p.userId, p.token].join("/")}
      {...p}
    />
  );
}

function Workspace(p: TeamPanelProps) {
  const { token, opportunity, lang, onExpired, onForbidden } = p;
  const path =
    "/api/commercial/opportunities/" + encodeURIComponent(opportunity.id);
  const en = lang === "en",
    tr = translate(en);
  const [b, show] = useState<Board>();
  const [error, warn] = useState<Failure>();
  const [busy, pending] = useState(false),
    [nonce, refresh] = useState(0),
    [dirty, touch] = useState(false);
  const [hidden, hide] = useState(false);
  const lock = useRef(false);
  const recheckWrite = useRef(false);
  const [verifyNotice, notify] = useState(false);
  const request = useRef<{ text: string; key: string } | null>(null);
  const release = useWorkspaceUnsaved(dirty);
  function fail(e: unknown) {
    const status = e instanceof CommercialApiError ? e.status : 0;
    const code = e instanceof CommercialApiError ? e.code : "";
    if (status === 401) onExpired();
    if (
      status === 401 ||
      (status === 403 && !code.startsWith("promise_")) ||
      status === 404 ||
      code === "promise_role"
    ) {
      request.current = null;
      show(undefined);
      touch(false);
      if (code === "source_access_denied") onForbidden("source");
    }
    warn({ status, code });
  }
  const failureHandler = useRef(fail);
  useEffect(() => {
    failureHandler.current = fail;
  });
  const seq = useRef(0);
  useEffect(() => {
    const generation = seq;
    let controller: AbortController | undefined;
    function load() {
      controller?.abort();
      if (document.hidden) {
        hide(true);
        // A successful write is not proof of current read access. Only an
        // authenticated read after the write may reveal the next revision.
        if (lock.current) {
          ++seq.current;
          recheckWrite.current = true;
          show(undefined);
          touch(false);
          notify(true);
        }
        return;
      }
      if (lock.current) return;
      const stamp = ++seq.current;
      controller = new AbortController();
      const { signal } = controller;
      commercialRequest<Board>(path + "/promises", token, { signal })
        .then((value) => {
          if (signal.aborted || stamp !== seq.current) return;
          show(value);
          hide(false);
          warn(undefined);
        })
        .catch((e) => {
          if (!signal.aborted && stamp === seq.current)
            failureHandler.current(e);
        });
    }
    const timer = setTimeout(load, 0);
    document.addEventListener("visibilitychange", load);
    return () => {
      clearTimeout(timer);
      controller?.abort();
      document.removeEventListener("visibilitychange", load);
      generation.current++;
    };
  }, [path, token, nonce]);
  function reload() {
    if (
      dirty &&
      !window.confirm(
        tr("放弃本页未保存内容？", "Discard your unsaved changes?"),
      )
    )
      return;
    show(undefined);
    touch(false);
    warn(undefined);
    refresh((x) => x + 1);
  }
  async function submit(fields: Payload, contract = false) {
    if (lock.current || !b || hidden || document.hidden) return;
    notify(false);
    const stamp = ++seq.current;
    lock.current = true;
    pending(true);
    warn(undefined);
    try {
      const cmd = contract
        ? { ...fields, expected_revision: 0 }
        : {
            ...fields,
            expected_revision: b.revision,
            signal_revision: b.signal.revision_id,
          };
      const text = JSON.stringify(cmd);
      if (request.current?.text !== text)
        request.current = { text, key: crypto.randomUUID() };
      const response = await commercialRequest<Board>(
        path + (contract ? "/service-contracts" : "/promises"),
        token,
        {
          method: "POST",
          body: JSON.stringify({
            ...cmd,
            idempotency_key: request.current.key,
          }),
        },
      );
      if (seq.current !== stamp) return;
      request.current = null;
      if (contract) {
        // Preserve the proposal form while refreshing the list of registered contracts.
        refresh((x) => x + 1);
      } else {
        release();
        touch(false);
        show(response);
        hide(false);
      }
    } catch (e) {
      if (seq.current === stamp) fail(e);
    } finally {
      lock.current = false;
      pending(false);
      if (recheckWrite.current) {
        recheckWrite.current = false;
        if (!document.hidden) refresh((v) => v + 1);
      }
    }
  }
  return (
    <section className={styles.panel}>
      <div className={styles.heading}>
        <h2>{tr("会签与履约", "Reviews & delivery")}</h2>
        <button type="button" disabled={busy} onClick={reload}>
          {tr("重新核对", "Reload")}
        </button>
      </div>
      {error && (
        <p role="alert">
          {error.code === "promise_quote"
            ? tr(
                "请从所选段落摘录原文。",
                "Use an exact quotation from the selected passage.",
              )
            : error.code === "promise_rejected_field"
              ? tr(
                  "请修改被退回的字段。",
                  "Correct the field that delivery returned.",
                )
              : error.code === "promise_role"
                ? tr(
                    "当前项目未授予办理岗位。",
                    "You do not hold a participating role on this project.",
                  )
                : failureText(lang, error.status)}
        </p>
      )}
      {verifyNotice && b && !hidden && !error && (
        <p role="status">
          {tr(
            "已重新读取，重试前请核对最新办理记录。",
            "Reloaded. Check the latest activity before retrying.",
          )}
        </p>
      )}
      {!b && !error && (
        <p role="status">{tr("读取当前版本…", "Loading current revision…")}</p>
      )}
      {b && (
        <div hidden={hidden} onChange={() => touch(true)}>
          <BoardEditor
            key={JSON.stringify([b.revision, b.signal.revision_id, b.roles])}
            {...{
              b,
              submit,
              busy,
              discard: () => {
                if (
                  dirty &&
                  !window.confirm(
                    tr(
                      "放弃未保存的会签修订？",
                      "Discard unsaved changes to these terms?",
                    ),
                  )
                )
                  return false;
                touch(false);
                release();
                return true;
              },
              en,
              user: p.userId,
              reader:
                hidden || busy ? null : (
                  <ClauseReader
                    key={[
                      b.revision,
                      b.signal.revision_id,
                      b.state,
                      b.roles.join(),
                    ].join("/")}
                    board={b}
                    en={en}
                    token={token}
                    endpoint={path + "/promises/clause-check"}
                    onAccessError={fail}
                  />
                ),
              canCreate: p.space.role === "editor" || p.space.role === "owner",
            }}
          />
        </div>
      )}
    </section>
  );
}

type Props = {
  b: Board;
  reader: React.ReactNode;
  submit: (fields: Payload, contract?: boolean) => Promise<void>;
  busy: boolean;
  en: boolean;
  user: string;
  canCreate: boolean;
  discard: () => boolean;
};
// An issued proposal, a delivery receipt and a customer signature are
// independent facts. An older handoff cannot make a stale quote valid.
function Commitments({ b, en }: Pick<Props, "b" | "en">) {
  const tr = translate(en);
  const issued = b.state === "issued" && b.usable && !!b.release;
  const stale = b.state === "stale";
  const handoff = b.handoff?.status;
  const receipt = (present: boolean) =>
    present ? tr("已登记", "Recorded") : tr("未登记", "Not recorded");
  const entries = [
    [
      tr("内部签发", "Authorisation"),
      issued
        ? tr("已签发", "Issued")
        : stale
          ? tr("需重核", "Recheck")
          : tr("未签发", "Not issued"),
      issued ? "done" : stale ? "warning" : "open",
    ],
    [
      tr("交付交接", "Handoff"),
      handoff ? status(en, handoff) : tr("尚未提交", "Not offered"),
      handoff === "accepted"
        ? "done"
        : handoff === "returned"
          ? "warning"
          : "open",
    ],
    [
      tr("客户签字", "Signature"),
      receipt(b.signed),
      b.signed ? "done" : "open",
    ],
    [
      tr("回款凭据", "Payment record"),
      receipt(b.paid),
      b.paid ? "done" : "open",
    ],
  ];
  return (
    <ul
      aria-label={tr("商业承诺与回执", "Commitments and receipts")}
      className={styles.commitments}
    >
      {entries.map(([title, value, state]) => (
        <li key={title} data-receipt={state}>
          <CommercialIcon
            name={
              state === "done"
                ? "check"
                : state === "warning"
                  ? "warning"
                  : "clock"
            }
            size={15}
          />
          <span>{title}</span> <b>{value}</b>
        </li>
      ))}
    </ul>
  );
}

function BoardEditor({
  b,
  reader,
  submit,
  busy,
  en,
  user,
  canCreate,
  discard,
}: Props) {
  const tr = translate(en),
    label = (key: string) => status(en, key);
  const is = (role: string) => b.roles.includes(role);
  const p = b.proposal,
    h = b.handoff,
    t = b.ticket;
  const own = p?.author === user;
  const edit = (!h || h.status === "returned") && (is("sales") || is("sa"));
  const member = (id: string) =>
    b.members.find((m) => m.id === id)?.name ?? tr("离岗成员", "Former member");
  const [editing, change] = useState(edit && !p);
  const [note, write] = useState("");
  const [field, choose] = useState("acceptance");
  const [target, route] = useState("");
  const [pin, select] = useState(valueOf(p?.contract ?? null));
  const used = Object.values(b.reviews).find((r) => r.actor === user);
  const options = b.contracts.map((c) => (
    <option key={c.id} value={valueOf(c)}>
      {c.ref} · v{c.revision} · {c.minutes} min ·{" "}
      {c.calendar === "custom" ? tr("约定时段", "Working hours") : "24×7"}
    </option>
  ));
  const send = (action: string, more: Payload = {}, text?: string) => (
    <button
      type="button"
      key={action + String(more.department ?? "") + String(more.decision ?? "")}
      disabled={busy || note.trim().length < 2}
      onClick={() => submit({ action, note, ...more })}
    >
      {text ?? label(action)}
    </button>
  );
  const info = (r: Mark) => (
    <small>
      {member(r.actor)} · v{r.revision} · {r.note}
    </small>
  );
  const service =
    is("service") && h?.status === "accepted" && b.stage === "won";
  const current = t?.owner_id === user;
  const date = (s: string) => formatInstant(s, en);
  const canAct = !!p && !editing;
  const actionArea = useRef<HTMLElement>(null);
  const jump = useRef<HTMLButtonElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const revise = useRef<HTMLButtonElement>(null);
  const evidence = useRef<HTMLDetailsElement>(null);
  const noteField = useRef<HTMLTextAreaElement>(null);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const reviewOrigin = useRef<HTMLButtonElement | null>(null);
  const ticketHeading = useRef<HTMLHeadingElement>(null);
  const [inspection, inspect] = useState<{
    role: Department;
    origin: HTMLButtonElement;
    wasOpen: boolean;
  }>();
  // Open the actual submitted term, not an editable copy. Restore both
  // the originating control and the user's disclosure state on return.
  function inspectField(role: Department, origin: HTMLButtonElement) {
    const details = evidence.current;
    if (!details) return;
    inspect({ role, origin, wasOpen: inspection?.wasOpen ?? details.open });
    details.open = true;
    focusArea(
      details.querySelector<HTMLElement>(
        '[data-term-field="' + reviewField[role] + '"]',
      ),
    );
  }
  function backToReview() {
    if (!inspection) return;
    if (evidence.current) evidence.current.open = inspection.wasOpen;
    focusArea(
      inspection.origin.isConnected ? inspection.origin : reviewHeading.current,
    );
    inspect(undefined);
  }
  function focusArea(element: HTMLElement | null) {
    element?.focus({ preventScroll: true });
    element?.scrollIntoView?.({ block: "start" });
  }
  const approved = sections.filter(
    (role) => b.reviews[role]?.decision === "approve",
  ).length;
  const priority = (role: Department) =>
    b.reviews[role]?.decision === "return"
      ? 0
      : b.reviews[role]?.decision === "approve"
        ? 2
        : 1;
  const reviewOrder = [...sections].sort(
    (left, right) => priority(left) - priority(right),
  );
  const [pendingOnly, setPendingOnly] = useState(false);
  const reviewsId = useId();
  const outstanding = approved < sections.length;
  const narrowReviews = outstanding && approved > 0 && pendingOnly;
  const returned = sections.some((role) => priority(role) === 0);
  // Short, completed reviews fit in the receipt. Prioritise pending/returned
  // departments and keep verbose notes out of the path to the next action.
  const inlineNotes =
    approved === sections.length &&
    sections.every((role) => {
      const text = b.reviews[role]?.note ?? "";
      return text.length <= 48 && !/[\r\n]/.test(text);
    });
  const snapshot = p && (
    <dl className={styles.snapshot}>
      <div>
        <dt>{label("amount")}</dt>
        <dd className={styles.price}>
          <span>{p.currency}</span> <b>{p.amount}</b>
        </dd>
      </div>
      <div>
        <dt>{label("quote_ref")}</dt>
        <dd>{p.quote_ref}</dd>
      </div>
      <div>
        <dt>{tr("有效期至", "Valid until")}</dt>
        <dd>
          <time dateTime={p.expiry}>{date(p.expiry)}</time>
        </dd>
      </div>
      <div>
        <dt>{label("scope")}</dt>
        <dd>{p.scope}</dd>
      </div>
    </dl>
  );
  const continuity = <PromiseContinuity b={b} en={en} member={member} />;
  return (
    <>
      <article className={styles.overview}>
        <div className={styles.heading}>
          <h3
            ref={heading}
            tabIndex={-1}
            className={styles.phase}
            data-state={b.state}
          >
            <CommercialIcon
              name={
                b.state === "issued"
                  ? "check"
                  : b.state === "blocked" || b.state === "stale"
                    ? "warning"
                    : "clock"
              }
              size={18}
            />
            {label(b.state)} · v{b.revision}
          </h3>
          {canAct && (
            <button
              className={styles.jump}
              type="button"
              ref={jump}
              onClick={() => {
                reviewOrigin.current = null;
                focusArea(actionArea.current);
              }}
            >
              {tr("前往办理", "Go to actions")}{" "}
              <CommercialIcon name="arrow" size={16} />
            </button>
          )}
        </div>
        {b.reason && <p role="status">{label(b.reason)}</p>}
        {p && outstanding && (
          <button
            type="button"
            className={styles.outstanding}
            data-priority={returned ? "returned" : "pending"}
            onClick={() => focusArea(reviewHeading.current)}
          >
            <CommercialIcon name={returned ? "return" : "clock"} size={16} />
            <span>
              {reviewOrder
                .filter((role) => b.reviews[role]?.decision !== "approve")
                .map(
                  (role) =>
                    label(role) +
                    " · " +
                    (b.reviews[role]
                      ? tr("待修改", "Returned")
                      : tr("待复核", "Pending")),
                )
                .join("　")}
            </span>
            <CommercialIcon name="chevron" size={15} />
          </button>
        )}
        <span className={styles.notice}>
          {tr(
            "仅供内部核对，不发送报价。",
            "For internal review only. No quote is sent.",
          )}
        </span>
        {p && (
          <>
            {canAct && t && t.state !== "closed" && (
              <button
                type="button"
                className={styles.serviceLink}
                data-overdue={t.clocks.overdue}
                onClick={(event) => {
                  reviewOrigin.current = event.currentTarget;
                  focusArea(ticketHeading.current);
                }}
              >
                <CommercialIcon
                  name={t.clocks.overdue ? "warning" : "ticket"}
                  size={17}
                />
                <span>
                  {t.clocks.overdue
                    ? tr("工单超时", "Overdue ticket")
                    : tr("服务工单", "Service ticket")}
                  {t.clocks.remaining_minutes != null &&
                    !t.clocks.overdue &&
                    tr(" · 剩余 ", " · Remaining ") +
                      t.clocks.remaining_minutes +
                      " min"}
                  {t.pending && tr(" · 待接班", " · Shift pending")}
                </span>
                <CommercialIcon name="chevron" size={15} />
              </button>
            )}
            {!outstanding && snapshot}
            {continuity}
            {!outstanding && <Commitments b={b} en={en} />}
            <div className={styles.approvals}>
              <h3 tabIndex={-1} ref={reviewHeading}>
                {tr("部门会签", "Department reviews")}
              </h3>
              <span>
                {tr("已通过", "Approved")} {approved} / {sections.length}
              </span>
              {outstanding && approved > 0 && (
                <button
                  type="button"
                  className={styles.reviewScope}
                  aria-controls={reviewsId}
                  aria-pressed={narrowReviews}
                  onClick={() => setPendingOnly(!narrowReviews)}
                >
                  <CommercialIcon name={narrowReviews ? "check" : "filter"} size={15} />
                  {tr("只看未通过部门", "Outstanding reviews only")} · {sections.length - approved}
                </button>
              )}
            </div>
            <div className={styles.steps} id={reviewsId}>
              {reviewOrder.filter(role =>
                !narrowReviews || b.reviews[role]?.decision !== "approve",
              ).map((role) => (
                <div
                  key={role}
                  data-department={role}
                  data-decision={b.reviews[role]?.decision ?? "pending"}
                >
                  <strong>
                    {canAct ? (
                      <button
                        type="button"
                        className={styles.fieldLink}
                        onClick={(event) =>
                          inspectField(role, event.currentTarget)
                        }
                      >
                        {label(role)}{" "}
                        <span>
                          {role === "legal"
                            ? tr("非标条款", "Clause")
                            : role === "finance"
                              ? tr("付款条件", "Payment")
                              : tr("验收标准", "Acceptance")}
                        </span>
                        <CommercialIcon name="chevron" size={14} />
                      </button>
                    ) : (
                      label(role)
                    )}
                  </strong>
                  {b.reviews[role] ? (
                    <>
                      <p>
                        <CommercialIcon
                          name={
                            b.reviews[role].decision === "approve"
                              ? "check"
                              : "return"
                          }
                          size={14}
                        />
                        {b.reviews[role].decision === "approve"
                          ? tr("已通过", "Approved")
                          : tr("待修改", "Returned")}
                      </p>
                      {b.reviews[role].decision === "approve" &&
                      !inlineNotes ? (
                        <small>
                          {member(b.reviews[role].actor)} · v
                          {b.reviews[role].revision}
                        </small>
                      ) : (
                        info(b.reviews[role])
                      )}
                    </>
                  ) : (
                    <p>
                      <CommercialIcon name="clock" size={14} />
                      {tr("待复核", "Pending")}
                    </p>
                  )}
                </div>
              ))}
            </div>
            {approved > 0 && !inlineNotes && (
              <details className={styles.comments}>
                <summary>
                  {tr("查看通过意见", "Approval notes")} · {approved}
                </summary>
                {sections.map(
                  (role) =>
                    b.reviews[role]?.decision === "approve" && (
                      <div key={role} className={styles.mark}>
                        <span>{label(role)}</span>
                        {info(b.reviews[role])}
                      </div>
                    ),
                )}
                {canAct && (
                  <button
                    type="button"
                    className={styles.jump}
                    disabled={busy}
                    onClick={(event) => {
                      reviewOrigin.current = event.currentTarget;
                      focusArea(noteField.current);
                    }}
                  >
                    {tr("跳到办理意见", "Continue to decision note")}
                    <CommercialIcon name="arrow" size={15} />
                  </button>
                )}
              </details>
            )}
            {outstanding && snapshot}
            {outstanding && <Commitments b={b} en={en} />}
          </>
        )}
        <p className={styles.source}>
          <CommercialIcon name="review" size={16} />
          <span>
            {b.signal.title} · v{b.signal.version}
          </span>
        </p>
        {p && (
          <>
            <blockquote tabIndex={0} lang={proseLanguage(p.quote)} dir="auto">{p.quote}</blockquote>
            {!editing && reader}
            <details
              ref={evidence}
              onToggle={(event) => {
                if (!event.currentTarget.open) inspect(undefined);
              }}
            >
              <summary>
                {tr(
                  "查看付款条件、承诺及验收范围",
                  "Review payment, scope and acceptance",
                )}
              </summary>
              <dl className={styles.facts}>
                {Object.keys(fields).map((k) => (
                  <div
                    key={k}
                    data-term-field={k}
                    tabIndex={-1}
                    data-inspecting={
                      inspection && reviewField[inspection.role] === k
                    }
                  >
                    <dt>{label(k)}</dt>
                    <dd>
                      {p[k as keyof typeof fields]}
                      {inspection && reviewField[inspection.role] === k && (
                        <button
                          type="button"
                          className={styles.fieldLink}
                          onClick={backToReview}
                        >
                          <CommercialIcon
                            name="arrow"
                            size={14}
                            style={{ transform: "rotate(180deg)" }}
                          />
                          {tr("返回", "Back to ") +
                            label(inspection.role) +
                            tr("会签", " review")}
                        </button>
                      )}
                    </dd>
                  </div>
                ))}
              </dl>
              <button
                type="button"
                className={styles.jump}
                onClick={() => {
                  if (!evidence.current) return;
                  evidence.current.open = false;
                  focusArea(evidence.current.querySelector("summary"));
                }}
              >
                {tr("收起并返回核对项", "Collapse and return to checklist")}
              </button>
              {p.contract && (
                <p>
                  {tr("合同", "Contract")} ·{" "}
                  {b.contracts.find((c) => c.id === p.contract?.id)?.ref} · v
                  {p.contract.revision}
                </p>
              )}
            </details>
            {b.release && (
              <div className={styles.mark}>
                <span>{tr("签发人", "Authorised by")}</span>
                {info(b.release)}
              </div>
            )}
          </>
        )}
        {!p && !edit && (
          <p>
            {tr(
              "等待销售或售前提交例外单。",
              "Waiting for sales or presales to submit terms.",
            )}
          </p>
        )}
        {h && (
          <div className={styles.mark}>
            <span>{label(h.status)}</span>
            <small>
              {tr("责任人", "Owner")} {member(h.owner)}{" "}
              {h.field && " · " + label(h.field)} · {h.note}
            </small>
          </div>
        )}
        {edit && p && !editing && (
          <button
            type="button"
            ref={revise}
            disabled={busy || !!note}
            onClick={() => {
              change(true);
              requestAnimationFrame(() =>
                focusArea(
                  heading.current
                    ?.closest("article")
                    ?.querySelector("form select") as HTMLSelectElement | null,
                ),
              );
            }}
          >
            {tr("修订会签内容", "Revise terms")}
          </button>
        )}
        {edit && editing && (
          <Proposal
            {...{ b, submit, en, busy, options, user }}
            cancel={
              p
                ? () => {
                    if (!discard()) return;
                    change(false);
                    requestAnimationFrame(() => focusArea(revise.current));
                  }
                : undefined
            }
          />
        )}
      </article>
      {canAct && (
        <article className={styles.actionArea} ref={actionArea} tabIndex={-1}>
          <div className={styles.heading}>
            <h3>{tr("本次办理", "Take action")}</h3>
            <button
              type="button"
              className={styles.jump}
              onClick={() => {
                const origin = reviewOrigin.current;
                focusArea(
                  origin?.isConnected && !origin.closest("details:not([open])")
                    ? origin
                    : jump.current,
                );
                reviewOrigin.current = null;
              }}
            >
              <CommercialIcon
                name="arrow"
                size={15}
                style={{ transform: "rotate(-90deg)" }}
              />
              {tr("返回会签摘要", "Back to review")}
            </button>
          </div>
          {(t || b.linked_cases.length > 1) && (
            <button
              type="button"
              className={styles.noteJump}
              onClick={() => focusArea(noteField.current)}
            >
              {tr("定位办理意见", "Jump to decision note")}
              <CommercialIcon name="arrow" size={15} />
            </button>
          )}
          {h?.status === "accepted" && (
            <>
              <p className={styles.mark}>
                {tr("客户签字", "Customer signature")} ·{" "}
                {b.signed
                  ? info(b.receipts.sign)
                  : tr("未登记", "Not recorded")}
              </p>
              <p className={styles.mark}>
                {tr("回款", "Payment")} ·{" "}
                {b.paid ? info(b.receipts.pay) : tr("未登记", "Not recorded")}
              </p>
              {b.stage !== "won" && (
                <p>
                  {tr(
                    "赢单后可登记签字、回款和服务工单。",
                    "Record signatures, payments and service tickets after the deal is won.",
                  )}
                </p>
              )}
            </>
          )}
          {t && (
            <div className={styles.ticket} data-overdue={t.clocks.overdue}>
              <h3 ref={ticketHeading} tabIndex={-1}>
                {t.title} ·{" "}
                {t.state === "open" ? tr("处理中", "Open") : label(t.state)}
              </h3>
              <p>
                {t.contract_ref} · v{t.contract.revision} · {t.sla_minutes} min
                ·{" "}
                {t.calendar === "24x7"
                  ? "24×7"
                  : t.contract_terms.opens +
                    "–" +
                    t.contract_terms.closes +
                    " UTC+8"}
              </p>
              {t.current_revision !== t.contract.revision && (
                <p role="status">
                  {tr(
                    "合同已有新版，计时仍按开单版本。",
                    "Terms changed. The original service clock is preserved.",
                  )}
                </p>
              )}
              <p>
                {tr("责任人", "Owner")} · {member(t.owner_id)}{" "}
                {t.pending &&
                  " → " + member(t.pending) + " " + tr("待接班", "pending")}
              </p>
              <p>
                {tr("累计计时", "Charged")} {t.clocks.charged_minutes} min ·{" "}
                {tr("剩余", "Remaining")} {t.clocks.remaining_minutes ?? "—"}{" "}
                min · {tr("重开", "Reopened")} {t.clocks.reopen_count}
              </p>
              <p data-overdue={t.clocks.overdue}>
                {tr("服务截止", "Service deadline")} ·{" "}
                {t.clocks.due_at ? date(t.clocks.due_at) : "—"}{" "}
                {t.clocks.overdue && tr("已超时", "Overdue")}
              </p>
            </div>
          )}
          {b.linked_cases.map((c) => (
            <p key={c.id}>
              {tr("同合同服务工单", "Service case under the same contract")} ·{" "}
              {c.title} · v{c.revision} · {c.charged_minutes} min
            </p>
          ))}
          <label>
            {tr("办理意见或凭据编号", "Decision note or receipt reference")}
            <textarea
              ref={noteField}
              maxLength={600}
              value={note}
              disabled={busy}
              onChange={(e) => write(e.target.value)}
              placeholder={tr(
                "请填写原因、回执编号或交给下一班的事项",
                "Enter a reason, receipt reference or next shift’s instructions",
              )}
            />
          </label>
          <div className={styles.noteStatus}>
            <span>
              {note.trim().length < 2
                ? tr(
                    "办理前请填写至少 2 个字符。",
                    "Enter at least 2 characters before acting.",
                  )
                : ""}
            </span>
            <span>{note.length} / 600</span>
          </div>
          <div className={styles.actions}>
            {!h &&
              ["review", "blocked", "ready"].includes(b.state) &&
              !own &&
              sections.map(
                (job) =>
                  is(job) &&
                  (!used || used.department === job) && (
                    <div key={job}>
                      {!b.reviews[job] &&
                        send(
                          "review",
                          { department: job, decision: "approve" },
                          label(job) + " · " + label("approve"),
                        )}
                      {b.reviews[job]?.decision !== "return" &&
                        send(
                          "review",
                          { department: job, decision: "return" },
                          label(job) + " · " + label("return"),
                        )}
                    </div>
                  ),
              )}
            {!h &&
              is("manager") &&
              !own &&
              !used &&
              b.state === "ready" &&
              send("issue")}
            {!h && ((own && edit) || is("manager")) && send("withdraw")}
            {!h && own && edit && b.usable && send("offer")}
            {h?.status === "offered" && !own && is("delivery") && (
              <>
                {b.usable && send("receive")}
                <label>
                  {tr("退回项", "Field to return")}
                  <select
                    value={field}
                    onChange={(e) => choose(e.target.value)}
                  >
                    {[
                      "acceptance",
                      "schedule",
                      "objective",
                      "exclusions",
                      "customer_tasks",
                      "risk",
                    ].map((x) => (
                      <option key={x} value={x}>
                        {label(x)}
                      </option>
                    ))}
                  </select>
                </label>
                {send("reject", { field })}
              </>
            )}
            {h &&
              h.status !== "returned" &&
              !t &&
              !b.signed &&
              !b.paid &&
              (own || is("manager")) &&
              send("recall")}
            {h?.status === "accepted" && b.stage === "won" && (
              <>
                {!b.signed && (is("delivery") || is("legal")) && send("sign")}
                {!b.paid && is("finance") && send("pay")}
                {service && !t && (
                  <>
                    <label>
                      {tr("服务合同", "Service contract")}
                      <select
                        value={pin}
                        disabled={!!p.contract}
                        onChange={(e) => select(e.target.value)}
                      >
                        <option value="">
                          {tr("选择登记合同", "Select a registered contract")}
                        </option>
                        {options}
                      </select>
                    </label>
                    {pin && send("open", { contract: pinFor(pin) })}
                  </>
                )}
              </>
            )}
            {service && t && (
              <>
                {current &&
                  t.state === "open" &&
                  t.clocks.first_response_minutes == null &&
                  send("respond")}
                {current && t.state === "open" && send("wait")}
                {current && t.state === "waiting" && send("resume")}
                {current &&
                  ["waiting", "open"].includes(t.state) &&
                  send("resolve")}
                {current &&
                  t.state === "verifying" &&
                  !t.pending &&
                  send("verify")}
                {current &&
                  ["closed", "verifying"].includes(t.state) &&
                  send("reopen")}
                {(current || is("manager")) &&
                  t.state !== "closed" &&
                  (t.pending ? (
                    send("cancel_shift")
                  ) : (
                    <>
                      <label>
                        {tr("接班同事", "Incoming service owner")}
                        <select
                          value={target}
                          onChange={(e) => route(e.target.value)}
                        >
                          <option value="">
                            {tr("选择接班人", "Choose a colleague")}
                          </option>
                          {b.members
                            .filter((m) => m.service && m.id !== t.owner_id)
                            .map((m) => (
                              <option value={m.id} key={m.id}>
                                {m.name}
                              </option>
                            ))}
                        </select>
                      </label>
                      {target && send("shift", { owner_id: target })}
                    </>
                  ))}
                {t.pending === user && (
                  <>
                    {send("accept_shift")}
                    {send("return_shift")}
                  </>
                )}
              </>
            )}
          </div>
        </article>
      )}
      {canCreate && !note && !p && (
        <details>
          <summary>
            {tr(
              "登记服务合同（提交会签前）",
              "Register a service contract before review",
            )}
          </summary>
          <Register key={b.contracts.length} {...{ en, busy, submit }} />
        </details>
      )}
      {b.events.length > 0 && (
        <details className={styles.history}>
          <summary>{tr("最近办理记录", "Recent activity")}</summary>
          {[...b.events].reverse().map((e) => (
            <p key={e.revision}>
              v{e.revision} · {date(e.at)} · {member(e.actor)} ·{" "}
              {e.department
                ? label(e.department) + " · " + label(e.decision!)
                : label(e.action)}
              　{e.note}
            </p>
          ))}
        </details>
      )}
    </>
  );
}

const priceKeys = ["quote_ref", "amount", "payment", "clause"] as const;
const scopeKeys = [
  "objective", "schedule", "exclusions", "acceptance",
  "customer_tasks", "risk", "scope",
] as const;
const currencies = ["CNY", "GBP", "SGD", "USD", "EUR"];
const amountPattern = "(?:[1-9][0-9]{0,11}(?:[.][0-9]{1,2})?|0[.](?:[1-9][0-9]?|0[1-9]))";
const amountRule = new RegExp("^" + amountPattern + "$");

function Proposal({
  b,
  en,
  busy,
  submit,
  options,
  user,
  cancel,
}: Pick<Props, "b" | "en" | "busy" | "submit" | "user"> & {
  options: React.ReactNode;
  cancel?: () => void;
}) {
  const tr = translate(en),
    p = b.proposal,
    spans = b.signal.spans;
  const selected = p ? spans.find((s) => s.id === p.span_id) : spans[0];
  const [span, setSpan] = useState(selected?.id ?? "");
  const [quote, setQuote] = useState(
    p?.span_id === selected?.id
      ? (p?.quote ?? "")
      : (selected?.text.slice(0, 600) ?? ""),
  );
  const formId = useId();
  const fieldId = (key: string) => formId + "-" + key;
  const pricing = useRef<HTMLInputElement>(null);
  const delivery = useRef<HTMLTextAreaElement>(null);
  const excerpt = useRef<HTMLTextAreaElement>(null);
  const current = spans.find((s) => s.id === span);
  const match =
    !!current &&
    quote.trim().length >= 2 &&
    current.text.includes(quote.trim());
  const expiry =
    p && Number.isFinite(Date.parse(p.expiry))
      ? new Date(p.expiry).toISOString().slice(0, 16)
      : "";
  const form = useRef<HTMLFormElement>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const changed: string[] = [];
  if (p) {
    if (user !== p.author) changed.push("author");
    if (b.reason === "evidence") changed.push("signal_revision");
    if (b.reason === "project" && b.stage !== "lost")
      changed.push("account_id");
    if (p.span_id !== span) changed.push("span_id");
    if (p.quote !== quote.trim()) changed.push("quote");
    for (const [key, value] of Object.entries(edits)) {
      const previous =
        key === "contract"
          ? valueOf(p.contract)
          : key === "expiry"
            ? expiry
            : p[key as keyof Terms];
      if (value.trim() !== previous) changed.push(key);
    }
  }
  const orphan =
    !!p?.contract &&
    !b.contracts.some((c) => valueOf(c) === valueOf(p.contract));
  const needsContract = orphan && edits.contract === undefined;
  const returnedField = p && reviewImpact(b, changed).required;
  const blocked =
    !!p &&
    (needsContract ||
      !!returnedField ||
      (b.review_fields && changed.length === 0));
  function focus(key: string) {
    const target =
      key === "quote"
        ? excerpt.current
        : key === "span_id"
          ? form.current?.querySelector("select")
          : form.current?.elements.namedItem(key);
    if (target instanceof HTMLElement) {
      target.focus({ preventScroll: true });
      target.scrollIntoView?.({ block: "center" });
    }
  }
  // Only the 15 required controls count. A stale optional contract, a returned
  // term or a mismatched quote still offers a correction, even at 15/15.
  const requiredKeys = ["span_id", "quote", "currency", ...priceKeys, "expiry", ...scopeKeys] as const;
  const labels: Record<string, string> = {
    span_id: tr("依据段落", "Evidence passage"),
    quote: tr("原文摘录", "Exact quotation"),
    currency: tr("币种", "Currency"),
    expiry: tr("有效期至（UTC）", "Valid until (UTC)"),
    contract: tr("服务合同版本", "Service contract revision"),
  };
  const currentValue = (key: typeof requiredKeys[number]) => {
    if (key === "span_id") return current?.id ?? "";
    if (key === "quote") return quote;
    if (key === "expiry") return edits.expiry ?? expiry;
    const value = edits[key] ?? p?.[key] ?? "";
    return key === "currency" && !currencies.includes(value) ? "" : value;
  };
  const missing = requiredKeys.filter((key) => !currentValue(key).trim());
  const amount = currentValue("amount");
  const badAmount = !!amount && !amountRule.test(amount);
  const correction =
    (!current && "span_id") || (!match && "quote") ||
    (needsContract && "contract") || (badAmount && "amount") || returnedField;
  const next = correction || missing[0];
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!match || blocked) return;
    if (next) {
      focus(next);
      return;
    }
    const fields = Object.fromEntries(new FormData(e.currentTarget));
    return submit({
      action: "submit",
      terms: {
        ...fields,
        contract: pinFor(String(fields.contract)),
        expiry:
          p && fields.expiry === expiry
            ? p.expiry
            : String(fields.expiry) + ":00Z",
        quote,
        span_id: span,
      },
    });
  }
  return (
    <form
      ref={form}
      onSubmit={save}
      className={styles.proposal}
      onChange={(event) => {
        const target = event.target;
        if (
          target instanceof HTMLInputElement ||
          target instanceof HTMLTextAreaElement ||
          target instanceof HTMLSelectElement
        ) {
          const { name, value } = target;
          if (name) setEdits((old) => ({ ...old, [name]: value }));
        }
      }}
    >
      <fieldset disabled={busy}>
        <legend>
          {tr("核对原文与非标条件", "Verify source and exception terms")}
        </legend>
        <nav
          className={styles.sections}
          aria-label={tr("定位修订项", "Find a terms field")}
        >
          <button type="button" onClick={() => pricing.current?.focus()}>
            {tr("报价付款", "Pricing")}
          </button>
          <button type="button" onClick={() => delivery.current?.focus()}>
            {tr("验收标准", "Acceptance")}
          </button>
          {cancel && (
            <button type="button" onClick={cancel}>
              {tr("取消修订", "Cancel revision")}
            </button>
          )}
        </nav>
        <FormCompletion
          en={en}
          filled={requiredKeys.length - missing.length}
          total={requiredKeys.length}
          disabled={busy}
          target={next ? {
            id: fieldId(next),
            label: labels[next] ?? status(en, next),
            correction: !!correction,
            jump: () => focus(next),
          } : undefined}
        />
        <label>
          {labels.span_id}
          <select
            id={fieldId("span_id")}
            aria-invalid={!current || undefined}
            value={span}
            required
            onChange={(e) => {
              const id = e.target.value;
              setSpan(id);
              setQuote(
                spans.find((s) => s.id === id)?.text.slice(0, 600) ?? "",
              );
            }}
          >
            {!!p && !selected && (
              <option value="" disabled>
                {tr(
                  "原段落已失效，请重新选择依据",
                  "Original passage unavailable. Select a replacement.",
                )}
              </option>
            )}
            {spans.map((s, i) => (
              <option key={s.id} value={s.id}>
                {i + 1} · {s.text.slice(0, 75)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {labels.quote}
          <textarea
            id={fieldId("quote")}
            aria-invalid={!match || undefined}
            aria-describedby={!match ? fieldId("quote-error") : undefined}
            ref={excerpt}
            value={quote}
            required
            maxLength={600}
            onChange={(e) => setQuote(e.target.value)}
          />
        </label>
        {!match && (
          <p id={fieldId("quote-error")} role="alert">
            {tr(
              "请从所选段落摘录原文。",
              "Use an exact quotation from the selected passage.",
            )}
          </p>
        )}
        <h3>{tr("报价与付款", "Pricing and payment")}</h3>
        <div className={styles.inputs}>
          <label>
            {labels.currency}
            <select id={fieldId("currency")} name="currency" defaultValue={p?.currency || ""} required>
              <option value="">
                {tr("请选择原币种", "Choose original currency")}
              </option>
              {currencies.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          {priceKeys.map((key) => (
            <div key={key}>
              <label>
                {status(en, key)}
                <input
                  id={fieldId(key)}
                  aria-invalid={key === "amount" && badAmount || undefined}
                  aria-describedby={key === "amount" && badAmount ? fieldId("amount-error") : undefined}
                  ref={key === "quote_ref" ? pricing : undefined}
                  required
                  name={key}
                  minLength={key === "amount" ? 1 : 2}
                  maxLength={600}
                  defaultValue={p?.[key]}
                  inputMode={key === "amount" ? "decimal" : undefined}
                  pattern={key === "amount" ? amountPattern : undefined}
                />
              </label>
              {key === "amount" && badAmount && (
                <small id={fieldId("amount-error")} className={styles.hint}>
                    {tr(
                      "请输入正金额，整数最多 12 位，小数最多 2 位，如 1200.50。",
                      "Use a positive amount with up to 12 digits and 2 decimals, e.g. 1200.50.",
                    )}
                </small>
              )}
            </div>
          ))}
          <label>
            {labels.expiry}
            <input
              id={fieldId("expiry")}
              required
              name="expiry"
              type="datetime-local"
              defaultValue={expiry}
            />
          </label>
        </div>
        <h3>{tr("交付边界与验收", "Delivery scope and acceptance")}</h3>
        <div className={styles.longFields}>
          {scopeKeys.map((key) => (
            <label key={key}>
              {status(en, key)}
              <textarea
                id={fieldId(key)}
                ref={key === "acceptance" ? delivery : undefined}
                name={key}
                required
                rows={2}
                minLength={2}
                maxLength={600}
                defaultValue={p?.[key]}
              />
            </label>
          ))}
          <label>
            {labels.contract}
            <select
              id={fieldId("contract")}
              aria-invalid={needsContract || undefined}
              aria-describedby={needsContract ? fieldId("contract-error") : undefined}
              name="contract"
              defaultValue={valueOf(p?.contract ?? null)}
            >
              {orphan && (
                <option disabled value={valueOf(p?.contract ?? null)}>
                  {tr(
                    "旧版本不可用，请重新选择",
                    "Previous revision unavailable. Choose again.",
                  )}
                </option>
              )}
              <option value="">
                {tr(
                  "签发范围不含合同",
                  "Contract not included in authorisation",
                )}
              </option>
              {options}
            </select>
          </label>
        </div>
        {needsContract && (
          <p id={fieldId("contract-error")} role="alert">
            {tr(
              "合同版本已不可用，请明确选择新版或不含合同。",
              "Select a current revision or explicitly exclude the contract.",
            )}
          </p>
        )}
        <RevisionReview
          b={b}
          en={en}
          changes={changed}
          label={(key) => status(en, key)}
          focus={focus}
        />
        <div className={styles.actions}>
          <button
            className="primary"
            type="submit"
            disabled={!match || blocked}
          >
            {tr("提交会签", "Submit for review")}
          </button>
          <button
            type="button"
            className={styles.jump}
            onClick={() => excerpt.current?.focus()}
          >
            {tr("回看摘录", "Back to quotation")}
          </button>
        </div>
      </fieldset>
    </form>
  );
}

function Register({ en, busy, submit }: Pick<Props, "en" | "busy" | "submit">) {
  const tr = translate(en);
  function register(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const d = Object.fromEntries(new FormData(e.currentTarget));
    return submit(
      {
        contract_ref: d.contract_ref,
        calendar: d.calendar,
        sla_minutes: Number(d.minutes),
        pause_while_waiting: false,
      },
      true,
    );
  }
  return (
    <form onSubmit={register}>
      <fieldset disabled={busy}>
        <label>
          {tr("合同编号", "Contract reference")}
          <input name="contract_ref" required maxLength={120} />
        </label>
        <label>
          {tr("约定时段", "Service hours")}
          <select name="calendar">
            <option value="24x7">24×7</option>
            <option value="custom">
              {tr("周一至周五", "Monday to Friday")} 09:00–18:00 UTC+8
            </option>
          </select>
        </label>
        <label>
          {tr("时限（分钟）", "Target in minutes")}
          <input name="minutes" type="number" required min={1} max={525600} />
        </label>
        <p>
          {tr(
            "内部等待持续计时。登记后可在上方选择新合同。",
            "Internal waits count. Select the registered contract above.",
          )}
        </p>
        <button type="submit">{tr("登记新合同", "Register contract")}</button>
      </fieldset>
    </form>
  );
}
