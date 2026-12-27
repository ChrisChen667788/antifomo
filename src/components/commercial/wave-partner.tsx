"use client";
import { useEffect, useEffectEvent, useState, useRef } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { canReview, buttonClass, secondaryClass } from "./ui";
import { useIdempotency } from "./use-commercial-action";
import css from "./wave-lab.module.css";
import styles from "./wave-partner.module.css";

type T = (zh: string, en: string) => string;
type Props = ProjectProps & { language?: "zh" | "en" };
type Temporary = {
  right: string;
  id: string;
  until: string;
  reviews: number;
  can_approve: boolean;
  state: "approved" | "pending" | "expired";
};
type Shared = { link: string; version: number; acknowledged: boolean };
type Audit = {
  audience: "host" | "partner";
  lot: string;
  events: {
    kind: string;
    side: string;
    at: string;
    version?: number;
    right?: string;
  }[];
};
type Row = {
  invite: string;
  host: boolean;
  issuer: string;
  enterprise: string;
  lot: string;
  until: string;
  status: "unbound" | "pending" | "active" | "revoked";
  can_bind: boolean;
  native?: string[];
  actions?: string[];
  temporary?: Temporary | null;
  template?: string;
  process?: string;
  recipient?: string;
  host_registration?: string;
  partner_registration?: string;
  file?: Shared;
  audit?: Audit;
};
type Snapshot = {
  revision: number;
  items: Row[];
  as_of: string;
  migration?: {
    legacy_lots: string[];
    books_checked: boolean;
    not_inherited: { lot: string; type: string; reference: string }[];
  };
};
type Opened = { body: string; version: number; checksum: string };
type Send = (action: string, params?: object) => void;
function time(iso: string, t: T) {
  return new Date(iso).toLocaleString(t("zh-CN", "en-GB"), {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
function registration(text: string) {
  return /^[A-Z]{2}:[A-Z0-9][A-Z0-9-]{1,70}$/.test(text);
}
function rights(t: T): Record<string, string> {
  return {
    read: t("查看", "Read"),
    report: t("报告", "Report"),
    price: t("报价", "Price"),
    claim: t("认领", "Claim"),
    supply: t("补件", "Supply"),
  };
}
function saveAudit(item: Audit) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(item, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "af-partner-" + item.audience + ".json";
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function Bind({ t, row, send }: { t: T; row: Row; send: Send }) {
  const [host, owner] = useState("");
  const [partner, recipient] = useState("");
  const [template, set] = useState("joint_bid");
  const [evidence, reference] = useState("");
  const [verified, check] = useState(false);
  const approved =
    verified &&
    registration(partner) &&
    registration(host) &&
    host !== partner &&
    !!evidence.trim();
  return (
    <section className={css.stack}>
      <h3>{t("核实双方法人", "Verify legal entities")}</h3>
      <p className={css.muted}>
        {t(
          "登记标识采用国家码和编号，如 GB:AB123。企业同名时逐一核实，编号冲突请先转人工。",
          "Use a country and registration number such as GB:AB123. Verify same-name companies separately. Resolve conflicts manually.",
        )}
      </p>
      <div className={css.fields}>
        <label>
          {t("主办方登记标识", "Host registration")}
          <input
            value={host}
            onChange={(e) => {
              owner(e.currentTarget.value.toUpperCase());
              check(false);
            }}
          />
        </label>
        <label>
          {t("伙伴登记标识", "Partner registration")}
          <input
            value={partner}
            onChange={(e) => {
              recipient(e.currentTarget.value.toUpperCase());
              check(false);
            }}
          />
        </label>
        <label>
          {t("协作模板", "Template")}
          <select
            value={template}
            onChange={(e) => {
              set(e.currentTarget.value);
              check(false);
            }}
          >
            <option value="joint_bid">{t("联合投标", "Joint bid")}</option>
            <option value="subcontract">{t("分包", "Subcontract")}</option>
          </select>
        </label>
        <label>
          {t("核验凭据编号", "Verification reference")}
          <input
            value={evidence}
            maxLength={120}
            onChange={(e) => {
              reference(e.currentTarget.value);
              check(false);
            }}
          />
        </label>
      </div>
      <p>
        {t("模板与当前邀请交集", "Template within invitation")} ·{" "}
        {row.native
          ?.filter((r) =>
            (template === "joint_bid"
              ? ["read", "claim", "supply"]
              : ["read", "report"]
            ).includes(r),
          )
          .map((r) => rights(t)[r])
          .join(" · ")}
      </p>
      <label className={styles.confirm}>
        <input
          type="checkbox"
          checked={verified}
          onChange={(e) => check(e.currentTarget.checked)}
        />
        {t(
          "已人工核验双方登记标识、受邀人和标包",
          "I verified both registrations, the recipient and lot",
        )}
      </label>
      <button
        type="button"
        className={buttonClass}
        disabled={!approved}
        onClick={() =>
          send("bind", {
            host_registration: host,
            partner_registration: partner,
            template,
            evidence_ref: evidence,
            verified,
          })
        }
      >
        {t("绑定此邀请", "Bind invitation")}
      </button>
    </section>
  );
}
function Scope({ t, row, send }: { t: T; row: Row; send: Send }) {
  const choices = (row.native || []).filter((k) => !row.actions?.includes(k));
  const [right, select] = useState(choices[0] || "");
  const [mins, duration] = useState("30");
  const [operation, choose] = useState(
    row.actions?.find((r) => r !== "read") || "",
  );
  const [ref, setRef] = useState("");
  const temporary = row.temporary;
  const labels = rights(t);
  return (
    <section className={css.stack}>
      <h3>
        {t("当前范围", "Current scope")} ·{" "}
        {row.actions?.map((a) => labels[a]).join(" · ")}
      </h3>
      <p className={css.muted}>
        {t(
          "仅控制本协作区的资料和履职记录。不会自动认领正式项目、发送报价或提交材料。",
          "Applies to this workspace and its action records only. No project claims, quotes or documents are submitted automatically.",
        )}
      </p>
      {temporary && (
        <div className={css.card}>
          <strong>
            {labels[temporary.right]} ·{" "}
            {temporary.state === "pending"
              ? t("待二次复核", "Second review needed")
              : temporary.state === "approved"
                ? t("临时授权生效", "Temporary approval")
                : t("已失效", "Inactive")}
          </strong>
          <small>
            {temporary.reviews}/2 · {time(temporary.until, t)}
          </small>
          {temporary.can_approve && (
            <button
              type="button"
              className={buttonClass}
              onClick={() => send("approve", { extension: temporary.id })}
            >
              {t("复核并批准", "Review and approve")}
            </button>
          )}
          {row.host && temporary.state !== "expired" && (
            <button
              type="button"
              className={secondaryClass}
              onClick={() => send("cancel", { extension: temporary.id })}
            >
              {t("取消临时授权", "Cancel temporary access")}
            </button>
          )}
        </div>
      )}
      {row.host &&
        choices.length > 0 &&
        (!temporary || temporary.state === "expired") && (
          <div className={css.fields}>
            <label>
              {t("临时权限", "Temporary right")}
              <select
                value={right}
                onChange={(e) => select(e.currentTarget.value)}
              >
                {choices.map((c) => (
                  <option key={c} value={c}>
                    {labels[c]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("有效分钟", "Valid minutes")}
              <input
                type="number"
                min="1"
                max="1440"
                value={mins}
                onChange={(e) => duration(e.currentTarget.value)}
              />
            </label>
            <button
              type="button"
              className={secondaryClass}
              disabled={!Number.isInteger(+mins) || +mins < 1 || +mins > 1440}
              onClick={() => send("request", { right, minutes: Number(mins) })}
            >
              {t("初审并申请", "Submit first review")}
            </button>
          </div>
        )}
      {!row.host && operation && (
        <div className={css.fields}>
          <label>
            {t("履职动作", "Action")}
            <select
              value={operation}
              onChange={(e) => choose(e.currentTarget.value)}
            >
              {row.actions
                ?.filter((k) => k !== "read")
                .map((k) => (
                  <option value={k} key={k}>
                    {labels[k]}
                  </option>
                ))}
            </select>
          </label>
          <label>
            {t("凭据编号，仅留摘要", "Reference, hash only")}
            <input
              maxLength={80}
              value={ref}
              onChange={(e) => setRef(e.currentTarget.value)}
            />
          </label>
          <button
            type="button"
            className={secondaryClass}
            disabled={!ref.trim()}
            onClick={() => send("record", { right: operation, reference: ref })}
          >
            {t("登记履职", "Record action")}
          </button>
        </div>
      )}
    </section>
  );
}
function Material({
  t,
  row,
  send,
  opened,
  clear,
}: {
  t: T;
  row: Row;
  send: Send;
  opened?: Opened;
  clear: () => void;
}) {
  const [text, edit] = useState("");
  const [reviewed, check] = useState(false);
  const file = row.file;
  const target = { link: file?.link, version: file?.version };
  return (
    <section className={css.stack}>
      <h3>{t("共享文本附件", "Shared text attachment")}</h3>
      {file ? (
        <div className={css.card}>
          <strong>
            v{file.version} ·{" "}
            {file.acknowledged
              ? t("已签收", "Acknowledged")
              : t("待签收", "Receipt pending")}
          </strong>
          {opened && (
            <>
              <pre className={styles.text}>{opened.body}</pre>
              <small>SHA-256 · {opened.checksum}</small>
            </>
          )}
          <div className={css.line}>
            <button
              type="button"
              className={secondaryClass}
              onClick={() => (opened ? clear() : send("open", target))}
            >
              {opened
                ? t("关闭正文", "Close text")
                : t("重新鉴权并查看", "Verify and open")}
            </button>
            {row.host ? (
              <button
                type="button"
                className={secondaryClass}
                onClick={() => send("withdraw", target)}
              >
                {t("撤回附件", "Withdraw file")}
              </button>
            ) : (
              !file.acknowledged && (
                <button
                  type="button"
                  className={buttonClass}
                  disabled={!opened}
                  onClick={() => send("ack", target)}
                >
                  {t("确认签收当前版本", "Acknowledge version")}
                </button>
              )
            )}
          </div>
        </div>
      ) : (
        <p>{t("没有可读附件", "No attachment available")}</p>
      )}
      {row.host && (
        <details>
          <summary>
            {file
              ? t("替换附件，原签收将失效", "Replace and reset receipt")
              : t("准备文本附件", "Prepare text attachment")}
          </summary>
          <div className={css.stack}>
            <label>
              {t(
                "仅粘贴经审查可共享的纯文本（最多 32 KB）",
                "Paste approved plain text only (up to 32 KB)",
              )}
              <textarea
                rows={5}
                maxLength={32000}
                value={text}
                onChange={(e) => {
                  edit(e.currentTarget.value);
                  check(false);
                }}
              />
            </label>
            <label className={styles.confirm}>
              <input
                type="checkbox"
                checked={reviewed}
                onChange={(e) => check(e.currentTarget.checked)}
              />
              {t(
                "确认此正文可供该标包伙伴读取",
                "Approved for this recipient and lot",
              )}
            </label>
            <button
              type="button"
              className={buttonClass}
              disabled={
                !text.trim() ||
                !reviewed ||
                new TextEncoder().encode(text).length > 32000
              }
              onClick={() => send("attach", { reviewed, text })}
            >
              {t("共享到此协作区", "Share in this workspace")}
            </button>
          </div>
        </details>
      )}
    </section>
  );
}
function Invitation({
  t,
  row,
  send,
  opened,
  clear,
}: {
  t: T;
  row: Row;
  send: Send;
  opened?: Opened;
  clear: () => void;
}) {
  const [reg, confirm] = useState("");
  const [revoke, withdraw] = useState(false);
  // Only a positive revocation event is permanent. Identity checks can recover.
  const suspended =
    row.host &&
    row.status === "revoked" &&
    !!row.audit &&
    !row.audit.events.some((e) => e.kind === "revoke");
  const states = {
    unbound: t("未绑定", "Not bound"),
    pending: t("待本人确认", "Pending acceptance"),
    active: t("协作中", "Active"),
    revoked: suspended
      ? t("暂停，待复核身份与授权", "Suspended pending review")
      : t("已回收", "Revoked"),
  };
  return (
    <article className={css.panel}>
      <h2>
        {row.lot} · {states[row.status]}
      </h2>
      <p>
        {row.issuer} → {row.enterprise} {row.recipient} · {time(row.until, t)}
      </p>
      {row.host_registration && (
        <small>
          {t("主办方", "Host")} · {row.host_registration}{" "}
          {row.partner_registration && " / " + row.partner_registration} ·{" "}
          {row.template === "joint_bid"
            ? t("联合投标", "Joint bid")
            : t("分包", "Subcontract")}
        </small>
      )}
      {suspended && (
        <p role="status">
          {t(
            "当前无法访问。身份或授权条件恢复后，原绑定与签收可能重新生效。要永久停止共享，请确认回收。",
            "Access is blocked. Reverification can reactivate this binding and its receipts. Revoke it to stop sharing permanently.",
          )}
        </p>
      )}
      {row.can_bind && <Bind {...{ t, row, send }} />}
      {!row.host && row.status === "pending" && (
        <>
          <label>
            {t("确认本企业登记标识", "Confirm your registration")}
            <input
              value={reg}
              onChange={(e) => confirm(e.currentTarget.value.toUpperCase())}
            />
          </label>
          <button
            type="button"
            className={buttonClass}
            disabled={!registration(reg)}
            onClick={() =>
              send("accept", { registration: reg, confirmed: true })
            }
          >
            {t("本人确认加入此标包", "Accept this lot")}
          </button>
        </>
      )}
      {row.status === "active" && (
        <>
          <Scope {...{ t, row, send }} />
          <Material {...{ t, row, send, opened, clear }} />
        </>
      )}
      {row.audit && (
        <button
          type="button"
          className={secondaryClass}
          onClick={() => send("audit")}
        >
          {row.host
            ? t("导出主办方审计", "Export host audit")
            : t("导出伙伴审计", "Export partner audit")}{" "}
          · {row.audit.events.length}
        </button>
      )}
      {row.host &&
        (suspended || ["active", "pending"].includes(row.status)) && (
          <details>
            <summary>{t("回收协作权限", "Revoke access")}</summary>
            <label className={styles.confirm}>
              <input
                type="checkbox"
                checked={revoke}
                onChange={(e) => withdraw(e.currentTarget.checked)}
              />
              {t(
                "关闭本协作区的邀请、临时权限与旧附件链接。新协作需重新邀请。",
                "End this workspace binding, temporary access and links. A new invitation will be required.",
              )}
            </label>
            <button
              type="button"
              className={secondaryClass}
              disabled={!revoke}
              onClick={() => send("revoke")}
            >
              {t("确认回收", "Confirm revocation")}
            </button>
          </details>
        )}
    </article>
  );
}
function Session(props: Props) {
  const { language, opportunity, token } = props;
  const t: T = (cn, en) => (language === "en" ? en : cn);
  const [data, show] = useState<Snapshot>();
  const [current, select] = useState("");
  const [opened, view] = useState<Opened>();
  const [busy, pending] = useState(false);
  const [error, message] = useState("");
  const controller = useRef<AbortController | null>(null);
  const key = useIdempotency();
  const chosen =
    data?.items.find((r) => r.invite === current) ?? data?.items[0];
  const url = projectPath(opportunity.id) + "/review-lab/partner";
  async function load(action?: string, params?: object) {
    if (controller.current || document.hidden) return;
    const call = new AbortController();
    controller.current = call;
    const body = {
      action,
      revision: data?.revision,
      params: { invite: chosen?.invite, ...params },
    };
    pending(true);
    message("");
    view(undefined);
    try {
      const result = await commercialRequest<Snapshot | Opened | Audit>(
        url,
        token,
        {
          ...(action ? sendJSON({ ...body, idempotency_key: key(body) }) : {}),
          signal: call.signal,
        },
      );
      if (call.signal.aborted || document.hidden) return;
      if ("items" in result) show(result);
      else if ("body" in result) view(result);
      else saveAudit(result);
    } catch (e) {
      if (call.signal.aborted) return;
      const status = e instanceof CommercialApiError ? e.status : 500;
      show(undefined);
      message(
        status === 409
          ? t(
              "版本或授权已变化。请核对登记冲突、审批人、权限期限，再刷新。",
              "Check the version, registration, approvers and expiry before refreshing.",
            )
          : status === 422
            ? t(
                "输入不符合要求，请刷新后核对。",
                "Invalid input. Refresh and check your entries.",
              )
            : t(
                "无法读取，请复核邀请、项目与材料权限。",
                "Check invitation, project and source access.",
              ),
      );
      if (status === 401) props.onExpired();
    } finally {
      if (!call.signal.aborted) {
        controller.current = null;
        pending(false);
      }
    }
  }
  const reload = useEffectEvent(() => {
    void load();
  });
  useEffect(() => {
    const clear = () => {
      controller.current?.abort();
      controller.current = null;
      show(undefined);
      view(undefined);
      message("");
      pending(false);
    };
    const visible = () => {
      clear();
      if (!document.hidden) reload();
    };
    reload();
    window.addEventListener("pagehide", clear);
    document.addEventListener("visibilitychange", visible);
    return () => {
      controller.current?.abort();
      controller.current = null;
      window.removeEventListener("pagehide", clear);
      document.removeEventListener("visibilitychange", visible);
    };
  }, []);
  useEffect(() => {
    if (!data?.items.length) return;
    const end = Math.min(
      ...data.items.flatMap((x) => [
        Date.parse(x.until),
        ...(x.temporary && x.temporary.state !== "expired"
          ? [Date.parse(x.temporary.until)]
          : []),
      ]),
    );
    const delay = Math.max(1000, end - Date.parse(data.as_of));
    if (!Number.isFinite(delay) || delay > 2147483647) return;
    const timer = window.setTimeout(() => {
      show(undefined);
      view(undefined);
      reload();
    }, delay);
    return () => window.clearTimeout(timer);
  }, [data]);
  useEffect(() => {
    if (!opened) return;
    const timer = window.setTimeout(() => {
      view(undefined);
      reload();
    }, 30000);
    return () => window.clearTimeout(timer);
  }, [opened]);
  return (
    <section className={css.root}>
      <div className={css.bar}>
        <span>
          {t(
            "需要项目审阅权、有效组织身份与本人邀请绑定。资料不会自动对外发送。",
            "Requires project review access, verified membership and an explicit invitation. No external sending.",
          )}
        </span>
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => load()}
        >
          {t("刷新权限", "Refresh access")}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {busy && <p role="status">{t("正在核对权限…", "Checking access…")}</p>}
      {data && !chosen && (
        <p role="status">
          {t(
            "当前没有可用邀请。请核对组织、项目、标包和有效期。",
            "No available invitation. Check your organisation, project, lot and expiry.",
          )}
        </p>
      )}
      {data && chosen && (
        <fieldset disabled={busy} className={css.stack}>
          {data.migration && (
            <details className={css.panel}>
              <summary>
                {t("旧授权暴露预览", "Legacy exposure")} ·{" "}
                {data.migration.legacy_lots.length} {t("个标包", "lots")}
              </summary>
              <p>
                {t(
                  "按当前可见范围估计。以下资料不会从旧空间继承。",
                  "Based on current visibility. These materials are not inherited.",
                )}
              </p>
              <p>{data.migration.legacy_lots.join(" · ")}</p>
              {!data.migration.books_checked && (
                <p>
                  {t(
                    "标书台账权限不足，资料清单不完整。",
                    "Bid records unavailable. Inventory is partial.",
                  )}
                </p>
              )}
              {data.migration.not_inherited.map((x) => (
                <p key={x.reference}>
                  {x.lot} ·{" "}
                  {x.type === "bid" ? t("标书", "Bid") : t("补件", "Request")} ·{" "}
                  {x.reference}
                </p>
              ))}
            </details>
          )}
          {data.items.length > 1 && (
            <label className={css.panel}>
              {t("选择邀请", "Select invitation")}
              <select
                value={chosen.invite}
                onChange={(e) => {
                  view(undefined);
                  select(e.currentTarget.value);
                }}
              >
                {data.items.map((i) => (
                  <option key={i.invite} value={i.invite}>
                    {i.lot} · {i.enterprise} ·{" "}
                    {i.recipient ?? i.invite.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <Invitation
            key={chosen.invite + ":" + data.revision}
            t={t}
            row={chosen}
            send={load}
            opened={opened}
            clear={() => view(undefined)}
          />
        </fieldset>
      )}
    </section>
  );
}
export function WavePartner(props: Props) {
  if (
    !canReview(props.space.role) ||
    props.space.space_id !== props.opportunity.space_id
  )
    return (
      <p role="status">
        {props.language === "en"
          ? "Project review access required."
          : "需具备本项目审阅权限。"}
      </p>
    );
  return (
    <Session
      key={JSON.stringify([
        props.token,
        props.userId,
        props.space.space_id,
        props.opportunity.id,
        props.opportunity.revision,
        props.space.role,
      ])}
      {...props}
    />
  );
}
