import { useLayoutEffect, useRef, useState } from "react";
import type { SkillFields } from "@/lib/api/commercial-memory";
import type { readCard } from "./skill-field";
import ui from "./r21-learning.module.css";

export type ProcedurePool = {
  cards: ReturnType<typeof readCard>;
  index?: number;
  next?: number;
  pages: number[];
  remaining: () => number;
  generation: number;
};
const normalize = (v: string) => v.normalize("NFKC").trim().toLowerCase();
const aliases: Record<string, string[]> = {
  sales: ["销售", "sales"],
  sa: ["售前", "sa", "presales", "pre-sales", "pre sales"],
  delivery: ["交付", "delivery"],
  service: ["服务", "service"],
  legal: ["法务", "legal"],
  finance: ["财务", "finance"],
  manager: ["负责人", "manager"],
};
function sameJob(role: string, job: string) {
  return normalize(role)
    .split(/[,、;\/&|+]/)
    .some((name) => aliases[job]?.includes(name.trim()));
}
const fields = [
  "question",
  "stop",
  "counterexample",
  "steps",
  "alternative",
  "handoff",
  "verify",
] as const;
const labels = {
  question: ["先问", "Ask first"],
  stop: ["暂停条件", "Stop when"],
  counterexample: ["不适用", "Counterexample"],
  steps: ["操作步骤", "Steps"],
  alternative: ["替代办法", "Alternative"],
  handoff: ["交接物", "Handoff"],
  verify: ["复核方法", "Verification"],
};
const filters = {
  all: ["全部带教内容", "All playbooks"],
  question: ["有带教追问", "With a question"],
  counterexample: ["有不适用示例", "With a counterexample"],
  alternative: ["有替代办法", "With an alternative"],
  verify: ["有复核方法", "With verification"],
};
type Filter = keyof typeof filters;
function includes(fields: SkillFields, terms: string[]) {
  const values = Object.values(fields)
    .filter((v): v is string => typeof v === "string")
    .map(normalize);
  return terms.every((word) => values.some((value) => value.includes(word)));
}

export function LessonPlaybooks({
  pool,
  job,
  en,
  busy,
  canLink,
  change,
  turn,
  expire,
}: {
  pool: ProcedurePool;
  job: string;
  en: boolean;
  busy: boolean;
  canLink: boolean;
  change: (index?: number) => void;
  turn: (pages: number[]) => void;
  expire: () => void;
}) {
  const [query, search] = useState("");
  const [same, limit] = useState(false);
  const [filter, choose] = useState<Filter>("all");
  const t = (cn: string, eng: string) => (en ? eng : cn);
  const i = en ? 1 : 0;
  const active = pool.index === undefined ? undefined : pool.cards[pool.index];
  const terms = normalize(query).split(/\s+/).filter(Boolean);
  const matches = pool.cards
    .map(({ fields }, index) => ({
      fields,
      index,
      relevant: sameJob(fields.role, job),
    }))
    .filter(
      ({ fields, relevant }) =>
        (!same || relevant) &&
        (filter === "all" || fields[filter]?.trim()) &&
        includes(fields, terms),
    );
  const first = useRef<HTMLButtonElement>(null);
  const finder = useRef<HTMLInputElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => {
    (finder.current ?? heading.current)?.focus();
  }, []);
  const hasFilter = !!query || same || filter !== "all";
  const clipped = active && !matches.some((r) => r.index === pool.index);
  function clear() {
    search("");
    limit(false);
    choose("all");
    finder.current?.focus();
  }
  function check() {
    if (document.hidden || pool.remaining() <= 0) {
      expire();
      return false;
    }
    return true;
  }
  return (
    <section
      className={ui.playbooks}
      aria-label={t("本页本地操作卡", "Current local playbooks")}
    >
      <h3 tabIndex={-1} ref={heading}>
        {t("本地操作卡", "Local playbooks")} · {t("第 ", "Page ")}
        {pool.pages.length}
        {t(" 页", "")}
      </h3>
      <small>
        {t(
          "限当前项目已复核卡片，最多展示 25 秒。翻页重新核验授权。",
          "Reviewed cards in this project only, displayed for up to 25 seconds. Each page is checked again.",
        )}
      </small>
      {pool.cards.length > 0 ? (
        <>
          <div className={ui.finder}>
            <input
              type="search"
              ref={finder}
              value={query}
              placeholder={t(
                "场景、交接物或停用条件",
                "Scenario, handoff or stop condition",
              )}
              aria-label={t("查找本页操作卡", "Search this page of playbooks")}
              onChange={(e) => search(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.nativeEvent.isComposing ||
                  e.ctrlKey ||
                  e.metaKey ||
                  e.altKey ||
                  e.shiftKey
                )
                  return;
                if (e.key === "Enter" || e.key === "ArrowDown") {
                  e.preventDefault();
                  first.current?.focus();
                } else if (e.key === "Escape" && hasFilter) {
                  e.preventDefault();
                  e.stopPropagation();
                  clear();
                }
              }}
            />
            <select
              value={filter}
              aria-label={t("带教内容", "Coaching content")}
              onChange={(e) => choose(e.target.value as Filter)}
            >
              {(Object.keys(filters) as Filter[]).map((k) => (
                <option value={k} key={k}>
                  {filters[k][i]}
                </option>
              ))}
            </select>
            <button
              type="button"
              aria-pressed={same}
              onClick={() => limit(!same)}
            >
              {t("仅同岗", "Same role only")}
            </button>
          </div>
          <div className={ui.row}>
            <span role="status">
              {t("本页匹配", "Matched on this page")} · {matches.length} /{" "}
              {pool.cards.length}
            </span>
            {hasFilter && (
              <button type="button" onClick={clear}>
                {t("清除筛选", "Clear filters")}
              </button>
            )}
          </div>
          {same && (
            <small>
              {t(
                "按卡片中的岗位名称匹配，其他写法请在全部卡片中查找。",
                "Matched by role label. Check all cards for other spellings.",
              )}
            </small>
          )}
          {active && (
            <div className={ui.pinned}>
              <strong>
                {t("已选操作卡", "Selected playbook")} · {active.fields.role} ·{" "}
                {active.fields.applies} · v{active.pin.card_revision}
              </strong>
              {clipped && (
                <button type="button" onClick={clear}>
                  {t(
                    "显示筛选外的已选卡",
                    "Show selected card outside filters",
                  )}
                </button>
              )}
              <button type="button" disabled={busy} onClick={() => change()}>
                {t("取消关联", "Unlink playbook")}
              </button>
            </div>
          )}
          {matches.map(({ fields: values, index, relevant }, n) => (
            <Procedure
              key={pool.cards[index].pin.memory_id}
              {...{ values, en, relevant }}
              refTarget={n === 0 ? first : undefined}
              link={
                canLink
                  ? () => {
                      if (check()) change(index);
                    }
                  : undefined
              }
              selected={index === pool.index}
              busy={busy}
            />
          ))}
        </>
      ) : (
        <p>
          {t(
            "本页没有适用的本地操作卡。",
            "No eligible local procedures on this page.",
          )}
        </p>
      )}
      {(pool.pages.length > 1 || pool.next !== undefined) && (
        <div className={ui.row}>
          {pool.pages.length > 1 && (
            <button
              type="button"
              disabled={busy || !!active}
              onClick={() => {
                if (check()) turn(pool.pages.slice(0, -1));
              }}
            >
              {t("上一页", "Previous page")}
            </button>
          )}
          {pool.next !== undefined && (
            <button
              type="button"
              disabled={busy || !!active}
              onClick={() => {
                if (check() && pool.next !== undefined)
                  turn([...pool.pages, pool.next]);
              }}
            >
              {t("下一页", "Next page")}
            </button>
          )}
          {active && (
            <small>
              {t("翻页前请先取消关联。", "Unlink before changing pages.")}
            </small>
          )}
        </div>
      )}
    </section>
  );
}

function Procedure({
  values,
  en,
  relevant,
  refTarget,
  link,
  selected,
  busy,
}: {
  values: SkillFields;
  en: boolean;
  relevant: boolean;
  refTarget?: React.Ref<HTMLButtonElement>;
  link?: () => void;
  selected: boolean;
  busy: boolean;
}) {
  const [expanded, expand] = useState(false);
  const i = en ? 1 : 0;
  return (
    <div className={ui.procedure}>
      <button
        type="button"
        ref={refTarget}
        aria-expanded={expanded}
        onClick={() => expand(!expanded)}
      >
        {values.role} · {values.applies}
      </button>
      {expanded && (
        <>
          {!relevant && (
            <small>
              {en
                ? "Different role label. Verify applicability before reuse."
                : "岗位名称不一致，请核对适用范围。"}
            </small>
          )}
          <dl>
            {fields.map(
              (k) =>
                values[k]?.trim() && (
                  <div key={k} data-stop={k === "stop"}>
                    <dt>{labels[k][i]}</dt>
                    <dd>{values[k]}</dd>
                  </div>
                ),
            )}
          </dl>
          {link && (
            <button type="button" disabled={busy || selected} onClick={link}>
              {selected
                ? en
                  ? "Selected"
                  : "已选中"
                : en
                  ? "Use this playbook"
                  : "选择这张操作卡"}
            </button>
          )}
        </>
      )}
    </div>
  );
}
