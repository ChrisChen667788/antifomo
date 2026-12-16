"use client";
import { useSelectorRequest } from "./use-selector-request";

import { useEffect, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import type { Delivery } from "./project-delivery-data";
import type { ProjectProps } from "./project-tools";
import { MetricPreview, metricPlanFields, withMetric } from "./delivery-metric";
import { ProjectForm } from "./project-form";
import { canReview, secondaryClass } from "./ui";
import { summaryQuery, summaryRequest } from "@/lib/api/commercial-project";
import { useCommercialAction } from "./use-commercial-action";

interface SignedCandidate {
  source: {
    bid_id: string;
    bid_revision: number;
    book_revision: number;
    receipt_id: string;
    section_id: string;
    criterion_id: string;
  };
  heading: string;
  criterion: string;
  package_key: string;
  sha256?: string;
  wording: string;
  requirement_quote: string;
  imported_item_id: string | null;
  was_excluded?: boolean;
}

type CandidateRow =
  | SignedCandidate
  | (Omit<SignedCandidate, "wording" | "requirement_quote"> & {
      detail_key: string;
      sha256: string;
      signed_at: string;
    });

interface Choices {
  delivery_owner_id?: string | null;
  items: CandidateRow[];
  next_cursor?: string | null;
  affected: { item_id: string; reason: string }[];
  dispositions?: { item_id: string; reason: string; at: string }[];
}

type HandoffProps = ProjectProps & {
  base: string;
  delivery: Delivery;
  busy: boolean;
  lead: boolean;
  write: (suffix: string, data: Record<string, unknown>) => Promise<boolean>;
};

function sourceKey(row: CandidateRow) {
  const s = row.source;
  return JSON.stringify([
    s.bid_id,
    s.bid_revision,
    s.book_revision,
    s.receipt_id,
    s.section_id,
    s.criterion_id,
  ]);
}

export function SignedHandoff(props: HandoffProps) {
  const { base, token, userId, space, delivery, lead } = props;
  return (
    <ScopedHandoff
      key={JSON.stringify([
        base,
        token,
        userId,
        space.space_id,
        space.role,
        delivery.id,
        delivery.revision,
        lead,
      ])}
      {...props}
    />
  );
}

function ScopedHandoff(props: HandoffProps) {
  const { base, token, write, delivery, lead, assignees, space } = props;
  const url = base + "/signed-commitments";
  const [choices, setChoices] = useState<Choices | null>(null);
  const [trail, setTrail] = useState<string[]>([]);
  const [selected, setSelected] = useState<SignedCandidate | null>(null);
  const {
    perform,
    busy: reading,
    error,
    setError,
  } = useCommercialAction(props);
  const { request } = useSelectorRequest(perform);
  const busy = props.busy || reading;
  useEffect(() => {
    let current = true;
    void request((signal) =>
      summaryRequest<Choices>(url, token, summaryQuery(trail.at(-1)), signal),
    ).then((result) => {
      if (current) setChoices(result?.value ?? null);
    });
    return () => {
      current = false;
    };
  }, [url, token, request, trail]);

  function page(next: string[]) {
    setSelected(null);
    setChoices(null);
    setTrail(next);
  }
  async function open(row: CandidateRow) {
    setSelected(null);
    if (selected && sourceKey(selected) === sourceKey(row)) return;
    if (!("detail_key" in row)) {
      // Some deployments still return the original, authorized full list.
      if ("wording" in row && "requirement_quote" in row) setSelected(row);
      else setError("签发摘要不完整，请重新核对。");
      return;
    }
    const params = new URLSearchParams({ detail_key: row.detail_key });
    const res = await request((signal) =>
      commercialRequest<SignedCandidate>(url + "?" + params, token, { signal }),
    );
    if (res === null) return;
    if (!res) {
      setChoices(null);
      return;
    }
    const fresh = res.value;
    if (
      !fresh.source ||
      sourceKey(fresh) !== sourceKey(row) ||
      !row.sha256 ||
      fresh.sha256 !== row.sha256 ||
      fresh.package_key !== row.package_key ||
      fresh.imported_item_id !== row.imported_item_id ||
      Boolean(fresh.was_excluded) !== Boolean(row.was_excluded)
    ) {
      setChoices(null);
      setError("签发依据或接收状态已变化，请重新核对。");
      return;
    }
    setSelected(fresh);
  }

  return (
    <section aria-label="从签发稿移交" className="space-y-2 border-t pt-3">
      <div className="flex flex-wrap items-center gap-3">
        <h4 className="font-semibold">从签发稿移交</h4>
        <button
          type="button"
          className="text-sm underline"
          disabled={busy}
          onClick={() => page([])}
        >
          重新核对签发依据
        </button>
      </div>
      {reading && <p role="status">正在核对签发依据…</p>}
      {error && <p role="alert">{error}</p>}
      {error && trail.length > 0 && (
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => page([...trail])}
        >
          重新核对第 {trail.length + 1} 页
        </button>
      )}
      {choices?.delivery_owner_id && (
        <p className="text-sm">
          交付负责人 ·{" "}
          {assignees.find(
            (person) => person.user_id === choices.delivery_owner_id,
          )?.name ?? "已分派成员"}
        </p>
      )}
      {choices?.affected.map((item) => (
        <div key={item.item_id} className="border-l-2 border-amber-500 pl-3">
          <p>{item.reason}</p>
          {lead && (
            <ProjectForm
              fields={[
                {
                  key: "reason",
                  label: "此次移出交付范围的理由",
                  required: true,
                },
              ]}
              busy={busy}
              submit="记录处置并移出当前范围"
              send={(fields) =>
                write(
                  "/signed-commitments/" + item.item_id + "/exclude",
                  fields,
                )
              }
            />
          )}
        </div>
      ))}
      {!!choices?.dispositions?.length && (
        <details>
          <summary>我已处置的失效项</summary>
          {choices.dispositions.map((item) => (
            <p key={item.item_id}>
              {new Date(item.at).toLocaleDateString("zh-CN")} · {item.reason}
            </p>
          ))}
        </details>
      )}
      {choices && !choices.items.length && <p>当前没有可带入的签发承诺。</p>}
      {choices?.items.map((row) => {
        const item =
          selected && sourceKey(selected) === sourceKey(row) ? selected : null;
        const existing = item?.imported_item_id
          ? delivery.data.items?.find((v) => v.id === item.imported_item_id)
          : null;
        return (
          <div key={sourceKey(row)}>
            <button
              type="button"
              aria-expanded={Boolean(item)}
              className="text-left font-medium underline underline-offset-4"
              disabled={busy}
              onClick={() => void open(row)}
            >
              标包 {row.package_key} · {row.criterion || row.heading} ·{" "}
              {row.imported_item_id
                ? "已在清单"
                : row.was_excluded
                  ? "可重新核对"
                  : "待选择"}
            </button>
            {"detail_key" in row && (
              <small className="block">
                {row.heading} · 响应簿第 {row.source.book_revision} 版
              </small>
            )}
            {item && (
              <>
                <p>
                  签发章节 · {item.heading} · 响应簿第{" "}
                  {item.source.book_revision} 版
                </p>
                <p>采购原句 · {item.requirement_quote}</p>
                <blockquote>对客承诺 · {item.wording}</blockquote>
                {existing && <MetricPreview item={existing} />}
                {!item.imported_item_id &&
                  (!item.was_excluded || lead) &&
                  canReview(space.role) && (
                    <ProjectForm
                      beforeFields={<p>仅带入签发原句。量化验收请补齐以下指标和基线，定性验收可全部留空。演示增项请单独提变更。</p>}
                      fields={[
                        {
                          key: "owner_id",
                          label: "交接给",
                          required: true,
                          initial: delivery.data.delivery_owner_id,
                          options: assignees.map((person) => [
                            person.user_id,
                            person.name,
                          ]),
                        },
                        {
                          key: "acceptance_criteria",
                          label: "怎样验收这项承诺",
                          kind: "textarea",
                          required: true,
                        },
                        ...metricPlanFields(),
                      ]}
                      busy={busy}
                      submit={
                        item.was_excluded ? "重新提交原交接项" : "带入交付清单"
                      }
                      send={(fields) =>
                        write("/signed-commitments", {
                          ...withMetric(fields),
                          ...(item.sha256 ? { expected_sha256: item.sha256 } : {}),
                          source: item.source,
                        })
                      }
                    />
                  )}
              </>
            )}
          </div>
        );
      })}
      {trail.length > 0 && choices && (
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => page(trail.slice(0, -1))}
        >
          上一页签发承诺
        </button>
      )}
      {choices?.next_cursor && (
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => page([...trail, choices.next_cursor!])}
        >
          下一页签发承诺
        </button>
      )}
    </section>
  );
}
