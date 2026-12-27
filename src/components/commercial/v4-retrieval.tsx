"use client";
import { useRef, useState } from "react";
import { SearchFilters, type FilterDetails } from "./v4-retrieval-filters";
import { type Copy, type Desk, get } from "./v3-volumes-data";
import styles from "./v3-volumes.module.css";
type Index = {
  current: boolean;
  count: number | null;
  missing: number | null;
  model: string;
  dimension: number;
  tokenizer: string;
};
type Alias = {
  id: string;
  author: { actor: string };
  term: string;
  translation: string;
  domain: string;
  reason: string;
  live: boolean;
};
type Group = {
  query: string;
  original: string[];
  top: string[];
  aliases: { text: string; reason: string }[];
  approximate: string[];
  count: number;
  raw_count?: number;
  collapsed?: number;
  overlaps?: { anchor: string; refs: string[] }[];
  vector_used?: boolean;
  reranked: number;
  semantic: number;
  clarify: string[];
  conflict: boolean;
};
type Trial = {
  n: number;
  correct: number;
  positive: number;
  hits: number;
  refused: number;
  elapsed_ms: number;
  cases: { id: string; role: string; first?: number; correct: boolean }[];
};
export type Retrieval = {
  retrieval?: {
    partition: string;
    available: number;
    aliases: Alias[];
    cases: number;
    indices: Record<string, Index | null>;
  };
  search?: FilterDetails & {
    groups: Group[];
    limits: Record<string, string>;
    zone: string;
    historical: boolean;
    path: string;
    status: string;
  };
  evaluation?: { runs: Record<string, Trial>; watermark: string };
  documents: {
    name: string;
    volume: string;
    rows: {
      ref: string;
      location: string;
      effective: string;
      usable: boolean;
    }[];
  }[];
};
type Props = {
  t: Copy;
  data: Retrieval;
  desk: Desk;
  volumeId: string;
  userId: string;
  manager: boolean;
  send: (
    build: (d: FormData) => Record<string, unknown>,
  ) => React.FormEventHandler<HTMLFormElement>;
  request: (fields: Record<string, unknown>) => Promise<void>;
  jump: (ref: string) => void;
};
export function SearchPanel({
  t,
  data,
  desk,
  volumeId,
  userId,
  manager,
  send,
  request,
  jump,
}: Props) {
  const form = useRef<HTMLFormElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const [stale, setStale] = useState<Retrieval["search"]>();
  const [undo, setUndo] = useState("");
  const state = data.retrieval;
  if (!state) return null;
  const search = data.search === stale ? undefined : data.search;
  function focus(name: "query" | "volume" | "at") {
    const control = form.current?.elements.namedItem(name);
    if (control instanceof HTMLElement) control.focus();
  }
  function replace(query: string, restore = false) {
    const input = field.current;
    if (!input || !form.current) return;
    setUndo(restore ? "" : input.value);
    input.value = query;
    setStale(data.search);
    input.focus();
    // Removing the only limit must never run an unbounded search.
    if (query.trim()) form.current.requestSubmit();
  }

  const rows = new Map(
    data.documents.flatMap((doc) =>
      doc.rows.map(
        (r) => [r.ref, { ...r, volume: doc.volume, name: doc.name }] as const,
      ),
    ),
  );
  const lot = (id: string) =>
    desk.volumes.find((v) => v.id === id)?.lot ?? t("需刷新", "Refresh");
  function list(refs: string[]) {
    return (
      <ol className={styles.list}>
        {refs.map((key) => {
          const item = rows.get(key);
          return (
            item && (
              <li key={key}>
                <p>
                  {lot(item.volume)} · {item.name} · {item.location}
                </p>
                <p>{item.effective}</p>
                {item.volume === volumeId ? (
                  <button type="button" onClick={() => jump(key)}>
                    {t("回到附件", "Locate in attachment")}
                  </button>
                ) : (
                  <small>
                    {t("切换在办长卷后可查看详情", "Switch volume for details")}
                  </small>
                )}
              </li>
            )
          );
        })}
      </ol>
    );
  }
  const labels: Record<string, string> = {
    lexical: t("原词", "Lexical"),
    expanded: t("别名扩展", "Expanded"),
    reranked: t("重排", "Reranked"),
    hybrid: t("混合", "Hybrid"),
    partial: t("部分子问题回落原词检索", "Lexical fallback on some subqueries"),
    fallback: t("已回落到原生检索", "Using lexical fallback"),
    active: t("当前索引", "Active"),
    previous: t("上版", "Previous"),
    shadow: t("候选索引", "Shadow"),
    build: t("续建 64 条", "Build next 64"),
    activate: t("切换到完整索引", "Activate complete index"),
    rollback: t("回退索引", "Roll back"),
    purge: t("清空本项目现行向量", "Clear current project vectors"),
  };
  return (
    <details>
      <summary>
        {t("检索项目证据", "Search project evidence")} · {state.available}{" "}
        {t("条可核读", "reviewable lines")}
      </summary>
      <div className={styles.stack}>
        <form
          className={styles.stack}
          ref={form}
          onChange={() => {
            setStale(data.search);
            setUndo("");
          }}
          onSubmit={(event) => {
            setStale(data.search);
            send((d) => ({
              action: "search",
              query: get(d, "query"),
              domain: get(d, "domain"),
              volume: get(d, "volume") || null,
              expand: d.has("expand"),
              hybrid: d.has("hybrid"),
              rerank: d.has("rerank"),
              filters: d.has("filters"),
              historical: get(d, "at")
                ? new Date(get(d, "at")).toISOString()
                : null,
            }))(event);
          }}
        >
          <label>
            {t("问法、条款或精确编号", "Question, clause or exact identifier")}
            <input
              ref={field}
              required
              name="query"
              maxLength={240}
              onKeyDown={(e) => {
                if (e.key === "Enter" && e.nativeEvent.isComposing)
                  e.preventDefault();
              }}
            />
          </label>
          <details>
            <summary>
              {t("金额与日期怎么写", "Amount and date examples")}
            </summary>
            <p>
              {t(
                "例如「培训 不低于1000美元 且 低于2000美元 截至2027-06-30」。只核对同一段中唯一明确的金额或日期。",
                "Try “Training at least USD 1,000 and under USD 2,000 on or before 2027-06-30”. Each filtered amount or date must be unambiguous within one passage.",
              )}
            </p>
            <small>
              {t(
                "支持 CNY、USD、GBP、SGD、EUR。上海时区默认人民币。关闭解析可按原词查找。",
                "Use CNY, USD, GBP, SGD or EUR. Shanghai defaults to CNY. Disable interpretation to match terms instead.",
              )}
            </small>
          </details>
          <div className={styles.grid}>
            <label>
              {t("限定标包", "Limit to lot")}
              <select name="volume">
                <option value="">
                  {t("所有可读标包", "All readable lots")}
                </option>
                {desk.volumes
                  .filter((v) => !v.block)
                  .map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.lot}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              {t("别名领域", "Alias domain")}
              <input name="domain" maxLength={48} />
            </label>
            <label>
              {t("历史时点（只读）", "Historical view (read only)")}
              <input type="datetime-local" name="at" />
            </label>
          </div>
          <div className={styles.toolbar}>
            <label className={styles.check}>
              <input name="filters" type="checkbox" defaultChecked />
              {t("解析金额与时间", "Interpret amount and time")}
            </label>
            <label className={styles.check}>
              <input name="expand" type="checkbox" />
              {t("扩展已审别名", "Reviewed aliases")}
            </label>
            <label className={styles.check}>
              <input name="hybrid" type="checkbox" />
              {t("本机向量", "Local vectors")}
            </label>
            <label className={styles.check}>
              <input name="rerank" type="checkbox" />
              {t("优先原句", "Prioritise exact text")}
            </label>
            <button className="primary">
              {t("在附件中检索", "Search attachments")}
            </button>
          </div>
        </form>
        {undo && (
          <button type="button" onClick={() => replace(undo, true)}>
            {t("恢复上次问法", "Restore previous query")}
          </button>
        )}
        {search && (
          <SearchFilters
            t={t}
            search={search}
            replace={replace}
            focus={focus}
          />
        )}
        {search && !search.issue && (
          <>
            <p role="status">
              {labels[search.path]} · {search.zone} ·{" "}
              {!search.facets?.length &&
                Object.entries(search.limits)
                  .map(
                    ([key, value]) =>
                      (({
                        below: "< ",
                        currency: "",
                        before: t("早于 ", "Before "),
                      })[key] ?? "") + value,
                  )
                  .join(" ")}{" "}
              {search.historical && t("历史只读", "Historical only")}
            </p>
            {search.groups.some((group) => group.count > 0) && (
              <strong>
                {search.status === "review"
                  ? t(
                      "仅提供候选证据，需人工判断",
                      "Candidate evidence only. Review required.",
                    )
                  : t(
                      "证据有缺口、存在冲突或主体不一致，不能合并采信。",
                      "Incomplete, conflicting or different subjects. Do not combine.",
                    )}
              </strong>
            )}
            {search.groups.map((group, n) => (
              <div key={n} className={styles.stack}>
                <strong>
                  {group.query} · {group.count} {t("条候选", "candidates")}
                </strong>
                {group.aliases.map((a, i) => (
                  <small key={i}>
                    {a.text} · {a.reason}
                  </small>
                ))}
                {group.clarify.length > 1 && (
                  <p>
                    {t(
                      "结果涉及多个标包，可在上方限定后重查",
                      "Multiple lots. Narrow the lot filter above or continue.",
                    )}{" "}
                    · {group.clarify.map(lot).join(", ")}
                  </p>
                )}
                <small>
                  {t("向量命中", "Vector matches")} {group.semantic} ·{" "}
                  {t("重排覆盖", "Reranked")} {group.reranked}/
                  {group.raw_count ?? group.count}{" "}
                  {group.conflict &&
                    t(" · 含否定或例外", " · Includes counterexamples")}
                </small>
                {search.path === "partial" && group.vector_used === false && (
                  <small>{labels.fallback}</small>
                )}
                {!!group.collapsed && (
                  <small>
                    {t(
                      "已折叠相邻重叠片段",
                      "Overlapping adjacent passages collapsed",
                    )}{" "}
                    · {group.collapsed}
                  </small>
                )}
                {group.top.length ? (
                  list(group.top)
                ) : (
                  <p>{t("未找到充分依据。", "No supporting match.")}</p>
                )}
                {group.overlaps?.map(({ anchor, refs }) => (
                  <details key={anchor}>
                    <summary>
                      {t("查看重叠原文", "Review overlapping passages")} · #
                      {group.top.indexOf(anchor) + 1} · {refs.length}
                    </summary>
                    {list(refs)}
                  </details>
                ))}
                {!!group.approximate.length && (
                  <details>
                    <summary>
                      {t(
                        "相近编号，仅供排查",
                        "Similar identifiers, not exact matches",
                      )}
                    </summary>
                    {list(group.approximate)}
                  </details>
                )}
                {!!group.original.length && (
                  <details>
                    <summary>
                      {t("对照原词结果", "Compare original terms")}
                    </summary>
                    {list(group.original)}
                  </details>
                )}
              </div>
            ))}
          </>
        )}
        <details>
          <summary>
            {t("项目别名与翻译", "Project aliases and translations")}
          </summary>
          <form
            className={styles.grid}
            onSubmit={send((d) => ({
              action: "alias",
              domain: get(d, "domain"),
              term: get(d, "term"),
              translation: get(d, "translation"),
              reason: get(d, "reason"),
            }))}
          >
            <label>
              {t("适用领域", "Domain")}
              <input name="domain" required />
            </label>
            <label>
              {t("登记词", "Term")}
              <input name="term" required minLength={2} />
            </label>
            <label>
              {t("同义词或译名", "Equivalent")}
              <input name="translation" required minLength={2} />
            </label>
            <label>
              {t("依据", "Basis")}
              <input name="reason" required minLength={3} />
            </label>
            <button>{t("提交复核", "Propose")}</button>
          </form>
          {state.aliases.map((entry) => (
            <div key={entry.id} className={styles.toolbar}>
              <p>
                {entry.domain} · {entry.term} ↔ {entry.translation} ·{" "}
                {entry.reason} ·{" "}
                {entry.live ? t("生效", "Active") : t("待复核", "Pending")}
              </p>
              {manager && entry.author.actor !== userId && !entry.live && (
                <button
                  type="button"
                  onClick={() =>
                    void request({ action: "approve_alias", entry: entry.id })
                  }
                >
                  {t("确认别名", "Approve")}
                </button>
              )}
              {manager && (
                <button
                  type="button"
                  onClick={() =>
                    void request({ action: "retire_alias", entry: entry.id })
                  }
                >
                  {t("停用", "Retire")}
                </button>
              )}
            </div>
          ))}
        </details>
        <details>
          <summary>
            {t("项目隔离题集", "Project test set")} ·{" "}
            {state.partition === "holdout"
              ? t("保留集", "Holdout")
              : t("调优集", "Tuning")}{" "}
            · {state.cases}
          </summary>
          <form
            className={styles.grid}
            onSubmit={send((d) => ({
              action: "case",
              domain: get(d, "domain"),
              query: get(d, "query"),
              expected: get(d, "expected") || null,
            }))}
          >
            <label>
              {t("测试问题（将保存）", "Question (saved)")}
              <input name="query" maxLength={240} required />
            </label>
            <label>
              {t("领域", "Domain")}
              <input name="domain" />
            </label>
            <label>
              {t("期望引用", "Expected source")}
              <select name="expected">
                <option value="">{t("应拒答", "Should abstain")}</option>
                {[...rows.values()]
                  .filter((r) => r.usable)
                  .map((item) => (
                    <option key={item.ref} value={item.ref}>
                      {lot(item.volume)} · {item.location} ·{" "}
                      {item.effective.slice(0, 34)}
                    </option>
                  ))}
              </select>
            </label>
            <button>{t("登记测试问题", "Add test")}</button>
          </form>
          <button
            type="button"
            onClick={() => void request({ action: "evaluate" })}
          >
            {t("同题对照", "Run comparison")}
          </button>
          {data.evaluation &&
            Object.entries(data.evaluation.runs).map(([key, run]) => (
              <div key={key}>
                <p>
                  {labels[key]} · {t("命中前五", "Top 5")} {run.hits}/
                  {run.positive} · {t("正确", "Correct")} {run.correct}/{run.n}{" "}
                  · {t("无结果", "No results")} {run.refused} · {run.elapsed_ms}{" "}
                  ms
                </p>
                {run.cases.map((c) => (
                  <small key={c.id}>
                    {c.role} · {c.id.slice(0, 8)} ·{" "}
                    {c.first
                      ? "#" + c.first
                      : c.correct
                        ? t("正确拒答", "Abstained")
                        : t("需排查", "Review")}{" "}
                  </small>
                ))}
              </div>
            ))}
        </details>
        {manager && (
          <details>
            <summary>{t("本机词向量索引", "Local word-vector index")}</summary>
            <p>
              {t(
                "默认关闭。只读取运维配置的本机词向量表，来源或授权变化时自动回落原生检索。",
                "Disabled by default. Uses only an operator-provided local vector table. Source and access changes trigger lexical fallback.",
              )}
            </p>
            {Object.entries(state.indices).map(([key, index]) => (
              <p key={key}>
                {labels[key]} ·{" "}
                {index
                  ? index.current
                    ? index.count +
                      "/" +
                      state.available +
                      " · " +
                      t("缺失", "missing") +
                      " " +
                      index.missing +
                      " · " +
                      index.dimension +
                      "D · " +
                      index.model.slice(0, 10)
                    : t("需重建", "Stale")
                  : t("未建立", "Empty")}
              </p>
            ))}
            <div className={styles.toolbar}>
              {["build", "activate", "rollback", "purge"].map((action) => (
                <button
                  type="button"
                  key={action}
                  onClick={() => {
                    if (
                      action !== "purge" ||
                      window.confirm(
                        t(
                          "清除当前项目的向量索引？",
                          "Clear current project vectors?",
                        ),
                      )
                    )
                      void request({ action });
                  }}
                >
                  {labels[action]}
                </button>
              ))}
            </div>
          </details>
        )}
      </div>
    </details>
  );
}
