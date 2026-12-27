import styles from "./r19-submission.module.css";

export type Submission = {
  window: "h4" | "h24" | "h48" | "later" | "unknown" | "stopped" | "watch";
  revision_id?: string;
  previous?: string;
  shift_minutes?: number;
  comparison_missing?: boolean;
};

type Candidate = {
  submission?: Submission;
  ownership: "none" | "mine" | "other";
  deadline: string | null;
};

const within48h = (r: Candidate) =>
  ["h4", "h24", "h48"].includes(r.submission?.window ?? "");
const windows = {
  全部时点: () => true,
  "4 小时内": (r: Candidate) => r.submission?.window === "h4",
  "24 小时内": (r: Candidate) =>
    r.submission?.window === "h4" || r.submission?.window === "h24",
  "48 小时内": within48h,
  临期未认领: (r: Candidate) => within48h(r) && r.ownership === "none",
  更正提前: (r: Candidate) => (r.submission?.shift_minutes ?? 0) < 0,
  时点不明: (r: Candidate) => r.submission?.window === "unknown",
  停办核对: (r: Candidate) => r.submission?.window === "stopped",
};
export type SubmissionWindow = keyof typeof windows;

export function byWindow<T extends Candidate>(
  rows: T[],
  key: SubmissionWindow,
) {
  if (key === "全部时点") return rows;
  return rows
    .filter(windows[key])
    .sort(
      (a, b) =>
        (a.deadline ? Date.parse(a.deadline) : Infinity) -
        (b.deadline ? Date.parse(b.deadline) : Infinity),
    );
}

// The API returns Beijing timestamps or date-only evidence. Preserve precision.
export const time = (v: string | null) =>
  v?.slice(0, 16).replace("T", " ") ?? "待核";

export function SubmissionFilters({
  rows,
  selected,
  select,
  asOf,
}: {
  rows: Candidate[];
  selected: SubmissionWindow;
  select: (window: SubmissionWindow) => void;
  asOf: string;
}) {
  return (
    <section className={styles.toolbar} aria-label="递交时间">
      <div className={styles.title}>
        <strong>递交截止</strong>
        <small>
          截至 <time dateTime={asOf}>{time(asOf)}</time> · 北京时间
        </small>
      </div>
      <div className={styles.choices} role="group" aria-label="按递交期限筛选">
        {(Object.keys(windows) as SubmissionWindow[]).map((key) => (
          <button
            key={key}
            type="button"
            aria-pressed={selected === key}
            onClick={() => select(key === selected ? "全部时点" : key)}
          >
            {key} <span>{rows.filter(windows[key]).length}</span>
          </button>
        ))}
      </div>
      <small>
        按递交时点筛选，临期指 48
        小时内。核读期限仅供团队内部安排。刷新时点可重新核对。
      </small>
    </section>
  );
}

function shift(value: number) {
  const minutes = Math.abs(value);
  if (!minutes) return "与上次相同";
  const hours = Math.floor(minutes / 60),
    rest = minutes % 60;
  return (
    (value < 0 ? "提前 " : "延后 ") +
    (hours ? hours + " 小时" : "") +
    (rest ? (hours ? " " : "") + rest + " 分钟" : "")
  );
}

export function SubmissionLabel({ row }: { row: Candidate }) {
  const window = row.submission?.window;
  const value = row.submission?.shift_minutes;
  if (!window) return null;
  const label =
    window === "h4"
      ? "4 小时内截止"
      : window === "h24"
        ? "24 小时内截止"
        : window === "h48"
          ? "48 小时内截止"
          : "";
  if (!label && value === undefined && !row.submission?.comparison_missing)
    return null;
  return (
    <small
      className={styles.flag}
      data-hot={window === "h4" || (value ?? 0) < 0}
    >
      {[
        label,
        within48h(row) && row.ownership === "none" && "未认领",
        value !== undefined && shift(value),
        row.submission?.comparison_missing && "上次时点待核",
      ]
        .filter(Boolean)
        .join(" · ")}
    </small>
  );
}

export function SubmissionDetail({
  row,
  asOf,
  hours,
}: {
  row: Candidate;
  asOf?: string;
  hours?: number;
}) {
  const timing = row.submission;
  if (!timing || !row.deadline) return null;
  const capped =
    asOf &&
    hours &&
    Date.parse(row.deadline) < Date.parse(asOf) + hours * 3600000;
  if (!(timing.previous || timing.comparison_missing || capped)) return null;
  return (
    <div className={styles.detail}>
      {timing.previous && timing.shift_minutes !== undefined && (
        <p>
          递交时点{shift(timing.shift_minutes)}。上次 {time(timing.previous)}
          ，本次 {time(row.deadline)}。请复核本包更正原文。
        </p>
      )}
      {timing.comparison_missing && (
        <p>上次时点不明，不能判断本次是否提前。请回查上一版和对应标包。</p>
      )}
      {capped && (
        <p role="status">
          距递交不足 {hours} 小时。认领后核读期限最晚至 {time(row.deadline)}
          ，以保存时核对的时点为准。
        </p>
      )}
    </div>
  );
}
