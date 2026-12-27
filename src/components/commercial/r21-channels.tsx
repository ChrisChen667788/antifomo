"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { type Language, type TeamPanelProps, failureText } from "./r21-shared";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { useIdempotency } from "./use-commercial-action";
import {
  caption,
  money,
  timeAt,
  type Process,
  type Board,
  type Referral,
} from "./r21-channels-data";
import styles from "./r21-channels.module.css";
import { CommercialIcon } from "./icons";

type Command = Record<string, unknown>;
type Save = (body: Command, form?: string) => void;
type Dirty = (form: string) => void;
const codePattern = "[A-Za-z0-9][A-Za-z0-9._\\-]{1,63}";
function fields(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  return (name: string) => String(form.get(name) ?? "").trim();
}

export function ChannelsPanel(props: TeamPanelProps) {
  return (
    <ProjectChannels
      key={[
        props.userId,
        props.space.space_id,
        props.opportunity.id,
        props.token,
      ].join("/")}
      {...props}
    />
  );
}

function ProjectChannels({
  opportunity,
  token,
  lang,
  onForbidden,
  onExpired,
  userId,
}: TeamPanelProps) {
  const [board, set] = useState<Board>();
  const [error, fail] = useState<{ status: number; code: string }>();
  const [sample, preview] = useState<Process>();
  const previewArea = useRef<HTMLDivElement>(null);
  const previewTrigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!sample) return;
    previewArea.current?.focus({ preventScroll: true });
    previewArea.current?.scrollIntoView?.({ block: "nearest" });
  }, [sample]);
  function closePreview() {
    preview(undefined);
    previewTrigger.current?.focus();
  }
  const [busy, pending] = useState(false);
  const [dirty, mark] = useState<string[]>([]);
  const [formVersion, reset] = useState(0);
  const [stale, invalidate] = useState(false);
  const [confirmation, confirm] = useState<string>();
  const idempotency = useIdempotency();
  const en = lang === "en",
    t = (key: string) => caption(key, lang);
  const release = useWorkspaceUnsaved(dirty.length > 0);
  const signal = useRef<AbortController | null>(null);
  const path =
    "/api/commercial/opportunities/" +
    encodeURIComponent(opportunity.id) +
    "/channels";
  const clear = useCallback(() => {
    set(undefined);
    preview(undefined);
    mark([]);
    confirm(undefined);
    pending(false);
  }, []);
  const load = useCallback(
    async (ocid?: string, body?: Command) => {
      signal.current?.abort();
      const active = (signal.current = new AbortController());
      pending(true);
      fail(undefined);
      try {
        if (ocid) {
          preview(undefined);
          const value = await commercialRequest<Process>(
            path + "/uk/" + encodeURIComponent(ocid),
            token,
            { signal: active.signal },
          );
          if (!active.signal.aborted) preview(value);
        } else {
          const value = await commercialRequest<Board>(path, token, {
            signal: active.signal,
            ...(body ? { method: "POST", body: JSON.stringify(body) } : {}),
          });
          if (!active.signal.aborted) {
            set(value);
            preview(undefined);
            mark([]);
            release();
            confirm(undefined);
            reset((v) => v + 1);
            invalidate(false);
          }
        }
      } catch (err) {
        if (active.signal.aborted) return;
        const status = err instanceof CommercialApiError ? err.status : 0;
        const code = err instanceof CommercialApiError ? err.code : "";
        if ([401, 403, 404].includes(status)) {
          clear();
          if (status === 401) onExpired();
          else if (code === "source_access_denied") onForbidden("source");
        }
        if (code === "fts_changed" || code === "fts_partial")
          preview(undefined);
        fail({ status, code });
      } finally {
        if (!active.signal.aborted) pending(false);
      }
    },
    [path, token, onExpired, onForbidden, release, clear],
  );
  useEffect(() => {
    function refresh() {
      if (document.hidden) {
        signal.current?.abort();
        clear();
        return;
      }
      void load();
    }
    const timer = setTimeout(refresh, 0);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      clearTimeout(timer);
      signal.current?.abort();
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [load, clear]);
  useEffect(() => {
    if (!board) return;
    const deadlines = [
      ...board.referrals
        .filter((r) => !r.issue)
        .map((r) => Date.parse(r.expires)),
      ...(board.uk?.current
        .filter((x) => x.decision === "screen")
        .map((x) => Date.parse(x.deadline!)) ?? []),
    ];
    const wait = Math.min(
      120000,
      ...deadlines.map((d) => Math.max(d - Date.now(), 0)),
    );
    const timer = setTimeout(() => invalidate(true), wait);
    return () => clearTimeout(timer);
  }, [board]);
  const edit: Dirty = (name) =>
    mark((current) => (current.includes(name) ? current : [...current, name]));
  function permit(form?: string) {
    return (
      !dirty.some((k) => k !== form) ||
      window.confirm(
        en
          ? "Discard unsaved changes in other fields?"
          : "放弃其他未保存的输入吗？",
      )
    );
  }
  const save: Save = (body, form) => {
    if (!board || busy || !permit(form)) return;
    const cmd = {
      ...body,
      expected_revision: board.revision,
      signal_revision: board.signal_revision,
    };
    void load(undefined, { ...cmd, idempotency_key: idempotency(cmd) });
  };
  const operational = board?.roles.some((v) =>
    ["partner", "manager", "sales"].includes(v),
  );
  const canConfigure =
    operational &&
    !board?.uk &&
    !board?.referrals.some((r) => !["withdrawn", "declined"].includes(r.state));
  const market = board?.market,
    config = market && board?.markets[market];
  const zone = config?.zone ?? "UTC";
  return (
    <section
      className={"r21-page " + styles.channel}
      aria-label={en ? "Markets and partners" : "地区与伙伴"}
      aria-busy={busy}
    >
      <div className="r21-line">
        <h2>{en ? "Markets and partners" : "地区与伙伴"}</h2>
        <button
          disabled={busy}
          onClick={() => {
            if (permit()) void load();
          }}
        >
          {en ? "Refresh status" : "刷新状态"}
        </button>
      </div>
      {error && (
        <p role="alert">{t(error.code) ?? failureText(lang, error.status)}</p>
      )}
      {busy && (
        <span role="status">
          {en ? "Checking the latest record…" : "正在核对最新记录…"}
        </span>
      )}
      {stale && (
        <p role="status">
          {en
            ? "This snapshot has expired. Refresh status before acting."
            : "当前快照已过期，请刷新状态后办理。"}
        </p>
      )}
      {board && (
        <fieldset disabled={busy} key={formVersion}>
          <article className={styles.market}>
            <h3>
              {market
                ? t(market)
                : en
                  ? "Choose the project market"
                  : "选择项目地区"}
            </h3>
            {config && (
              <p className={styles.zone}>
                {zone} · {config.currency} ·{" "}
                {en ? "Source currency retained." : "保留原始币种。"}
              </p>
            )}
            {config?.checks && (
              <p className={styles.checks}>
                {t(config.procurement)} · {t(config.deployment)}
                <br />
                {en ? "Verify before proceeding" : "跟进前核对"} ·{" "}
                {config.checks.map(t).join(" / ")}
              </p>
            )}
            {canConfigure && (
              <>
                {!market && (
                  <p className="r21-muted">
                    {en
                      ? "Choose the time zone, source currency and procurement checks for this project. Selecting a market saves the setting."
                      : "地区决定时区、原始币种和采购核对方式。选择后立即保存。"}
                  </p>
                )}
                <div
                  className={styles.regions}
                  data-configured={!!market}
                  role="group"
                  aria-label={en ? "Project market" : "项目地区"}
                >
                  {(["SG", "GB"] as const).map((m) => {
                    const region = board.markets[m];
                    return (
                      <div key={m}>
                        <button
                          type="button"
                          disabled={market === m}
                          aria-pressed={market === m}
                          onClick={() => save({ action: "region", market: m })}
                        >
                          {t(m)}
                          <CommercialIcon
                            name={market === m ? "check" : "chevron"}
                            size={16}
                          />
                        </button>
                        {!market && region && (
                          <>
                            <span>
                              {region.zone} · {region.currency}
                            </span>
                            {region.procurement && (
                              <strong>{t(region.procurement)}</strong>
                            )}
                          </>
                        )}
                      </div>
                    );
                  })}
                </div>
              </>
            )}
            {!market && !canConfigure && (
              <p>
                {en
                  ? "Ask a sales, partner or manager role to select the market."
                  : "请项目销售、伙伴或负责人选择地区。"}
              </p>
            )}
            <p className="r21-muted">
              {en
                ? "Internal records only. No partner messages, external acceptance or registration."
                : "仅供内部协作，不自动向伙伴发消息、接受邀请或登记成交。"}
            </p>
          </article>
          {market === "GB" && (
            <article>
              <h3>
                Find a Tender ·{" "}
                {en ? "Read-only procurement history" : "只读采购沿革"}
              </h3>
              {board.quota && (
                <p className="r21-muted" role="status">
                  {board.quota.reason === "limited"
                    ? en ? "Provider paused requests" : "来源限流"
                    : en ? "Query in progress" : "共享查询进行中"}
                  {" · "}
                  {board.quota.owner === "self"
                    ? en ? "You" : "本人"
                    : en ? "Another operator" : "其他操作人"}
                  {" · "}
                  {en ? "Retry after " : "可重试时间 "}
                  {timeAt(board.quota.until, zone, lang)}
                </p>
              )}
              {operational && (
                <form
                  className={styles.ocid}
                  onChange={() => {
                    preview(undefined);
                    edit("query");
                  }}
                  onSubmit={(e) => {
                    const read = fields(e);
                    void load(read("ocid"));
                  }}
                >
                  <label>
                    {en
                      ? "Public procurement ID (OCID)"
                      : "公开采购过程编号（OCID）"}
                    <input
                      name="ocid"
                      required
                      pattern="ocds-[a-z0-9]{6}-[a-zA-Z0-9\-]{1,65}"
                      readOnly={!!board.uk}
                      defaultValue={board.uk?.ocid ?? ""}
                      placeholder="ocds-h6vhtk-000000"
                    />
                  </label>
                  <p className="r21-muted">
                    {en
                      ? "Preview and link each read the UK public service using this ID only. Never enter a private reference."
                      : "预览和关联各向英国公开服务读取一次，只发送该公开编号。请勿输入内部编号。"}
                  </p>
                  <button ref={previewTrigger}>
                    {en ? "Preview public notices" : "预览公开公告"}
                  </button>
                </form>
              )}
              {sample && (
                <div
                  className={styles.preview}
                  ref={previewArea}
                  role="region"
                  tabIndex={-1}
                  aria-label={en ? "Public notice preview" : "公告预览"}
                  onKeyDown={(e) => {
                    if (e.key === "Escape" && !e.defaultPrevented) {
                      e.preventDefault();
                      closePreview();
                    }
                  }}
                >
                  <strong>
                    {en ? "Preview · not saved" : "预览 · 尚未保存"}
                  </strong>
                  <History process={sample} lang={lang} stale={false} />
                  <div className="r21-line">
                    <button
                      className="primary"
                      disabled={!sample.notices.length}
                      onClick={() =>
                        save(
                          {
                            action: "link",
                            ocid: sample.ocid,
                            fingerprint: sample.fingerprint,
                          },
                          "query",
                        )
                      }
                    >
                      {en ? "Confirm and link" : "确认关联"}
                    </button>
                    <button type="button" onClick={closePreview}>
                      {en ? "Close preview" : "关闭预览"}
                    </button>
                  </div>
                </div>
              )}
              {board.uk && (
                <>
                  <p className="r21-muted">
                    {en ? "Saved snapshot · checked" : "已存快照 · 核对时间"}{" "}
                    {timeAt(board.checked_at, zone, lang)}
                  </p>
                  <History process={board.uk} lang={lang} stale={stale} />
                </>
              )}
            </article>
          )}
          {market && operational && (
            <article>
              <h3>{en ? "New partner invitation" : "新伙伴邀请"}</h3>
              <p className="r21-muted">
                {en
                  ? "Use partner and invitation codes only. Leave customer names, contact details and documents in the source system."
                  : "仅填伙伴代号和邀请编号。客户名称、联系方式和材料留在原系统。"}
              </p>
              <form
                onChange={() => edit("invite")}
                onSubmit={(event) => {
                  const read = fields(event);
                  save(
                    {
                      action: "invite",
                      network: read("network"),
                      partner: read("partner"),
                      reference: read("reference"),
                      permission: read("permission"),
                      expires: read("expires") + read("offset"),
                      lot: read("lot") ? read("lot").slice(1) : null,
                    },
                    "invite",
                  );
                }}
              >
                <div className={styles.invitation}>
                  <label>
                    {en ? "Channel" : "转介渠道"}
                    <select name="network">
                      {["direct", "microsoft", "aws"].map((n) => (
                        <option key={n} value={n}>
                          {t(n)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {en ? "Partner code" : "伙伴代号"}
                    <input
                      name="partner"
                      pattern={codePattern}
                      placeholder="PT-12"
                      required
                    />
                  </label>
                  <label>
                    {en ? "Invitation reference" : "邀请编号"}
                    <input
                      name="reference"
                      pattern={codePattern}
                      placeholder="REF-248"
                      required
                    />
                  </label>
                  <label>
                    {en ? "Expires locally" : "邀请到期时间"}
                    <input name="expires" type="datetime-local" required />
                  </label>
                  <label>
                    {en ? "Offset on expiry date" : "到期当天的时差"}
                    <select
                      name="offset"
                      defaultValue={market === "SG" ? "+08:00" : ""}
                      required
                    >
                      <option value="">
                        {en ? "Check daylight saving time" : "请核实夏令时"}
                      </option>
                      {[
                        "+00:00",
                        "+01:00",
                        "+08:00",
                        "+09:00",
                        "+05:30",
                        "-04:00",
                        "-05:00",
                        "-07:00",
                        "-08:00",
                      ].map((offset) => (
                        <option value={offset} key={offset}>
                          UTC{offset}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {en ? "Disclosure limit" : "披露上限"}
                    <select name="permission">
                      <option value="internal">{t("internal")}</option>
                      <option value="status_only">{t("status_only")}</option>
                    </select>
                  </label>
                  {board.uk && (
                    <label>
                      {en ? "Scope" : "适用范围"}
                      <select name="lot">
                        <option value="">
                          {en
                            ? "Standalone referral · no lot"
                            : "独立转介 · 不涉及标包"}
                        </option>
                        {!stale &&
                          board.uk.current
                            .filter((l) => l.decision === "screen")
                            .map((l) => (
                              <option key={l.lot} value={"L" + l.lot}>
                                {l.lot || t("invitation")} {l.subject}
                              </option>
                            ))}
                      </select>
                    </label>
                  )}
                </div>
                <button className="primary">{t("invite")}</button>
              </form>
            </article>
          )}
          {board.referrals
            .slice()
            .reverse()
            .map((r) => (
              <ReferralCard
                key={r.id}
                {...{
                  r,
                  board,
                  userId,
                  zone,
                  save,
                  lang,
                  stale,
                  confirmation,
                  confirm,
                  edit,
                }}
                operational={!!operational}
              />
            ))}
        </fieldset>
      )}
    </section>
  );
}

function History({
  process,
  lang,
  stale,
}: {
  process: Process;
  lang: Language;
  stale: boolean;
}) {
  const en = lang === "en",
    t = (key: string) => caption(key, lang);
  const latest = process.notices.at(-1);
  if (!latest)
    return (
      <p role="status">
        {en
          ? "No notices to review. Verify the public ID and try again."
          : "未返回可核对的公告。请核对公开采购过程编号后重试。"}
      </p>
    );
  const stamp = (s: string | null) => timeAt(s, "Europe/London", lang);
  return (
    <div className={styles.history}>
      <strong>{latest.title || process.ocid}</strong>
      {process.notices.some((n) =>
        n.lots.some((l) => l.lot.startsWith("~")),
      ) && (
        <p role="note">
          {en
            ? "A ~ reference stands for an unusual source lot identifier. Check the original notice. These references cannot be used for referrals."
            : "以 ~ 开头的是非常规包号的项目内代号，请回原公告逐项核对。代号不能用于伙伴转介。"}
        </p>
      )}
      <div>
        {en ? "Process total · count once" : "过程总额 · 不重复分摊"}　
        {money(latest.budget, lang)}
      </div>
      {process.budget_changed && (
        <p>
          {en ? "The process estimate changed." : "过程总额有变化，请核对。"}
        </p>
      )}
      <p className="r21-muted">
        {en
          ? "London time · verify qualification, latest revisions and original tender documents."
          : "伦敦时间 · 资格、补遗和递交要求须核对原件。"}
      </p>
      {!stale &&
        process.current.map((row) => (
          <section key={row.lot}>
            <div className="r21-line">
              <b>
                {row.lot || t("invitation")} {row.subject}
              </b>
              <span className={styles.status} data-decision={row.decision}>
                {t(row.decision)}
              </span>
            </div>
            {(row.classification?.length ?? 0) > 0 && (
              <p>
                {t("classification")} · {row.classification?.join(", ")}
              </p>
            )}
            {(row.shared_classification?.length ?? 0) > 0 && (
              <p>
                {t("shared_classification")} ·{" "}
                {row.shared_classification?.join(", ")}
              </p>
            )}
            {row.deadline && (
              <p>
                {t("deadline")} {stamp(row.deadline)}
              </p>
            )}
            {row.enquiry && (
              <p>
                {t("enquiry")} {stamp(row.enquiry)}
              </p>
            )}
            {row.budget && (
              <p>
                {en ? "Lot" : "标包"} · {money(row.budget, lang)}
              </p>
            )}
            {process.notices.length > 1 && row.changes.length > 0 && (
              <p className="r21-muted">
                {en ? "Check" : "复核"} · {row.changes.map(t).join(" / ")}
              </p>
            )}
          </section>
        ))}
      <details>
        <summary>
          {en ? "Notices and changes" : "公告与更正"} · {process.notices.length}
        </summary>
        {process.notices
          .slice()
          .reverse()
          .map((n) => (
            <section key={n.notice}>
              <p>
                <a
                  href={
                    "https://www.find-tender.service.gov.uk/Notice/" + n.notice
                  }
                  target="_blank"
                  rel="noreferrer"
                >
                  {n.notice} <CommercialIcon name="external" size={15} />
                </a>{" "}
                · {t(n.stage)} · {stamp(n.published)}
              </p>
              {n.title && <p>{n.title}</p>}
              {n.budget && <p>{money(n.budget, lang)}</p>}
              {n.lots.map((l) => (
                <p key={l.lot} className="r21-muted">
                  {l.lot} {l.subject} · {t(l.stage)} ·{" "}
                  {l.deadline ?? t("missing_time")}{" "}
                  {l.budget ? money(l.budget, lang) : ""}
                </p>
              ))}
            </section>
          ))}
      </details>
    </div>
  );
}

function ReferralCard({
  r,
  board,
  userId,
  zone,
  lang,
  operational,
  save,
  stale,
  confirmation,
  confirm,
  edit,
}: {
  r: Referral;
  board: Board;
  userId: string;
  zone: string;
  lang: Language;
  operational: boolean;
  save: Save;
  stale: boolean;
  confirmation?: string;
  confirm: (id?: string) => void;
  edit: Dirty;
}) {
  const en = lang === "en",
    t = (k: string) => caption(k, lang);
  const canReview =
    board.roles.includes("legal") &&
    userId !== r.creator &&
    userId !== r.taken_by;
  const active = !r.issue && !stale;
  const move = (action: string) => save({ referral: r.id, action });
  const closed = ["withdrawn", "declined"].includes(r.state);
  return (
    <article>
      <div className="r21-line">
        <h3>
          {r.partner}　{r.reference}
        </h3>
        <span
          className={styles.status}
          data-decision={stale ? "unknown" : (r.issue ?? r.state)}
        >
          {stale ? t("unknown") : t(r.issue ?? r.state)}
        </span>
      </div>
      <p>
        {t(r.network)} · {t(r.permission)} · {zone} ·{" "}
        {timeAt(r.expires, zone, lang)}
        {r.lot !== null ? " · " + (r.lot || t("invitation")) : ""}
      </p>
      {active && r.contracting && (
        <p>
          {t(r.contracting)} · {r.approval}
        </p>
      )}
      {active && r.internal_status && (
        <p>
          {en
            ? "Eligibility reviewed internally. No external registration."
            : "已内部核实登记条件，未向外部登记。"}
        </p>
      )}
      {active &&
        r.state === "taken" &&
        (canReview ? (
          <form
            onChange={() => edit(r.id)}
            onSubmit={(e) => {
              const read = fields(e);
              save(
                {
                  action: "attest",
                  referral: r.id,
                  contracting: read("contracting"),
                  approval: read("approval"),
                },
                r.id,
              );
            }}
          >
            <div className="r21-grid">
              <label>
                {en ? "End-customer contract holder" : "终端客户签约方"}
                <select name="contracting" required defaultValue="">
                  <option value="">
                    {en ? "Select after checking" : "核对后选择"}
                  </option>
                  <option value="partner">{t("partner")}</option>
                  <option value="ours">{t("ours")}</option>
                </select>
              </label>
              <label>
                {en ? "Legal review reference" : "法务复核编号"}
                <input
                  name="approval"
                  pattern={codePattern}
                  placeholder="REV-01"
                  required
                />
              </label>
            </div>
            <button>{t("attest")}</button>
          </form>
        ) : (
          <p>
            {en
              ? "Awaiting an independent legal reviewer."
              : "待独立法务复核签约方。"}
          </p>
        ))}
      {operational && (
        <div className="r21-line">
          {active && r.state === "received" && (
            <>
              <button className="primary" onClick={() => move("take")}>
                {t("take")}
              </button>
              <button onClick={() => move("decline")}>{t("decline")}</button>
            </>
          )}
          {!stale && r.issue === "changed" && (
            <button onClick={() => move("recheck")}>{t("recheck")}</button>
          )}
          {active &&
            r.state === "attested" &&
            r.contracting === "ours" &&
            board.roles.includes("partner") &&
            r.legal !== userId && (
              <button onClick={() => move("eligible")}>
                {en ? "Verify eligibility internally" : "内部核实登记条件"}
              </button>
            )}
          {!closed &&
            (confirmation === r.id ? (
              <>
                <button onClick={() => move("withdraw")}>
                  {en ? "Confirm withdrawal" : "确认撤回"}
                </button>
                <button onClick={() => confirm()}>
                  {en ? "Cancel" : "取消"}
                </button>
              </>
            ) : (
              <button onClick={() => confirm(r.id)}>{t("withdraw")}</button>
            ))}
        </div>
      )}
      <details>
        <summary>{en ? "Recent actions" : "近期操作"}</summary>
        {board.events
          .filter((e) => e.referral === r.id)
          .reverse()
          .map((e) => (
            <p key={e.revision}>
              v{e.revision} · {t(e.action)} · {timeAt(e.at, zone, lang)}
            </p>
          ))}
      </details>
    </article>
  );
}
