import { useId, useMemo, useState } from "react";
import {
  type Context,
  type Line,
  type Volume,
  type Copy,
  say,
} from "./v3-volumes-data";
import styles from "./v3-volumes.module.css";

const resolved = new Set(["approved", "exclude", "shared"]);
export const needsReview = (row: Line) => !resolved.has(row.status);
type Index = { first: Line; last: Line; pending: Line[] };
type Props = Pick<Context, "t" | "volume" | "name"> & {
  current?: Line;
  visit: (ref: string) => boolean;
  back?: () => void;
};

function indexVolume(volume: Volume) {
  const pages = new Map<number, Index>();
  const breaks = new Set<number>();
  const summary = volume.parts.map((part) => ({
    part,
    applicable: 0,
    reviewed: 0,
    proofs: 0,
    usable: 0,
    arbitrations: 0,
    firstPending: "",
  }));
  for (const range of [...volume.spans, ...volume.parts]) {
    if (range.start > 1) breaks.add(range.start - 1);
    if (range.end < volume.total) breaks.add(range.end);
  }
  for (const row of volume.rows) {
    if (!volume.parts[row.part - 1]?.readable) continue;
    const bucket = summary[row.part - 1];
    if (row.status !== "exclude" && row.status !== "shared") {
      bucket.applicable++;
      if (row.status === "approved") bucket.reviewed++;
      else if (!bucket.firstPending) bucket.firstPending = row.ref;
      if (row.needs_proof || row.check) {
        bucket.proofs++;
        if (row.check?.usable) bucket.usable++;
      }
      if (["mapping", "scope"].includes(row.status)) bucket.arbitrations++;
    }
    const index = pages.get(row.page) ?? { first: row, last: row, pending: [] };
    index.last = row;
    if (needsReview(row)) index.pending.push(row);
    pages.set(row.page, index);
  }
  const boundaries = [...breaks]
    .sort((a, b) => a - b)
    .map((left) => {
      const a = pages.get(left),
        b = pages.get(left + 1);
      return {
        left,
        unknown: !a || !b,
        pending: (a?.pending.length ?? 0) + (b?.pending.length ?? 0),
      };
    });
  return { pages, boundaries, summary };
}

export function VolumeNavigation({
  volume: v,
  t,
  name,
  current,
  visit,
  back,
}: Props) {
  const { pages, boundaries, summary } = useMemo(() => indexVolume(v), [v]);
  const [page, setPage] = useState(""),
    [error, setError] = useState(""),
    [selected, pick] = useState(0);
  const message = useId();
  const unresolved = boundaries.filter((item) => item.unknown || item.pending);
  const adjacent = Math.min(current?.page ?? 1, v.total - 1);
  const left =
    selected || unresolved[0]?.left || boundaries[0]?.left || adjacent;
  const extra = !boundaries.some((item) => item.left === left);
  const nextUnresolved =
    unresolved.find((item) => item.left > left) ??
    unresolved.find((item) => item.left !== left);
  function show(n: number) {
    setError("");
    pick(n);
  }
  function gap(n: number) {
    const part = v.parts.find((p) => p.start <= n && p.end >= n);
    return (
      n +
      " · " +
      (!part
        ? t(
            "清单缺页，请登记修正版。",
            "Missing from manifest. Register a corrected edition.",
          )
        : !part.readable && part.status === "done"
          ? t(
              "请重新核实本分册的授权和版本。",
              "Recheck access and version for this part.",
            )
          : t(
              "本页尚未完整读取。请检查分册 ",
              "Page not fully read. Check part ",
            ) + part.name)
    );
  }
  function go(n: number) {
    if (!Number.isInteger(n) || n < 1 || n > v.total) {
      setError(
        t("请输入有效的原页码，范围 1–", "Enter a whole page number from 1–") +
          v.total,
      );
      return;
    }
    const target = pages.get(n)?.first;
    if (!target) {
      setError(gap(n));
      return;
    }
    if (visit(target.ref)) {
      setError("");
      setPage("");
    }
  }
  function side(n: number, isLeft: boolean) {
    const index = pages.get(n);
    if (!index) return <div className={styles.alert}>{gap(n)}</div>;
    const edge = isLeft ? index.last : index.first;
    const next = index.pending[0];
    return (
      <section
        className={styles.stack}
        aria-label={t("原页核对 ", "Check page ") + n}
      >
        <strong>
          {n} · {v.parts[edge.part - 1].name}
        </strong>
        <small>
          {isLeft ? t("本页末条", "Last line") : t("下页首条", "First line")} ·{" "}
          {edge.owner ? name(edge.owner) : say(t, "unassigned")} ·{" "}
          {say(t, edge.status)}
        </small>
        <blockquote>{edge.text}</blockquote>
        <div className={styles.toolbar}>
          <button type="button" onClick={() => visit(edge.ref)}>
            {t("定位原页 ", "Open page ")}
            {n}
          </button>
          {next && (
            <button type="button" onClick={() => visit(next.ref)}>
              {t("本页待核 ", "Pending on page ")}
              {n} · {index.pending.length}
            </button>
          )}
        </div>
      </section>
    );
  }
  return (
    <div className={styles.stack}>
      <div className={styles.toolbar}>
        <label>
          {t("精确原页", "Exact page")}
          <input
            type="text"
            inputMode="numeric"
            maxLength={4}
            placeholder={"1–" + v.total}
            value={page}
            aria-invalid={!!error}
            aria-describedby={message}
            onChange={(e) => {
              setPage(e.target.value);
              setError("");
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                e.preventDefault();
                go(/^\d+$/.test(page) ? Number(page) : 0);
              }
            }}
          />
        </label>
        <button
          type="button"
          onClick={() => go(/^\d+$/.test(page) ? Number(page) : 0)}
        >
          {t("跳至原页", "Go to page")}
        </button>
        <button
          type="button"
          disabled={!current || current.page === 1}
          onClick={() => go((current?.page ?? 1) - 1)}
        >
          {t("上一页", "Previous page")}
        </button>
        <button
          type="button"
          disabled={!current || current.page === v.total}
          onClick={() => go((current?.page ?? v.total) + 1)}
        >
          {t("下一页", "Next page")}
        </button>
        {back && (
          <button type="button" onClick={back}>
            {t("返回原筛选与位置", "Return to filtered view")}
          </button>
        )}
      </div>
      <small
        id={message}
        role="status"
        className={error ? styles.alert : undefined}
      >
        {error ||
          t(
            "跳页按整卷顺序定位，可返回之前的筛选。",
            "Jump in original order and return to your previous filters.",
          )}
      </small>
      <details>
        <summary>
          {t("按分册核对完成度", "Review progress by part")} ·{" "}
          {summary.filter((s) => s.part.readable).length}/{summary.length}{" "}
          {t("已读", "read")}
        </summary>
        <ul className={styles.list}>
          {summary.map(
            ({
              part,
              reviewed,
              applicable,
              usable,
              proofs,
              arbitrations,
              firstPending,
            }) => (
              <li className={styles.partProgress} key={part.part}>
                <div>
                  <strong>
                    {part.start}–{part.end} · {part.name}
                  </strong>
                  {part.readable ? (
                    <div className={styles.progress}>
                      {applicable > 0 && (
                        <progress
                          aria-label={
                            part.name +
                            " · " +
                            t("适用条款已核", "Applicable lines reviewed")
                          }
                          max={applicable}
                          value={reviewed}
                        />
                      )}
                      <p>
                        {t("已核适用条款", "Applicable reviewed")} {reviewed}/
                        {applicable} · {t("可用证明", "With usable proof")}{" "}
                        {usable}/{proofs} ·{" "}
                        {t("本版待裁决", "Current decisions pending")}{" "}
                        {arbitrations}
                      </p>
                    </div>
                  ) : (
                    <p className={styles.alert}>
                      {t(
                        "未确认，不计入已核。",
                        "Unverified. Not counted as reviewed.",
                      )}
                    </p>
                  )}
                </div>
                {part.readable && (
                  <button
                    type="button"
                    onClick={() =>
                      firstPending ? visit(firstPending) : go(part.start)
                    }
                  >
                    {firstPending
                      ? t("首条待核", "First pending")
                      : t("查看", "Inspect")}{" "}
                    · {part.name}
                  </button>
                )}
              </li>
            ),
          )}
        </ul>
        {!!v.before.length && (
          <p>
            {t("另有旧版条款待确认", "Prior lines pending separately")} ·{" "}
            {v.before.filter((r) => r.pending).length}
          </p>
        )}
      </details>
      {v.total > 1 && (
        <details>
          <summary>
            {t("跨页核对", "Compare adjacent pages")}{" "}
            {boundaries.length > 0 && (
              <>
                · {t("分册与主责交界待核", "Part and owner boundaries pending")}{" "}
                {unresolved.length}/{boundaries.length}
              </>
            )}
          </summary>
          <div className={styles.stack}>
            <label>
              {t("交界原页", "Boundary pages")}
              <select
                value={left}
                onChange={(e) => show(Number(e.target.value))}
              >
                {extra && (
                  <option value={left}>
                    {left} / {left + 1} · {t("相邻原页", "Adjacent pages")}
                  </option>
                )}
                {boundaries.map((b) => (
                  <option key={b.left} value={b.left}>
                    {b.left} / {b.left + 1} ·{" "}
                    {b.unknown
                      ? t("缺页或待核读", "Missing or unread")
                      : b.pending
                        ? t("未核条款 ", "Pending lines ") + b.pending
                        : t("已核对", "Reviewed")}
                  </option>
                ))}
              </select>
            </label>
            <div className={styles.toolbar}>
              <button
                type="button"
                disabled={left <= 1}
                onClick={() => show(left - 1)}
              >
                {t("向前一页", "Shift back one page")}
              </button>
              <button
                type="button"
                disabled={left >= v.total - 1}
                onClick={() => show(left + 1)}
              >
                {t("向后一页", "Shift forward one page")}
              </button>
              <button
                type="button"
                disabled={!current || adjacent === left}
                onClick={() => show(adjacent)}
              >
                {t("对照当前页", "Compare current page")}
              </button>
              {nextUnresolved && (
                <button type="button" onClick={() => show(nextUnresolved.left)}>
                  {t("下一处待核交界", "Next pending boundary")}
                </button>
              )}
              <span role="status">
                {left} / {left + 1}
              </span>
            </div>
            <div className={styles.pair}>
              {side(left, true)}
              {side(left + 1, false)}
            </div>
          </div>
        </details>
      )}
    </div>
  );
}

type MatchRow = Pick<Line, "ref" | "page" | "text" | "mandatory"> & {
  pending?: boolean;
};

export function MappingPicker({
  rows,
  t,
  initial,
  field,
}: {
  rows: MatchRow[];
  t: Copy;
  initial?: string;
  field: "before" | "after";
}) {
  const pageSize = 20;
  const [chosen, choose] = useState<string[]>(initial ? [initial] : []);
  const [query, search] = useState("");
  const [selectedOnly, selectOnly] = useState(false);
  const [index, move] = useState(
    Math.max(
      0,
      Math.floor(rows.findIndex((r) => r.ref === initial) / pageSize),
    ),
  );
  const visible = rows.filter((row) =>
    selectedOnly
      ? chosen.includes(row.ref)
      : !query ||
        row.text.toLowerCase().includes(query.toLowerCase()) ||
        String(row.page) === query,
  );
  const end = Math.max(0, Math.ceil(visible.length / pageSize) - 1);
  const start = Math.min(end, index) * pageSize;
  const label = field === "before" ? t("旧版", "Prior") : t("新版", "Current");
  return (
    <div className={styles.stack}>
      <label>
        {field === "before"
          ? t("旧版原页或关键词", "Old page or keyword")
          : t("新版原页或关键词", "New page or keyword")}
        <input
          type="search"
          value={query}
          onChange={(e) => {
            e.stopPropagation();
            search(e.target.value);
            move(0);
            selectOnly(false);
          }}
        />
      </label>
      <div className={styles.toolbar}>
        <button
          type="button"
          aria-pressed={selectedOnly}
          onClick={() => {
            selectOnly(!selectedOnly);
            move(0);
          }}
        >
          {t("只看已选", "Show selected")} · {label} {chosen.length}/12
        </button>
        <span role="status">
          {visible.length ? start + 1 : 0}–
          {Math.min(start + pageSize, visible.length)} / {visible.length}
        </span>
      </div>
      {chosen.map((ref) => (
        <input key={ref} type="hidden" name={field} value={ref} />
      ))}
      <div className={styles.scroller} key={start}>
        {!visible.length && (
          <p>{t("没有符合条件的条款。", "No matching lines.")}</p>
        )}
        {visible.slice(start, start + pageSize).map((r) => (
          <label key={r.ref} className={styles.check}>
            <input
              type="checkbox"
              checked={chosen.includes(r.ref)}
              disabled={chosen.length >= 12 && !chosen.includes(r.ref)}
              onChange={(e) =>
                choose(
                  e.target.checked
                    ? [...chosen, r.ref]
                    : chosen.filter((id) => id !== r.ref),
                )
              }
            />
            {r.page} · {r.text}{" "}
            {r.mandatory ? t("（强制）", " (mandatory)") : ""}{" "}
            {r.pending === false ? t("（已处理）", " (handled)") : ""}
          </label>
        ))}
      </div>
      {end > 0 && (
        <div className={styles.toolbar}>
          <button
            type="button"
            disabled={!start}
            onClick={() => move(start / pageSize - 1)}
          >
            {label} · {t("上 20 条", "Previous 20")}
          </button>
          <button
            type="button"
            disabled={start / pageSize === end}
            onClick={() => move(start / pageSize + 1)}
          >
            {label} · {t("下 20 条", "Next 20")}
          </button>
        </div>
      )}
    </div>
  );
}
