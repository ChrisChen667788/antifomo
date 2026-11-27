"use client";

import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { IntelligenceSignal } from "@/lib/api/intelligence";
import type { ProjectProps } from "./project-tools";
import { Notice, fieldClass, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

type Link = {
  revision: number;
  current_id: string;
  current_revision_id: string;
  current_title: string;
  chain: {
    signal_id: string;
    title: string;
    withdrawn: boolean;
    quote: string;
    reason: string;
  }[];
};

export function PolicySourceChange(
  props: ProjectProps & {
    recordId: string;
    signals: IntelligenceSignal[];
    changed: () => void;
  },
) {
  const addr =
    projectPath(props.opportunity.id) +
    "/field-checks/policy-source/" +
    props.recordId;
  const { perform, busy, error } = useCommercialAction(props);
  const idem = useIdempotency();
  const [link, setLink] = useState<Link | null>(null),
    [choice, setChoice] = useState("");
  const [spanId, setSpan] = useState(""),
    [reason, setReason] = useState(""),
    [withdrawn, setWithdrawn] = useState(false);
  const signal = props.signals.find((s) => s.id === choice),
    span = signal?.spans.find((x) => x.id === spanId);
  async function load() {
    if (link) {
      setLink(null);
      return;
    }
    const result = await perform(() =>
      commercialRequest<Link>(addr, props.token),
    );
    setLink(result?.value ?? null);
  }
  async function apply() {
    if (!span || !signal || !link || !reason.trim()) return;
    const data = {
      expected_revision: link.revision,
      prior_revision_id: link.current_revision_id,
      reason,
      withdrawn,
      evidence: {
        signal_id: signal.id,
        revision_id: signal.revision_id,
        quote: span.text.slice(0, 2000),
        span_id: span.id,
      },
    };
    const result = await perform(() =>
      commercialRequest<Link>(
        addr,
        props.token,
        sendJSON({ ...data, idempotency_key: idem(data) }),
      ),
    );
    if (result) {
      setChoice("");
      setSpan("");
      setReason("");
      setWithdrawn(false);
      props.changed();
    }
    setLink(result?.value ?? null);
  }
  return (
    <div className="my-2">
      <button
        type="button"
        className={secondaryClass}
        aria-expanded={!!link}
        disabled={busy}
        onClick={() => void load()}
      >
        政策更正记录
      </button>
      <Notice error={error} />
      {link && (
        <div className="space-y-2">
          <p>当前依据 · {link.current_title}</p>
          {link.chain.map((c) => (
            <details key={c.signal_id}>
              <summary>
                {c.withdrawn ? "废止" : "更正"} · {c.title}
              </summary>
              <blockquote>{c.quote}</blockquote>
              <p>{c.reason}</p>
            </details>
          ))}
          {["owner", "editor"].includes(props.space.role) && (
            <>
              <label>
                关联更正公告
                <select
                  className={fieldClass}
                  value={choice}
                  onChange={(e) => {
                    setChoice(e.target.value);
                    setSpan("");
                  }}
                >
                  <option value="">选择同一发布来源的政策</option>
                  {props.signals
                    .filter(
                      (s) =>
                        s.id !== link.current_id &&
                        s.source_id ===
                          props.signals.find((i) => i.id === link.current_id)
                            ?.source_id,
                    )
                    .map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.title}
                      </option>
                    ))}
                </select>
              </label>
              {signal && (
                <>
                  <label>
                    指明旧文及更正行为的原文
                    <select
                      className={fieldClass}
                      value={spanId}
                      onChange={(e) => setSpan(e.target.value)}
                    >
                      <option value="">选择段落</option>
                      {signal.spans.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.text.slice(0, 120)}
                        </option>
                      ))}
                    </select>
                  </label>
                  {span && <blockquote>{span.text.slice(0, 2000)}</blockquote>}
                  <label>
                    处理意见
                    <input
                      className={fieldClass}
                      maxLength={500}
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                    />
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={withdrawn}
                      onChange={(e) => setWithdrawn(e.target.checked)}
                    />{" "}
                    旧政策已废止
                  </label>
                  <button
                    type="button"
                    disabled={busy || !span || !reason.trim()}
                    className={secondaryClass}
                    onClick={() => void apply()}
                  >
                    登记并重新核查字段
                  </button>
                </>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
