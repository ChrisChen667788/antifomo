import { useId, useRef, useState } from "react";
import { secondaryClass } from "./ui";
import { time } from "./r19-submission";
import styles from "./r19-shift.module.css";

const buckets = {
  claim: ["今日待认领", "销售认领并确认报名和资源"],
  follow: ["今日已有人跟进", "销售核实递交安排，已核读仍需确认是否递交"],
  recheck: ["时点须复验", "售前核对最新公告、标包与更正后时点"],
  stopped: ["已停办或已过期", "销售暂停递交，回查终止、结果或延期"],
  later: ["后续或意向", "销售跟踪后续日期和正式采购公告"],
} as const;
export type ShiftBucket = keyof typeof buckets;
const keys = Object.keys(buckets) as ShiftBucket[];
type Counts = Record<ShiftBucket, number>;

export function countShift(rows: { shift?: ShiftBucket }[]) {
  if (!rows.length) return;
  const counts: Counts = {
    claim: 0,
    follow: 0,
    recheck: 0,
    stopped: 0,
    later: 0,
  };
  for (const { shift } of rows) {
    if (!shift || !keys.includes(shift)) return;
    counts[shift]++;
  }
  return counts;
}

// Only controlled labels, the server's snapshot date and aggregate counts
// reach the clipboard. No query, titles, identifiers, excerpts or owners.
function handoffLines(
  counts: Counts,
  asOf: string,
  truncated: boolean,
  filtered: boolean,
) {
  const total = keys.reduce((n, key) => n + counts[key], 0);
  const scope = filtered ? "当前筛选" : "当前可见范围";
  return [
    "采购跟进 · " + time(asOf) + " 北京时间 · " + scope + " " + total + " 条",
    truncated
      ? "范围截断。只核查了最近 150 份可见公告，不能确认今日待认领总数。请先补查关联。"
      : "以当日正式递交截止为准，不含尚待复验的时点。",
    ...keys
      .filter((key) => counts[key] > 0)
      .map(
        (key) =>
          buckets[key][0] + " " + counts[key] + " 条 · " + buckets[key][1],
      ),
  ].join("\n");
}

type Props = {
  counts: Counts;
  asOf: string;
  truncated: boolean;
  filtered: boolean;
  active: boolean;
  selected?: ShiftBucket;
  toggle: () => void;
  choose: (key: ShiftBucket) => void;
};

export function ShiftSummary({
  counts,
  asOf,
  truncated,
  filtered,
  active,
  selected,
  toggle,
  choose,
}: Props) {
  const control = useId();
  const text = useRef<HTMLTextAreaElement>(null);
  const [notice, setNotice] = useState("");
  const total = keys.reduce((n, key) => n + counts[key], 0);
  const summary = handoffLines(counts, asOf, truncated, filtered);
  async function copy() {
    const original = text.current;
    try {
      await navigator.clipboard.writeText(summary);
      if (original === text.current) setNotice("已复制交班摘要。");
    } catch {
      if (original !== text.current) return;
      setNotice("无法直接复制，请手动复制已选中的摘要。");
      original?.focus();
      original?.select();
    }
  }
  return (
    <section className={styles.shift} aria-label="班前交接">
      <div className={styles.head}>
        <strong>班前交接</strong>
        <small>
          {filtered ? "当前筛选" : "当前可见范围"} · {total} 条跟进
        </small>
        <button
          type="button"
          className={secondaryClass}
          aria-expanded={active}
          aria-controls={active ? control : undefined}
          onClick={() => {
            setNotice("");
            toggle();
          }}
        >
          {active ? "返回原筛选" : "按此范围交班"}
        </button>
      </div>
      {active && (
        <div id={control} className={styles.body}>
          <p>
            截至 {time(asOf)}{" "}
            北京时间，按正式递交截止划分今天的任务。已核读不代表已经递交。
          </p>
          {truncated && (
            <p role="status" className={styles.warning}>
              范围截断，无法确认今天必须认领的数量。请先补查其余公告。
            </p>
          )}
          <div className={styles.list} role="group" aria-label="按岗位核对交班">
            {keys.map((key) => (
              <button
                key={key}
                type="button"
                disabled={!counts[key]}
                onClick={() => choose(key)}
                aria-pressed={selected === key}
              >
                <strong>
                  {buckets[key][0]} ·{" "}
                  {truncated && (key === "claim" || key === "follow")
                    ? "待核"
                    : counts[key]}
                </strong>
                <span>{buckets[key][1]}</span>
              </button>
            ))}
          </div>
          <label htmlFor={control + "-text"}>
            交班摘要 · 仅含范围、时点、计数与岗位动作
          </label>
          <textarea
            id={control + "-text"}
            value={summary}
            rows={5}
            readOnly
            ref={text}
          />
          <div className={styles.head}>
            <button type="button" className={secondaryClass} onClick={copy}>
              复制交班摘要
            </button>
            <span role="status">{notice}</span>
          </div>
          <p role="status">
            {selected
              ? "已筛出" +
                buckets[selected][0] +
                "的 " +
                counts[selected] +
                " 条跟进"
              : "选择岗位动作可定位对应跟进。"}
          </p>
        </div>
      )}
    </section>
  );
}
