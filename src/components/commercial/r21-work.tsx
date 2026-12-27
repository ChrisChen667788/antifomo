"use client";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import styles from "./r21-work.module.css";
import { useFollowupEditor } from "./use-followup-editor";
import { CommercialIcon } from "./icons";
import { StageReview } from "./r21-stage";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import {
  businessApi,
  type Opportunity,
  type BusinessAccount,
} from "@/lib/api/commercial-business";
import {
  intelligenceApi,
  type IntelligenceSignal,
} from "@/lib/api/intelligence";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import { type TeamPanelProps, type Language, failureText } from "./r21-shared";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { useIdempotency } from "./use-commercial-action";
import {
  handoff,
  clocks,
  zones,
  type Zone,
  type Language as Format,
} from "./r20-handoff-data";
import type { BidSummary } from "./r7-radar";

type Base = Omit<TeamPanelProps, "opportunity">;
type Saved = { saved: (row: Opportunity) => void };
const readForm = (event: FormEvent<HTMLFormElement>) => {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  return (key: string) => String(data.get(key) ?? "").trim();
};
export function useTask({ onExpired, onForbidden, lang }: Base) {
  const [code, set] = useState(0),
    [busy, start] = useState(false);
  const version = useRef(0);
  useEffect(
    () => () => {
      version.current++;
    },
    [],
  );
  const run = useCallback(
    async <T,>(task: () => Promise<T>) => {
      const active = ++version.current;
      start(true);
      set(0);
      try {
        const result = await task();
        if (active === version.current) return result;
      } catch (err) {
        if (active !== version.current) return;
        if (err instanceof CommercialApiError && err.status === 401)
          onExpired();
        else if (
          err instanceof CommercialApiError &&
          err.code === "source_access_denied"
        )
          onForbidden("source");
        else set(err instanceof CommercialApiError ? err.status : 500);
      } finally {
        if (active === version.current) start(false);
      }
    },
    [onExpired, onForbidden],
  );
  return {
    run,
    busy,
    error: code ? <p role="alert">{failureText(lang, code)}</p> : null,
  };
}
function values(lang: Language) {
  return (zh: string, en: string) => (lang === "en" ? en : zh);
}
export function Intake(p: Base & Saved) {
  const { space, token, lang } = p,
    t = values(lang);
  const [signals, list] = useState<IntelligenceSignal[]>([]),
    [accounts, update] = useState<BusinessAccount[]>([]);
  const [dirty, change] = useState(false);
  const release = useWorkspaceUnsaved(dirty);
  const { busy, error, run } = useTask(p);
  const accountKey = useIdempotency(),
    dealKey = useIdempotency();
  const [account, select] = useState("");
  useEffect(() => {
    let live = true;
    void Promise.resolve().then(() => {
      if (live)
        void run(() =>
          Promise.all([
            intelligenceApi.signals(token, space.space_id),
            businessApi.accounts(token, space.space_id),
          ]),
        ).then((data) => {
          if (data && live) {
            list(data[0]);
            update(data[1].filter((a) => !a.merged_into_id));
          }
        });
    });
    return () => {
      live = false;
    };
  }, [run, space.space_id, token]);
  async function save(event: FormEvent<HTMLFormElement>) {
    const get = readForm(event);
    const result = await run(async () => {
      let id = account;
      if (!id) {
        const fields = {
          name: get("client"),
          space_id: space.space_id,
          signal_ids: [get("source")],
        };
        const created = await businessApi.createAccount(token, {
          ...fields,
          idempotency_key: accountKey(fields),
        });
        id = created.id;
        update((old) => [...old.filter((a) => a.id !== id), created]);
        select(id);
      }
      const payload = {
        space_id: space.space_id,
        signal_id: get("source"),
        account_id: id,
        title: get("project"),
        next_action: get("action"),
        reason: get("why"),
        owner_id: p.userId,
      };
      return businessApi.createOpportunity(token, {
        ...payload,
        idempotency_key: dealKey(payload),
      });
    });
    if (result) {
      release();
      change(false);
      p.saved(result);
    }
  }
  return (
    <article className={styles.intake}>
      <h2>{t("从已核实的情报新建", "Start from a source")}</h2>
      {error}
      {signals.length === 0 && !busy && (
        <p>
          {t(
            "请先在情报雷达登记可读来源。",
            "Ask your team to register a readable source in Intelligence first.",
          )}
        </p>
      )}
      <form onSubmit={save} onChange={() => change(true)}>
        <label>
          {t("依据", "Source")}
          <select required name="source" defaultValue="">
            <option value="">{t("选择情报", "Choose a source")}</option>
            {signals.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
        </label>
        <div className="r21-grid">
          <label>
            {t("客户", "Account")}
            <select value={account} onChange={(e) => select(e.target.value)}>
              <option value="">{t("新建客户", "Create account")}</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          </label>
          {!account && (
            <label>
              {t("客户主体名称", "Account name")}
              <input name="client" required maxLength={240} />
            </label>
          )}
          <label>
            {t("商机标题", "Opportunity name")}
            <input name="project" required maxLength={240} />
          </label>
        </div>
        <label>
          {t("跟进原因", "Reason for pursuing")}
          <textarea
            name="why"
            required
            maxLength={2000}
            placeholder={t(
              "写明客户需求和支持判断的原文",
              "Describe the need and cite the supporting text",
            )}
          />
        </label>
        <label>
          {t("下一步", "Next action")}
          <input
            name="action"
            required
            maxLength={2000}
            placeholder={t(
              "下一次与谁确认什么",
              "Who will you contact and what will you confirm?",
            )}
          />
        </label>
        {!account && (
          <p className="r21-muted">
            {t(
              "先保存客户，再建商机。如果商机保存失败，请复用已保存的客户。",
              "The account saves first. If the opportunity fails, reuse the saved account.",
            )}
          </p>
        )}
        <button className="primary" disabled={busy || !signals.length}>
          {t("创建并进入", "Create & open")}
        </button>
      </form>
    </article>
  );
}
function time(iso: string | null, zone: Zone) {
  const date = clocks(iso, zone)?.remote;
  return date ? [date.day, date.clock, date.offset].join(" ") : "—";
}
type FollowupProps = TeamPanelProps &
  Saved & { zone: Zone; next: (tool: string) => void };
export function OpportunityWork(p: FollowupProps) {
  return (
    <FollowupEditor
      key={JSON.stringify([
        p.userId,
        p.space.space_id,
        p.space.role,
        p.opportunity.id,
      ])}
      {...p}
    />
  );
}
function FollowupEditor(p: FollowupProps) {
  const { lang, token } = p,
    t = values(lang);
  const {
    row: o,
    hidden,
    check,
    edit,
    review,
    save,
    choose,
    needsReview,
    field,
    canSave,
    status,
    writable,
    draft: pending,
    text: draft,
  } = useFollowupEditor(p);
  const saved = status === "saved";
  const busy = status === "saving";
  const [members, roster] = useState<Record<string, string>>({});
  useEffect(() => {
    let active = true;
    void businessApi
      .assignees(token, p.space.space_id)
      .then((rows) => {
        if (active)
          roster(Object.fromEntries(rows.map((r) => [r.user_id, r.name])));
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [p.space.space_id, token]);
  if (hidden)
    return (
      <article className={styles.followup}>
        <h2>{t("当前跟进", "Follow-up")}</h2>
        {status === "offline" ? (
          <>
            <p role="alert">
              {t(
                "暂时无法核对权限或最新版本。草稿已隐藏，请重试核对，无需重复提交。",
                "Could not verify access or the latest version. Your draft is hidden. Check again before submitting.",
              )}
            </p>
            <button type="button" onClick={check}>
              {t("重试核对", "Retry check")}
            </button>
          </>
        ) : status === "denied" ? (
          <p role="alert">
            {t(
              "权限已变化，跟进草稿已清空，请刷新权限。",
              "Access changed. Draft cleared. Refresh permissions.",
            )}
          </p>
        ) : (
          <p role="status">
            {t(
              "正在核对权限与跟进版本…",
              "Checking access and the latest version…",
            )}
          </p>
        )}
      </article>
    );
  return (
    <>
      <article className={styles.followup}>
        <div className="r21-line">
          <h2>{t("当前跟进", "Follow-up")}</h2>
          <span className="r21-muted">v{o.revision}</span>
        </div>
        <div className={styles.meta}>
          <p>
            <span>
              <CommercialIcon name="people" size={16} />
              {t("商机负责人", "Owner")}
            </span>
            <b>
              {members[o.owner_id] ??
                (o.owner_id === p.userId
                  ? t("本人", "You")
                  : t("待核对", "Check roster"))}
            </b>
          </p>
          <p>
            <span>
              <CommercialIcon name="clock" size={16} />
              {t("跟进时间", "Follow up by")}
            </span>
            <b>{time(o.deadline, p.zone)}</b>
          </p>
        </div>
        {writable && needsReview && pending ? (
          <div
            className={styles.review}
            data-followup-review=""
            ref={review}
            tabIndex={-1}
            role="group"
            aria-label={t("核对跟进草稿", "Compare follow-up draft")}
          >
            <h3 role="status">
              {pending.revision !== o.revision
                ? t(
                    "跟进版本已变化，确认后再继续",
                    "The project changed. Check both versions.",
                  )
                : t("此标签页有未保存的跟进", "Unsaved follow-up in this tab")}
            </h3>
            <dl>
              <div>
                <dt>
                  {t("项目当前内容", "Current project")} · v{o.revision}
                </dt>
                <dd>{o.next_action}</dd>
              </div>
              <div>
                <dt>
                  {t("我的草稿", "My draft")} · v{pending.revision}
                </dt>
                <dd>
                  {pending.text.trim()
                    ? pending.text
                    : t("（内容已清空）", "(Cleared)")}
                </dd>
              </div>
            </dl>
            <p>
              {t(
                "继续编辑会保留草稿，只有再次保存才会更新项目。",
                "Continue to keep your draft. Only saving again updates the project.",
              )}
            </p>
            <div className={styles.choice}>
              <button
                type="button"
                className="primary"
                onClick={() => choose(true)}
              >
                {t("继续编辑我的草稿", "Continue with my draft")}
              </button>
              <button type="button" onClick={() => choose(false)}>
                {t("放弃草稿", "Discard draft")}
              </button>
              <button type="button" onClick={check}>
                {t("核对版本", "Check version")}
              </button>
            </div>
          </div>
        ) : writable ? (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void save();
            }}
          >
            <label>
              {t("下一步", "Next action")}
              <textarea
                ref={field}
                onKeyDown={(e) => {
                  if (
                    e.key !== "Enter" ||
                    e.nativeEvent.isComposing ||
                    e.altKey ||
                    e.shiftKey ||
                    (!e.ctrlKey && !e.metaKey)
                  )
                    return;
                  e.preventDefault();
                  if (canSave) e.currentTarget.form?.requestSubmit();
                }}
                aria-keyshortcuts="Control+Enter Meta+Enter"
                disabled={busy}
                required
                value={draft}
                maxLength={2000}
                onChange={(e) => edit(e.target.value)}
              />
            </label>
            <div className={styles.save}>
              <span role="status" data-dirty={draft !== o.next_action}>
                {busy
                  ? t("正在保存…", "Saving…")
                  : status === "matched"
                    ? t("已与项目内容一致", "Matches current project")
                    : saved
                      ? t("已保存", "Saved")
                      : !draft.trim()
                        ? t("请填写下一步", "Enter a next action")
                        : draft !== o.next_action
                          ? t("尚未保存", "Not saved")
                          : t("与已保存内容一致", "Up to date")}
              </span>
              <span className={styles.count}>{draft.length} / 2000</span>
              <div>
                {pending && (
                  <button type="button" disabled={busy} onClick={check}>
                    {t("核对版本", "Check version")}
                  </button>
                )}
                {draft !== o.next_action && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      edit(o.next_action);
                      field.current?.focus();
                    }}
                  >
                    {t("还原", "Reset")}
                  </button>
                )}
                <button
                  disabled={!canSave}
                  className="primary"
                  type="submit"
                  title={t(
                    "保存下一步（Ctrl 或 ⌘ + Enter）",
                    "Save next action (Ctrl or ⌘ + Enter)",
                  )}
                >
                  {t("保存下一步", "Save next action")}
                </button>
              </div>
            </div>
            {pending && (
              <small className={styles.retention}>
                {t(
                  "草稿仅在此标签页暂存。离开跟进页或切到后台后保留 30 分钟，刷新、退出或切换工作空间会清除。",
                  "Drafts stay in this tab for 30 minutes after leaving or switching tabs. Reloading, signing out or switching workspaces clears them.",
                )}
              </small>
            )}
            {status === "invalid" && (
              <p role="alert">{failureText(lang, 422)}</p>
            )}
          </form>
        ) : (
          <p>{o.next_action}</p>
        )}
      </article>
      <h2>{t("协同顺序", "Project guide")}</h2>
      <div className={"r21-grid r21-guides " + styles.guides}>
        {[
          [
            "source",
            "核对资格",
            "Check eligibility",
            "对照标包、原文和待补件。",
            "Check lots against the original and identify gaps.",
          ],
          [
            "people",
            "安排售前",
            "Book presales",
            "查看时段和责任人。",
            "Check shifts, availability and ownership.",
          ],
          [
            "terms",
            "评审承诺",
            "Review terms",
            "会签、交付验收和服务轮班。",
            "Review exceptions, hand over delivery and track shifts.",
          ],
          [
            "learning",
            "核对岗位经验",
            "Review lessons",
            "验证经验适用条件并记录结果。",
            "Check the conditions and record the outcome.",
          ],
        ].map(([to, zh, en, a, b], index) => (
          <button key={to} onClick={() => p.next(to)}>
            <CommercialIcon
              name={(["review", "people", "quality", "memory"] as const)[index]}
              size={18}
            />
            <strong>{t(zh, en)}</strong>
            <span>{t(a, b)}</span>
            <CommercialIcon name="chevron" size={16} />
          </button>
        ))}
      </div>
    </>
  );
}

function useLots(p: TeamPanelProps) {
  const { run, error, busy } = useTask(p);
  const [items, update] = useState<BidSummary[]>();
  const path = projectPath(p.opportunity.id) + "/bid-qualification-decisions";
  const reload = useCallback(async () => {
    const res = await run(() =>
      commercialRequest<{ items: BidSummary[] }>(path, p.token),
    );
    if (res) update(res.items);
  }, [path, p.token, run]);
  useEffect(() => {
    let alive = true;
    void Promise.resolve().then(() => {
      if (alive) void reload();
    });
    return () => {
      alive = false;
    };
  }, [reload]);
  return { items, run, error, busy, path, reload };
}
export function SourceReview(p: TeamPanelProps & Saved) {
  const { lang, token, opportunity } = p,
    t = values(lang);
  const [source, record] = useState<IntelligenceSignal>();
  const { run, error } = useTask(p);
  const lots = useLots(p);
  useEffect(() => {
    let alive = true;
    void Promise.resolve().then(() => {
      if (alive)
        void run(() =>
          intelligenceApi.signal(token, opportunity.signal_id),
        ).then((s) => {
          if (s && s.space_id === opportunity.space_id && alive) record(s);
        });
    });
    return () => {
      alive = false;
    };
  }, [run, token, opportunity]);
  return (
    <>
      <article className={styles.evidence}>
        <h2>{t("原始依据", "Source evidence")}</h2>
        {error}
        {source && (
          <>
            <strong>
              {source.title} · v{source.version}
            </strong>
            <p>{source.publisher}</p>
            <details>
              <summary>{t("查看原文片段", "Read original excerpts")}</summary>
              {source.spans.map((s) => (
                <p key={s.id}>
                  {s.page_no ? "p. " + s.page_no + " · " : ""}
                  {s.text}
                </p>
              ))}
            </details>
          </>
        )}
      </article>
      {source && p.space.role !== "viewer" && (
        <StageReview
          key={opportunity.revision + "-" + source.revision_id}
          p={p}
          source={source}
        />
      )}
      {lots.error}
      {lots.items?.length === 0 && (
        <article>
          {t(
            "尚未登记标包。先核对原始公告和适用资格。",
            "No lots recorded. Check the original notice and eligibility first.",
          )}
        </article>
      )}
      {lots.items?.map((b) => (
        <Decision
          key={b.bid_id + "-" + b.bid_revision + "-" + b.decision_revision}
          p={p}
          lot={b}
          path={lots.path}
          reload={lots.reload}
        />
      ))}
    </>
  );
}
function Decision({
  p,
  lot,
  path,
  reload,
}: {
  p: TeamPanelProps;
  lot: BidSummary;
  path: string;
  reload: () => Promise<void>;
}) {
  const t = values(p.lang),
    { run, error, busy } = useTask(p),
    key = useIdempotency();
  const [dirty, change] = useState(false);
  useWorkspaceUnsaved(dirty);
  const failed = lot.rows.filter((r) => r.state === "failed").map((r) => r.id);
  const locked = lot.terminated || lot.deadline_status === "ended";
  const ready =
    !lot.blockers.length &&
    !failed.length &&
    lot.rows.every((r) => r.state === "met");
  const states: Record<string, string> = {
    met: t("满足", "Met"),
    failed: t("不满足", "Failed"),
    gap: t("待补证", "Missing evidence"),
  };
  return (
    <article>
      <h2>
        {lot.package_key} · {lot.title}
      </h2>
      <p>
        {locked
          ? t("已终止或截止", "Cancelled or closed")
          : ready
            ? t("逐项核对后决定", "Review before deciding")
            : t(
                "有待核对的资格或材料",
                "Resolve eligibility or evidence gaps first",
              )}
      </p>
      {lot.rows.map((row) => (
        <details key={row.id}>
          <summary>
            {states[row.state] ?? t("待核", "Unverified")} · {row.label}
          </summary>
          <p>{row.quote}</p>
          <p>{row.gap || row.proof_quote}</p>
        </details>
      ))}
      {lot.decision_current && lot.decision && (
        <p>
          {t("现行理由", "Current rationale")} · {lot.decision.data.reason}
        </p>
      )}
      {error}
      {!locked && ["editor", "owner"].includes(p.space.role) && (
        <form
          onChange={() => change(true)}
          onSubmit={async (e) => {
            const get = readForm(e);
            const data = {
              bid_id: lot.bid_id,
              bid_revision: lot.bid_revision,
              expected_revision: lot.decision_revision,
              owner_id: p.userId,
              reason: get("reason"),
              outcome: get("choice"),
              failed_row_ids: failed,
            };
            const result = await run(() =>
              commercialRequest<unknown>(
                path,
                p.token,
                sendJSON({ ...data, idempotency_key: key(data) }),
              ),
            );
            if (result) {
              change(false);
              await reload();
            }
          }}
        >
          <label>
            {t("投标建议", "Bid recommendation")}
            <select name="choice">
              <option value="hold">{t("暂缓", "Hold")}</option>
              <option value="decline">{t("不投", "Decline")}</option>
              <option value="recommend" disabled={!ready}>
                {t("建议投标", "Recommend bidding")}
              </option>
            </select>
          </label>
          <label>
            {t("决定理由", "Rationale")}
            <input name="reason" required maxLength={600} />
          </label>
          <button disabled={busy}>
            {t("保存建议并由我负责", "Save with me as owner")}
          </button>
        </form>
      )}
    </article>
  );
}

export function Transfer(p: TeamPanelProps & { zone: Zone }) {
  const { lang, opportunity } = p,
    t = values(lang),
    lots = useLots(p);
  const [mail, setMailTemplate] = useState(false);
  const [target, setTarget] = useState<Zone>(p.zone),
    [format, setFormat] = useState<Format>("both"),
    [lot, setLot] = useState("");
  const [snapshot, save] = useState<{ text: string; status: string }>();
  const index = lot
    ? (lots.items?.findIndex((b) => b.bid_id === lot) ?? -1)
    : null;
  const selected = handoff(
    opportunity,
    lots.items ?? [],
    index,
    target,
    format,
  );
  function envelope(text: string) {
    if (!mail) return text;
    const line = (cn: string, en: string) =>
      format === "zh" ? cn : format === "en" ? en : cn + " / " + en;
    return [
      line("主题：请确认本项目交接", "Subject: Project handoff for review"),
      "",
      line("项目组同事好，", "Hello team,"),
      "",
      text,
      "",
      line(
        "请在本项目核对原文，确认接手人和下一步。",
        "Please check the original in the project and confirm ownership and next steps.",
      ),
      line(
        "请勿转发到项目组外。",
        "Keep this within the authorised project team.",
      ),
    ].join("\n");
  }
  const preview = selected ? envelope(selected.text) : undefined;
  async function copy(file = false) {
    if (!selected) return;
    const output = envelope(selected.text);
    const check = await lots.run(async () => {
      const [fresh, rows] = await Promise.all([
        businessApi.opportunity(p.token, opportunity.id),
        commercialRequest<{ items: BidSummary[] }>(lots.path, p.token),
      ]);
      if (
        fresh.id !== opportunity.id ||
        fresh.space_id !== p.space.space_id ||
        fresh.revision !== opportunity.revision
      )
        throw new CommercialApiError(409, null);
      const active = lot ? rows.items.findIndex((b) => b.bid_id === lot) : null;
      const verified = handoff(fresh, rows.items, active, target, format);
      if (!verified || envelope(verified.text) !== output)
        throw new CommercialApiError(409, null);
      return envelope(verified.text);
    });
    if (!check || document.hidden) return;
    if (file) {
      const blob = new Blob(["\ufeff" + check + "\n"], {
        type: "text/plain;charset=utf-8",
      });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "Anti-FOMO-handoff-" + format + ".txt";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1500);
      save({ text: check, status: "file" });
      return;
    }
    try {
      await navigator.clipboard.writeText(check);
      save({ text: check, status: "done" });
    } catch {
      save({ text: check, status: "manual" });
    }
  }
  return (
    <article className={styles.transfer}>
      <h2>{t("内部交接", "Internal handoff")}</h2>
      <div className="r21-grid">
        <label>
          {t("时间依据", "Timing basis")}
          <select
            disabled={lots.busy}
            value={lot}
            onChange={(e) => setLot(e.target.value)}
          >
            <option value="">{t("内部跟进", "Internal follow-up")}</option>
            {lots.items?.map((b) => (
              <option key={b.bid_id} value={b.bid_id}>
                {b.package_key} · {b.title}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("接手地时区", "Destination zone")}
          <select
            disabled={lots.busy}
            value={target}
            onChange={(e) => setTarget(e.target.value as Zone)}
          >
            {Object.entries(zones).map(([z, pair]) => (
              <option key={z} value={z}>
                {pair[lang === "en" ? 1 : 0]}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("输出语言", "Output language")}
          <select
            disabled={lots.busy}
            value={format}
            onChange={(e) => setFormat(e.target.value as Format)}
          >
            <option value="both">{t("双语", "Bilingual")}</option>
            <option value="en">English</option>
            <option value="zh">简体中文</option>
          </select>
        </label>
      </div>
      <label>
        <input
          type="checkbox"
          checked={mail}
          disabled={lots.busy}
          onChange={(e) => setMailTemplate(e.target.checked)}
        />
        {t("使用内部邮件格式", "Include internal email template")}
      </label>
      <pre tabIndex={0} aria-label={t("交接内容预览", "Handoff preview")}>
        {preview}
      </pre>
      <p className="r21-muted">
        {t(
          "复制前重新核对来源。只在相应项目的获准会话内转交。",
          "Rechecked before copying. Share only within the authorised project conversation.",
        )}
      </p>
      <button
        className="primary"
        onClick={() => void copy()}
        disabled={!selected || lots.busy || !!lots.error}
      >
        {t("核对并复制", "Verify & copy")}
      </button>
      <button
        onClick={() => void copy(true)}
        disabled={!selected || lots.busy || !!lots.error}
      >
        {t("核对并下载文本", "Verify & download text")}
      </button>
      {lots.error}
      {!lots.error && snapshot?.text === preview && snapshot && (
        <p role="status">
          {snapshot.status === "file"
            ? t("已生成文本", "Text file prepared")
            : snapshot.status === "done"
              ? t("已复制", "Copied")
              : t(
                  "剪贴板不可用，请手动选择预览文字。",
                  "Clipboard unavailable. Select the preview manually.",
                )}
        </p>
      )}
    </article>
  );
}
