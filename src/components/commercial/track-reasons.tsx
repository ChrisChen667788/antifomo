"use client";
import { commercialRequest } from "@/lib/api/commercial";
import { EvidenceReader } from "./evidence-reader";
import { post } from "./r8-radar-ui";
import type { IntelligenceProps } from "./source-panels";
import { canReview, Notice, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

type SourceLine = { revision_id: string; span_id: string; quote: string };
export type ExplainedCandidate = {
  source_operator?: string;
  qualification?: SourceLine[];
  materials?: SourceLine[];
  signal_id?: string;
  revision_id?: string;
  scope_kind?: string;
  disposition: string;
  rules_revision?: number;
  as_of?: string;
  title: string;
  reason: string;
  reasons?: {
    term: string;
    term_group: string;
    polarity: string;
    field: string;
    offset: number;
    span_id: string;
    revision_id: string;
    quote: string;
  }[];
};
const names: Record<string, string> = {
  hardware: "设备采购",
  mixed: "软硬件混合",
  implementation: "数字化实施",
  software: "软件采购",
  unknown: "范围待核",
  buyer: "采购人",
  subject: "采购标的",
  implementationField: "实施要求",
  body: "正文",
};
export function TrackReasons({
  auth,
  item,
  openWork,
}: {
  auth: IntelligenceProps;
  item: ExplainedCandidate;
  openWork: (id: string) => void;
}) {
  const action = useCommercialAction(auth);
  const idem = useIdempotency();
  const { signal_id: signal, revision_id: revision } = item;
  if (!signal || !revision) return <p>缺少已授权原件，请先补证。</p>;
  async function track() {
    const path =
      "/api/commercial/spaces/" +
      encodeURIComponent(auth.space.space_id) +
      "/radar-operations/intent-links";
    const done = await action.perform(async () => {
      const data = await commercialRequest<{
        items: {
          intent: { revision_id: string };
          revision: number;
          tracked: boolean;
        }[];
      }>(path, auth.token);
      const row = data.items.find((r) => r.intent.revision_id === revision);
      if (!row) throw Error("stale");
      if (row.tracked) return;
      const payload = {
        intent_revision: revision,
        decision: "track",
        expected_revision: row.revision,
      };
      await post(path, auth.token, {
        ...payload,
        idempotency_key: idem(payload),
      });
    });
    if (done) action.setMessage("已加入意向跟踪，可在公告变更中核对后续标包。");
  }
  async function archive() {
    if (!signal || !revision) return;
    const done = await action.perform(() =>
      auth.api.feedback(auth.token, signal, {
        revision_id: revision,
        outcome: "research_only",
        reason: "按当前版归档，仅作研究参考。" + item.reason.slice(0, 120),
      }),
    );
    if (done) action.setMessage("已登记为仅供研究，保留本次命中记录。");
  }
  return (
    <>
      {item.qualification && (
        <dl className="af-monitor-facts">
          <dt>栏目核验人</dt>
          <dd>{item.source_operator || "待指定"}</dd>
          {(
            [
              ["资格原句", item.qualification],
              ["需备材料", item.materials ?? []],
            ] as const
          ).map(([label, rows]) => {
            const valid = rows.filter((s) => s.revision_id === revision);
            return (
              <div key={label} className="contents">
                <dt>{label}</dt>
                <dd>
                  {valid.length
                    ? valid.map((line) => (
                        <p key={line.span_id}>{line.quote}</p>
                      ))
                    : "原文未列明，请补查附件"}
                </dd>
              </div>
            );
          })}
          <dt>下一步</dt>
          <dd>
            {item.disposition === "policy_watch"
              ? "核对主体、适用条件和申报窗口，不计投标商机"
              : item.disposition === "priority_review"
                ? "由销售认领并请售前复核资格、截止和证明"
                : item.reason}
          </dd>
        </dl>
      )}
      <details className="my-2 rounded border p-2">
        <summary className="cursor-pointer">
          命中理由 · {names[item.scope_kind ?? "unknown"]} · 规则第{" "}
          {item.rules_revision} 版
        </summary>
        {item.as_of && (
          <p>
            判定时间{" "}
            {new Date(item.as_of).toLocaleString("zh-CN", {
              timeZone: "Asia/Shanghai",
            })}
            （北京时间）
          </p>
        )}
        {!item.reasons?.length && (
          <p>未定位到正文中的命中段落，请核对原件后再处理。</p>
        )}
        {item.reasons
          ?.filter((r) => r.revision_id === revision)
          .map((r, i) => (
            <section className="my-2" key={i}>
              <p>
                {r.field === "implementation"
                  ? names.implementationField
                  : names[r.field]}{" "}
                · {r.polarity === "exclude" ? "排除词" : "命中词"} {r.term}
                {r.term_group !== r.term && "（" + r.term_group + "）"}
              </p>
              <blockquote>{r.quote}</blockquote>
              <EvidenceReader
                token={auth.token}
                spaceId={auth.space.space_id}
                onForbidden={auth.onForbidden}
                onExpired={auth.onExpired}
                signalId={signal}
                revisionId={revision}
                spanId={r.span_id}
                context={item.title}
                label={"定位原件 · 第 " + (r.offset + 1) + " 字"}
              />
            </section>
          ))}
      </details>
      {canReview(auth.space.role) && (
        <div className="af-monitor-actions">
          {item.disposition === "track_intention" && (
            <button
              className={secondaryClass}
              type="button"
              disabled={action.busy}
              onClick={() => void track()}
            >
              跟踪意向
            </button>
          )}
          {![
            "archived",
            "track_intention",
            "market_intelligence",
            "policy_watch",
          ].includes(item.disposition) && (
            <button
              type="button"
              className={secondaryClass}
              onClick={() => openWork(signal)}
            >
              核实范围
            </button>
          )}
          <button
            type="button"
            className={secondaryClass}
            disabled={action.busy}
            onClick={() => void archive()}
          >
            归档为研究资料
          </button>
        </div>
      )}
      <Notice error={action.error} message={action.message} />
    </>
  );
}
