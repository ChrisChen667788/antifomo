"use client";

import styles from "./legacy-research-progress-card.module.css";

type LegacyResearchProgressCardProps = {
  progress: number;
  stateLabel: string;
  stageLabel: string;
  stageMessage: string;
  modeLabel: string;
  estimatedMinutes: number;
  keywordGroups: string[];
  modeHint: string;
  activePipelineLabel: string;
  recoveryAttempt?: number;
  recoveryLimit?: number;
  previousRound?: {
    progress: number;
    stageLabel: string;
    acceptedSourceCount?: number;
  } | null;
  pipelineStages: Array<{
    key: "fetch" | "clean" | "analyze";
    label: string;
    value: number;
    summary: string;
    status: "done" | "active" | "pending";
  }>;
};

function clampProgress(value: number) {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(100, value));
}

function splitModeHint(value: string) {
  return value
    .split(/[。；;]+/)
    .map((item) => item.trim())
    .filter(Boolean)
    .slice(0, 2);
}

export function LegacyResearchProgressCard({
  progress,
  stateLabel,
  stageLabel,
  stageMessage,
  modeLabel,
  estimatedMinutes,
  keywordGroups,
  modeHint,
  activePipelineLabel,
  recoveryAttempt = 0,
  recoveryLimit,
  previousRound,
  pipelineStages,
}: LegacyResearchProgressCardProps) {
  const safeProgress = clampProgress(progress);
  const isRecovery = recoveryAttempt > 0;
  const displayedProgress = isRecovery && previousRound
    ? clampProgress(previousRound.progress)
    : safeProgress;
  const safeRecoveryLimit = Math.max(0, Number(recoveryLimit || 0));
  const recoveryRoundLabel = safeRecoveryLimit > 0
    ? `第 ${recoveryAttempt}/${safeRecoveryLimit} 轮补证复核`
    : `第 ${recoveryAttempt} 轮补证复核`;
  const ringSize = 90;
  const strokeWidth = 10;
  const radius = (ringSize - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const dashLength = circumference * Math.max(0.1, displayedProgress / 100);
  const dashOffset = circumference - dashLength;
  const sweepLength = Math.max(circumference * 0.14, 18);
  const hintLines = splitModeHint(modeHint);

  return (
    <section
      data-testid="research-progress-card"
      className={`af-progress-card ${styles.card}`}
    >
      <div className="af-progress-row">
        <div className="af-progress-main">
          <div className="af-progress-ring">
            <div className="af-progress-ring-bg" />
            <svg
              viewBox={`0 0 ${ringSize} ${ringSize}`}
              className="af-progress-ring-svg"
              aria-hidden="true"
            >
              <defs>
                <linearGradient id="afResearchRingGradient" x1="0%" y1="100%" x2="100%" y2="0%">
                  <stop offset="0%" stopColor="#6c63ff" />
                  <stop offset="34%" stopColor="#5f6fff" />
                  <stop offset="72%" stopColor="#3e8eff" />
                  <stop offset="100%" stopColor="#1fb3ff" />
                </linearGradient>
                <filter id="afResearchRingGlow" x="-60%" y="-60%" width="220%" height="220%">
                  <feGaussianBlur stdDeviation="1.05" result="coloredBlur" />
                  <feMerge>
                    <feMergeNode in="coloredBlur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>
              <circle
                cx={ringSize / 2}
                cy={ringSize / 2}
                r={radius}
                fill="none"
                stroke="var(--af-border-subtle)"
                strokeWidth={strokeWidth}
              />
              <circle
                cx={ringSize / 2}
                cy={ringSize / 2}
                r={radius}
                fill="none"
                stroke="url(#afResearchRingGradient)"
                strokeWidth={strokeWidth}
                strokeLinecap="round"
                strokeDasharray={circumference}
                strokeDashoffset={dashOffset}
                filter="url(#afResearchRingGlow)"
                className="af-research-ring-glow"
              />
              <g className="af-research-ring-sweep">
                <circle
                  cx={ringSize / 2}
                  cy={ringSize / 2}
                  r={radius}
                  fill="none"
                  stroke="var(--af-surface-elevated)"
                  strokeWidth={Math.max(2, strokeWidth - 5)}
                  strokeLinecap="round"
                  strokeDasharray={`${sweepLength} ${circumference}`}
                  strokeDashoffset={dashOffset + 8}
                  opacity="0.82"
                />
              </g>
            </svg>

            <div className="af-progress-center">
              <span className="af-progress-percent">
                {Math.round(displayedProgress)}%
              </span>
              <span className="af-progress-pill">
                {modeLabel}
              </span>
              <span className="af-progress-center-label">{isRecovery ? "上轮完成" : "进度"}</span>
            </div>
          </div>

          <div className="af-progress-copy">
            <p className="text-[11px] font-semibold tracking-[0.08em] text-slate-400">{stateLabel}</p>
            {isRecovery ? (
              <div
                className="mt-2 rounded-xl border border-sky-100 bg-sky-50/80 px-3 py-2.5 text-[12px] leading-5 text-sky-800"
                data-testid="research-recovery-progress-context"
              >
                <p className="font-semibold">{recoveryRoundLabel} · 本轮 {Math.round(safeProgress)}%</p>
                <p className="mt-0.5 text-sky-700">
                  上一轮研究已 100% 完成；因证据门禁未通过，当前正在独立补证复核。原任务与已有证据均已保留，并未归零。
                </p>
                {previousRound ? (
                  <p className="mt-1 text-sky-700" data-testid="research-previous-round-summary">
                    上一轮：{previousRound.stageLabel} · {Math.round(clampProgress(previousRound.progress))}%
                    {typeof previousRound.acceptedSourceCount === "number"
                      ? ` · 已保留 ${previousRound.acceptedSourceCount} 条有效来源`
                      : ""}
                  </p>
                ) : null}
                <div
                  className="mt-2 h-1.5 overflow-hidden rounded-full bg-sky-100"
                  aria-label={`本轮补证复核进度 ${Math.round(safeProgress)}%`}
                >
                  <div
                    className="h-full rounded-full bg-sky-500 transition-[width]"
                    style={{ width: `${safeProgress}%` }}
                  />
                </div>
              </div>
            ) : null}
            <h3 className="mt-1.5 text-[30px] font-semibold tracking-[-0.05em] text-slate-900 md:text-[34px]">
              {stageLabel}
            </h3>
            <p className="mt-2 max-w-3xl text-[14px] leading-6 text-slate-500">
              <span className="font-semibold text-slate-600">{modeLabel}</span>
              <span className="px-1.5 text-slate-300">·</span>
              <span>{stageMessage}</span>
            </p>
            {keywordGroups.length ? (
              <div className="mt-2.5 flex flex-wrap gap-2">
                {keywordGroups.map((group) => (
                  <span
                    key={group}
                    className="rounded-full border border-sky-100/90 bg-sky-50/88 px-3 py-1 text-[11px] font-medium text-sky-700"
                  >
                    {group}
                  </span>
                ))}
              </div>
            ) : null}
            {pipelineStages.length ? (
              <div className="af-progress-pipeline">
                {pipelineStages.map((stage) => (
                  <div
                    key={stage.key}
                    className={`af-progress-stage af-progress-stage-${stage.status}`}
                  >
                    <div className="af-progress-stage-topline">
                      <span className="af-progress-stage-label">{stage.label}</span>
                      <span className="af-progress-stage-badge">
                        {stage.status === "done" ? "完成" : stage.status === "active" ? "进行中" : "等待"}
                      </span>
                    </div>
                    <p className="af-progress-stage-summary">{stage.summary}</p>
                    {stage.value > 0 ? (
                      <p className="af-progress-stage-value">已处理 {stage.value}</p>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : null}
            <p className="mt-3 text-[11px] font-medium text-slate-400">预计耗时 · {estimatedMinutes} min</p>
          </div>
        </div>

        <div className="af-progress-mode">
          <p className="text-[11px] font-semibold tracking-[0.08em] text-slate-400">{modeLabel}</p>
          <div className="af-progress-phase-pill">阶段 · {activePipelineLabel}</div>
          <div className="mt-2 space-y-1.5">
            {hintLines.map((line) => (
              <p key={line} className="leading-6 text-slate-600">
                {line}
              </p>
            ))}
            {hintLines.length === 0 ? <p className="leading-6 text-slate-600">{modeHint}</p> : null}
          </div>
        </div>
      </div>
    </section>
  );
}
