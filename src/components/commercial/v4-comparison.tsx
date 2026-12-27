import styles from "./clause-reader.module.css";

type Result = {
  samples: number;
  missed: number;
  hard_missed: number;
  false_positive: number;
  unavailable: number;
  elapsed_ms: number;
  rows: {
    case: string;
    stage: string;
    error?: string;
    actual: string[];
    expected: string[];
    missed: string[];
    extra: string[];
    critical: string[];
  }[];
};
export type Comparison = {
  rules: Result;
  current: Result;
  candidate: Result;
  at: string;
  version: string;
  blocked: string[];
  manifest: string;
  configs: {
    current: { name: string; digest: string };
    candidate: { name: string; digest: string };
  };
};
type Props = {
  report: Comparison;
  en: boolean;
  locked: boolean;
  canActivate: boolean;
  activate: () => void;
};

export function RuntimeComparison({
  report,
  en,
  locked,
  canActivate,
  activate,
}: Props) {
  const tr = (cn: string, us: string) => (en ? us : cn);
  const arms = [
    ["rules", tr("原生规则", "Rules")],
    ["current", "Ollama"],
    ["candidate", "llama.cpp"],
  ] as const;
  const eligible = report.blocked.length === 0;
  return (
    <section aria-label={tr("本地模型同题对比", "Offline paired comparison")}>
      <b>
        {tr("固定合成题", "Synthetic set")} · {report.rules.samples} ·{" "}
        {report.version}
      </b>
      <small style={{ display: "block" }}>
        {report.at} ·{" "}
        {tr(
          "失败计入分母，耗时为整批，不代表生产表现。",
          "Failures count. Durations cover the entire batch, not production.",
        )}
      </small>
      <ol className={styles.matches}>
        {arms.map(([arm, label]) => {
          const result = report[arm];
          return (
            <li key={arm}>
              <strong>{label}</strong> · {tr("漏项", "Misses")} {result.missed}{" "}
              · {tr("硬性漏项", "Critical misses")} {result.hard_missed} ·{" "}
              {tr("误报", "False positives")} {result.false_positive} ·{" "}
              {tr("不可用", "Unavailable")} {result.unavailable}/
              {result.samples} · {result.elapsed_ms} ms
              <details>
                <summary>{tr("逐题核对", "Inspect cases")}</summary>
                {result.rows.map((r) => (
                  <p key={r.case}>
                    {r.case} · {r.stage} · {tr("预期", "Expected")}{" "}
                    {r.expected.join(", ") || "—"} · {tr("命中", "Observed")}{" "}
                    {r.error || r.actual.join(", ") || "—"}
                    {r.critical.length
                      ? " · " +
                        tr("硬性漏项", "Critical omission") +
                        " " +
                        r.critical.join(", ")
                      : ""}
                  </p>
                ))}
              </details>
            </li>
          );
        })}
      </ol>
      <details>
        <summary>{tr("受测版本摘要", "Compared identities")}</summary>
        <p style={{ overflowWrap: "anywhere" }}>
          {report.configs.current.name} · {report.configs.current.digest}
        </p>
        <p style={{ overflowWrap: "anywhere" }}>
          {report.configs.candidate.name} · {report.configs.candidate.digest}
        </p>
        <p style={{ overflowWrap: "anywhere" }}>
          {tr("题集", "Dataset")} · {report.manifest}
        </p>
      </details>
      {!eligible && (
        <p role="status">
          {tr(
            "未达到启用条件，保留当前运行时。",
            "Activation blocked. Current runtime retained.",
          )}{" "}
          {report.blocked.join(" · ")}
        </p>
      )}
      {eligible && canActivate && (
        <button type="button" disabled={locked} onClick={activate}>
          {tr(
            "已核对结果，本项目切到 llama.cpp",
            "Accept results and switch this project to llama.cpp",
          )}
        </button>
      )}
    </section>
  );
}
