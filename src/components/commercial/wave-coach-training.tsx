import { useState } from "react";
import { secondaryClass } from "./ui";
import type { Panel } from "./wave-coach";
import styles from "./wave-lab.module.css";

export type Step = {
  stage: number;
  role: string;
  question: string;
  choices: Record<string, string>;
  hints: string[];
  previous_handoff?: string;
  complete?: boolean;
  handoff?: string[];
  retry?: boolean;
  review?: string;
};
const titles: Record<string, string> = {
  S1: "Budget ownership",
  S2: "Policy eligibility",
  S3: "Duplicate opportunity",
  S4: "Decision chain",
  P1: "Technical exceptions",
  P2: "Lot amendments",
  P3: "Partner authorization",
  P4: "Competitive objections",
  D1: "Transfer signed commitments",
  D2: "Recheck samples",
  D3: "Assess changes",
  D4: "Rollback plan",
  C1: "Maintenance window",
  C2: "Service clock",
  C3: "Renewal risks",
  C4: "Escalation",
};
const questions = [
  [
    "Sales",
    "The business team is enthusiastic. How can I find out who owns and approves the budget?",
    "Check the project stage, funding owner and procurement date.",
    "Do not quote from an intention or an old notice.",
    "First visit record",
  ],
  [
    "Sales",
    "Another team might be pursuing the same deal. What should we compare?",
    "Check the buyer name, reference, lot and current owner.",
    "Never merge distinct lots or entities on name alone.",
    "Ownership proposal",
  ],
  [
    "Presales",
    "A technical requirement has incomplete evidence. Where should the gap be recorded?",
    "",
    "Do not claim full compliance with incomplete evidence.",
    "List of response gaps",
  ],
  [
    "Presales",
    "What should I check before accepting a supplier authorization?",
    "",
    "Do not promise supply with expired or mismatched authorization.",
    "Qualification checklist",
  ],
  [
    "Delivery",
    "What should I read before taking over to check the agreed scope?",
    "",
    "Escalate requirements beyond the signed scope.",
    "Handoff checklist",
  ],
  [
    "Service",
    "The customer is inactive and has open tickets. How should I flag this before renewal?",
    "",
    "Internal intent is not a signed renewal.",
    "Renewal handoff",
  ],
];

export function Training({ first, run, busy, en }: Panel & { first: Step }) {
  const [step, setStep] = useState(first);
  const [answers, setAnswers] = useState<string[]>([]);
  async function answer(id: string) {
    const selection = [...answers, id];
    const next = await run<Step>({ action: "train", answers: selection });
    if (next) {
      setStep(next);
      if (!next.retry) setAnswers(selection);
    }
  }
  const copy = questions[step.stage - 1];
  return (
    <div className={styles.stack}>
      <div className={styles.line}>
        <h3>
          {en ? "Guided practice" : "引导练习"} · {answers.length} / 6
        </h3>
        <button
          type="button"
          className={secondaryClass}
          disabled={busy || (!answers.length && !step.retry)}
          onClick={() => {
            setAnswers([]);
            setStep(first);
          }}
        >
          {en ? "Start over" : "重新练习"}
        </button>
      </div>
      <progress
        style={{ width: "100%" }}
        aria-label={en ? "Steps completed" : "已完成步骤"}
        value={answers.length}
        max={6}
      />
      {step.complete ? (
        <div className={styles.card} role="status">
          <b>{en ? "Complete · handoffs" : "练习完成 · 交接产出"}</b>
          {step.handoff?.map((item, i) => (
            <p key={i}>
              {i + 1}. {en ? questions[i][4] : item}
            </p>
          ))}
        </div>
      ) : (
        <>
          {step.previous_handoff && (
            <p className={styles.muted}>
              {en ? "Previous handoff" : "上一步产出"} ·{" "}
              {en ? questions[step.stage - 2][4] : step.previous_handoff}
            </p>
          )}
          <div role="status" className={styles.card}>
            <b>
              {en ? copy[0] : step.role} · {en ? copy[1] : step.question}
            </b>
            {step.hints.map((text, i) => (
              <p key={i}>{en ? copy[4 - step.hints.length + i] : text}</p>
            ))}
            {step.retry && (
              <p className={styles.warn}>
                {en ? "Try again" : "请再试一次"} · {en ? copy[3] : step.review}
              </p>
            )}
          </div>
          <div className={styles.fields}>
            {Object.entries(step.choices).map(([key, title]) => (
              <button
                type="button"
                className={secondaryClass}
                key={key}
                disabled={busy}
                onClick={() => void answer(key)}
              >
                {en ? titles[key] : title}
              </button>
            ))}
          </div>
        </>
      )}
      <p className={styles.muted}>
        {en
          ? "Public practice set. Hints fade every two steps. These results do not measure independent work."
          : "公开合成题，每两步撤掉一条提示。练习不计入独立完成率。"}
      </p>
    </div>
  );
}
