"use client";

import { useState } from "react";
import { secondaryClass } from "./ui";

export type ReviewLocation = { page: number | null; start: number; end: number };
export type CitationReviewHint = {
  reason: string;
  locations: ReviewLocation[];
};

export function QualityCitationReview({
  hint,
  references = [],
  open,
}: {
  hint?: CitationReviewHint;
  references?: ReviewLocation[];
  open: (row: ReviewLocation) => Promise<string | null>;
}) {
  const [excerpt, setExcerpt] = useState<{ title: string; text: string } | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [loading, setLoading] = useState(false);
  async function compare(row: ReviewLocation, title: string) {
    setLoading(true);
    setUnavailable(false);
    setExcerpt(null);
    try {
      const text = await open(row);
      if (text) setExcerpt({ title, text });
      else setUnavailable(true);
    } finally {
      setLoading(false);
    }
  }
  if (!references.length && !hint?.locations.length) return null;
  return (
    <aside className="my-2 rounded border p-2" aria-label="引用待复核">
      <strong>引用待复核</strong>
      <p>以上为候选引文，请核对原文。</p>
      <div className="flex flex-wrap gap-2">
        {references.map((row) => {
          const title = `原文位置 ${row.start}–${row.end}${row.page === null ? "" : " · 第 " + row.page + " 页"}`;
          return (
            <button
              type="button" className={secondaryClass} disabled={loading}
              key={row.start + "-" + row.end} onClick={() => void compare(row, title)}
            >
              查看{title}
            </button>
          );
        })}
      </div>
      {hint && (
        <>
          <p>多处条款都含相近用词。请对照适用对象和办理方式，再采用这段答复。</p>
          <div className="flex flex-wrap gap-2">
            {hint.locations.map((row) => (
              <button
                type="button" className={secondaryClass} disabled={loading}
                key={row.start} onClick={() => void compare(row, `第 ${row.page} 页附近的原文`)}
              >
                查看第 {row.page} 页前后文
              </button>
            ))}
          </div>
        </>
      )}
      {unavailable && <p role="status">暂时无法读取该修订的原文。</p>}
      {excerpt && (
        <blockquote className="my-2 whitespace-pre-wrap">
          <b>{excerpt.title}</b>
          <p>{excerpt.text}</p>
        </blockquote>
      )}
    </aside>
  );
}
