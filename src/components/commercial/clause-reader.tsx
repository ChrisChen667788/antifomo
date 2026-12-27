import { useEffect, useRef, useState } from "react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import type { Board } from "./r21-promises";
import styles from "./clause-reader.module.css";
import { LocalRunner } from "./v4-runner";

type Comparison = {
  mode: "local" | "rules";
  revision: number;
  signal_revision: string;
  span_id: string;
  reason: string;
  lines: number;
  review_required: true;
  metrics: { model?: string; generation_ms?: number };
  matches: {
    text: string;
    line: number;
    topic: string;
    rule: boolean;
    model: boolean;
  }[];
  unmatched: string[];
};
type Props = {
  board: Board;
  en: boolean;
  endpoint: string;
  token: string;
  onAccessError: (e: CommercialApiError) => void;
};

export function ClauseReader({
  board,
  en,
  endpoint,
  token,
  onAccessError,
}: Props) {
  const tr = (cn: string, us: string) => (en ? us : cn);
  const [out, set] = useState<Comparison>();
  const [problem, warn] = useState("");
  const [pending, busy] = useState(false);
  const [migrated, changeMode] = useState(!!board.local_runner_migrated);
  const controller = useRef<AbortController | null>(null);
  const p = board.proposal;
  const details = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    function cancel() {
      controller.current?.abort();
      controller.current = null;
    }
    function reset() {
      if (document.hidden) {
        cancel();
        set(undefined);
        busy(false);
        warn("");
      }
    }
    document.addEventListener("visibilitychange", reset);
    return () => {
      cancel();
      document.removeEventListener("visibilitychange", reset);
    };
  }, []);
  if (!p || board.state === "stale") return null;
  const fields: Record<string, [string, string, string]> = {
    payment: [
      tr("付款", "Payment"),
      p.payment,
      tr(
        "核对起算条件、日历天和发票要求。",
        "Compare the trigger, day count and invoice requirements.",
      ),
    ],
    acceptance: [
      tr("验收", "Acceptance"),
      p.acceptance,
      tr(
        "核对验收人、通过标准和复测凭据。",
        "Compare approver, criteria and retest evidence.",
      ),
    ],
    schedule: [
      tr("工期", "Schedule"),
      p.schedule,
      tr(
        "核对起止点和客户应先完成的事项。",
        "Compare start, end and customer prerequisites.",
      ),
    ],
    scope: [
      tr("范围", "Scope"),
      p.scope + " · " + p.exclusions,
      tr(
        "核对交付边界与另行采购项。",
        "Compare inclusions and separately purchased items.",
      ),
    ],
    liability: [
      tr("违约责任", "Liability"),
      p.clause,
      tr(
        "请法务核对触发条件与责任上限。",
        "Ask legal to check triggers and caps.",
      ),
    ],
    service: [
      tr("服务时限", "Service"),
      p.risk,
      tr(
        "核对风险说明及合同，区分响应、恢复和关闭。",
        "Compare risks and contract terms for response, recovery and closure.",
      ),
    ],
  };
  const reasons: Record<string, string> = {
    busy: tr("模型忙，请稍后重试。", "Model busy. Try again later."),
    disabled: tr("管理员尚未配置本地模型。", "No local model configured."),
    unavailable: tr("本地模型服务不可用。", "Local model unavailable."),
    timeout: tr("本地模型超时。", "Local model timed out."),
    invalid: tr(
      "模型结果未通过格式或原句编号校验。",
      "Invalid output or line references.",
    ),
    incomplete: tr("模型未完成输出。", "Incomplete model output."),
    budget: tr(
      "原文超过模型预算，已保留完整规则结果。",
      "Context budget exceeded. All rule results retained.",
    ),
    model_changed: tr(
      "模型身份与配置不符，请联系管理员。",
      "Model identity could not be verified. Contact an administrator.",
    ),
  };
  const stale = tr(
    "材料或权限已改变，请刷新页面后再核对。",
    "The source or permissions changed. Refresh and recheck.",
  );
  function stop() {
    controller.current?.abort();
    controller.current = null;
    busy(false);
    warn(tr("已停止等待，未改动承诺。", "Stopped waiting. No terms changed."));
  }
  async function run(mode: Comparison["mode"]) {
    if (controller.current || !p) return;
    const c = (controller.current = new AbortController());
    set(undefined);
    busy(true);
    warn("");
    try {
      const r = await commercialRequest<Comparison>(endpoint, token, {
        signal: c.signal,
        method: "POST",
        body: JSON.stringify({
          mode,
          expected_revision: board.revision,
          signal_revision: board.signal.revision_id,
        }),
      });
      if (c.signal.aborted) return;
      if (
        r.revision !== board.revision ||
        r.signal_revision !== board.signal.revision_id ||
        r.span_id !== p.span_id ||
        !r.review_required ||
        r.matches.some(
          (x) => !Object.hasOwn(fields, x.topic) || !p.quote.includes(x.text),
        )
      ) {
        warn(stale);
        return;
      }
      set(r);
    } catch (e) {
      if (c.signal.aborted) return;
      if (e instanceof CommercialApiError && [401, 403, 404].includes(e.status))
        onAccessError(e);
      else
        warn(
          e instanceof CommercialApiError && e.status === 409
            ? stale
            : tr("暂时无法核对，请重试。", "Unable to compare. Retry."),
        );
    } finally {
      if (!c.signal.aborted) {
        controller.current = null;
        busy(false);
      }
    }
  }
  return (
    <details className={styles.reader} ref={details}>
      <summary>
        {tr("逐句对照已提交的条款", "Compare the saved terms by sentence")}
      </summary>
      <p>
        {tr(
          "只查上方引文。命中表示可能相关，是否一致仍由会签人判断。",
          "Only the quotation above is checked. Reviewers must decide whether the terms agree.",
        )}
      </p>
      {board.local_check_enabled && (
        <small>
          {tr(
            "仅将已选引文交给服务端本机已配置的运行时（Ollama 或 llama.cpp）。所选引文中的敏感内容也会随文传入。",
            "Optional review sends selected text, including any sensitive content, to the configured local runtime (Ollama or llama.cpp) on the API host.",
          )}
        </small>
      )}
      {(board.local_check_enabled || board.local_runner_migrated) && (
        <LocalRunner
          key={[endpoint, board.revision, board.signal.revision_id, token].join(
            "/",
          )}
          token={token}
          en={en}
          revision={board.revision}
          signal={board.signal.revision_id}
          onMode={changeMode}
          path={endpoint.replace(/clause-check$/, "local-runner")}
          onAccessError={onAccessError}
        />
      )}
      <div className={styles.tools}>
        <button type="button" disabled={pending} onClick={() => run("rules")}>
          {tr("按规则对照", "Compare using rules")}
        </button>
        {board.local_check_enabled && !migrated && (
          <button type="button" disabled={pending} onClick={() => run("local")}>
            {tr("加用本地模型复核", "Include local model")}
          </button>
        )}
        {pending && (
          <button type="button" onClick={stop}>
            {tr("停止等待", "Stop waiting")}
          </button>
        )}
      </div>
      <div role="status">
        {pending
          ? tr("正在核对引文…", "Checking quotation…")
          : problem ||
            (out && (
              <>
                {out.mode === "local"
                  ? out.metrics.model +
                    " · " +
                    out.metrics.generation_ms +
                    " ms"
                  : tr("仅规则", "Rules only")}{" "}
                ·{" "}
                {tr(
                  `共 ${out.lines} 句，${out.matches.length} 处候选`,
                  `${out.lines} sentences, ${out.matches.length} possible matches`,
                )}
                {out.reason && (
                  <p>{reasons[out.reason] ?? reasons.unavailable}</p>
                )}
              </>
            ))}
      </div>
      {out && (
        <>
          <ol className={styles.matches}>
            {out.matches.map((m) => (
              <li key={m.line + m.topic}>
                <strong>
                  {tr(`第 ${m.line} 句`, `Sentence ${m.line}`)} ·{" "}
                  {fields[m.topic][0]}
                </strong>
                <small>
                  {m.rule && m.model
                    ? tr("规则与模型均命中", "Rule and model")
                    : m.rule
                      ? tr("规则命中", "Rule match")
                      : tr("模型补充，待核实", "Model suggestion, unverified")}
                </small>
                <p>{m.text}</p>
                <p>
                  <b>{tr("提交值", "Saved")}</b> · {fields[m.topic][1]}
                </p>
                <small>{fields[m.topic][2]}</small>
              </li>
            ))}
          </ol>
          {!!out.unmatched.length && (
            <p>
              {tr(
                "引文未命中，请回看完整原文",
                "No match in this excerpt. Check the full source",
              )}{" "}
              ·{" "}
              {out.unmatched.map((k) => fields[k]?.[0]).join(en ? ", " : "、")}
            </p>
          )}
          <button
            type="button"
            onClick={() => {
              set(undefined);
              if (details.current) {
                details.current.open = false;
                details.current.querySelector("summary")?.focus();
              }
            }}
          >
            {tr("收起并清除结果", "Clear and collapse")}
          </button>
        </>
      )}
    </details>
  );
}
