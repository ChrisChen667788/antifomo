"use client";
import { useSelectorRequest } from "./use-selector-request";
import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { summaryQuery, summaryRequest } from "@/lib/api/commercial-project";
import { ProjectForm } from "./project-form";
import { fieldClass, secondaryClass } from "./ui";
import {
  useCommercialAction,
  type AuthBoundary,
} from "./use-commercial-action";
import type { Send } from "./r12-bid-editor";

interface Summary {
  id: string;
  title: string;
  source: string;
  signal_id: string;
  revision_id: string;
  version: number;
  identity: {
    buyer?: string;
    project_number?: string;
    package_number?: string;
  };
  status: "matched" | "manual_review" | "historical";
}
interface Page {
  items: Summary[];
  next_cursor: string | null;
  identity_incomplete: boolean;
}
interface Preview extends Summary {
  spans: { id: string; text: string }[];
}

interface PickerProps {
  url: string;
  token: string;
  boundary: AuthBoundary;
  target: string;
  send: Send;
  saving: boolean;
}

export function BidClarificationPicker(props: PickerProps) {
  const { url, target, token } = props;
  return <ScopedPicker key={JSON.stringify([url, target, token])} {...props} />;
}

function ScopedPicker({
  url,
  token,
  boundary,
  target,
  send,
  saving,
}: PickerProps) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [query, setQuery] = useState("");
  const [trail, setTrail] = useState<string[]>([]);
  const [page, setPage] = useState<Page | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const { perform, busy, error, setError } = useCommercialAction(boundary);

  const { request, cancel } = useSelectorRequest(perform);

  function reset() {
    setPreview(null);
    setDraft({});
    setPage(null);
    setTrail([]);
  }

  async function search(next: string[] = []) {
    const params = summaryQuery(next.at(-1));
    params.set("query", query.trim());
    reset();
    const r = await request((signal) =>
      summaryRequest<Page>(url, token, params, signal),
    );
    if (r) {
      setTrail(next);
      setPage(r.value);
    }
  }

  async function open(row: Summary) {
    setPreview(null);
    setDraft({});
    const r = await request((signal) =>
      commercialRequest<Preview>(
        url + "/" + encodeURIComponent(row.id),
        token,
        { signal },
      ),
    );
    if (r === null) return;
    if (!r) {
      setPage(null);
      return;
    }
    const detail = r.value;
    if (
      detail.revision_id !== row.revision_id ||
      detail.signal_id !== row.signal_id ||
      detail.version !== row.version ||
      (detail.status === "matched" && detail.id !== row.id)
    ) {
      reset();
      setError("答疑修订已变化，请重新查找。");
      return;
    }
    setPreview(detail);
  }
  return (
    <section className="space-y-2" aria-label="查找本标包答疑">
      <label className="block">
        答疑标题或正文
        <input
          className={fieldClass}
          value={query}
          maxLength={120}
          disabled={saving}
          onChange={(e) => {
            cancel();
            reset();
            setError("");
            setQuery(e.target.value);
          }}
        />
      </label>
      <button
        type="button"
        className={secondaryClass}
        disabled={busy || saving}
        onClick={() => void search()}
      >
        查找已入库的独立答疑公告
      </button>
      {busy && <p role="status">正在核验本标包的答疑依据…</p>}
      {error && <p role="alert">{error}</p>}
      {!page && error && trail.length > 0 && (
        <button
          type="button"
          className={secondaryClass}
          disabled={busy || saving}
          onClick={() => void search(trail)}
        >
          重新核对第 {trail.length + 1} 页
        </button>
      )}
      {page && (
        <div>
          {page.identity_incomplete && (
            <p>本项目采购人或项目编号待核。请先回原公告确认身份。</p>
          )}
          {!page.identity_incomplete && !page.items.length && (
            <p role="status">这次查询没有找到当前可读的答疑。</p>
          )}
          <ul>
            {page.items.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  disabled={busy || saving}
                  className={secondaryClass}
                  onClick={() => void open(item)}
                  aria-pressed={preview?.id === item.id}
                >
                  {item.title} · 第 {item.version} 版
                </button>
                <small>
                  {" "}
                  {item.source} · {item.identity.buyer || "采购人待核"} ·{" "}
                  {item.identity.project_number || "项目编号待核"} ·
                  {item.identity.package_number || "包号待核"} ·{" "}
                  {item.status === "matched"
                    ? "本标包"
                    : item.status === "historical"
                      ? "历史修订"
                      : "身份待核"}
                </small>
              </li>
            ))}
          </ul>
          {trail.length > 0 && (
            <button
              type="button"
              className={secondaryClass}
              disabled={busy || saving}
              onClick={() => void search(trail.slice(0, -1))}
            >
              上一页答疑
            </button>
          )}
          {page.next_cursor && (
            <button
              type="button"
              className={secondaryClass}
              disabled={busy || saving}
              onClick={() => void search([...trail, page.next_cursor!])}
            >
              下一页答疑
            </button>
          )}
        </div>
      )}
      {preview && (
        <div key={preview.id}>
          <p>
            {preview.title} · 第 {preview.version} 版
          </p>
          {preview.spans.map((s, i) => (
            <blockquote key={i}>{s.text}</blockquote>
          ))}
          {!preview.spans.length && (
            <p>此修订没有识别到可引用的正式答复段落。</p>
          )}
          {preview.status === "historical" && (
            <p>历史修订供核查，请选择当前有效修订登记答复。</p>
          )}
          {preview.status === "manual_review" && (
            <p>身份缺项。请核对采购人、项目编号、包号，再登记已补全的公告。</p>
          )}
          {preview.status === "matched" && preview.spans.length > 0 && (
            <ProjectForm
              busy={busy || saving}
              draft={{ values: draft, change: setDraft }}
              submit="登记答疑公告原句"
              fields={[
                {
                  key: "pick",
                  label: "采购答疑公告与段落",
                  recovery: {
                    label: "重新查找可用修订",
                    run: () => void search(),
                  },
                  required: true,
                  options: preview.spans.map((s, i) => [String(i), s.text]),
                },
                { key: "quote", label: "核对后的答复原句", required: true },
              ]}
              send={(f) => {
                const span = preview.spans[Number(f.pick)];
                if (!span) return Promise.resolve(false);
                return send({
                  action: "reply",
                  target,
                  quote: f.quote,
                  evidence: {
                    signal_id: preview.signal_id,
                    revision_id: preview.revision_id,
                    span_id: span.id,
                    quote: f.quote,
                  },
                });
              }}
            />
          )}
        </div>
      )}
    </section>
  );
}
