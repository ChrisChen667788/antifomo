"use client";

import { proseLanguage } from "./r39-content";

import { useMemo, useRef, useState } from "react";
import { searchTerms } from "./bid-review-evidence";
import { CommercialIcon } from "./icons";
import styles from "./r35-passage.module.css";

type Span = { start: number; end: number };

// Use the review parser, but never mark IDs, file filters, or page numbers as
// text matches. Offsets in normalized text cannot be used on the legal source.
export function passageHits(text: string, query: string) {
  const terms = new Set(
    searchTerms(query).flatMap((t) =>
      t.key === "text" && t.value ? [t.value] : [],
    ),
  );
  if (!terms.size) return [];
  const offsets: Span[] = [];
  const pieces: string[] = [];
  const clusters =
    typeof Intl.Segmenter === "function"
      ? new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(text)
      : Array.from(text);
  let cursor = 0;
  for (const item of clusters) {
    const segment = typeof item === "string" ? item : item.segment;
    const value = segment.normalize("NFKC").toLowerCase();
    const range = { start: cursor, end: cursor + segment.length };
    pieces.push(value);
    for (let i = 0; i < value.length; i++) offsets.push(range);
    cursor = range.end;
  }
  const normalized = pieces.join("");
  const found: Span[] = [];
  for (const term of terms) {
    for (
      let pos = normalized.indexOf(term);
      pos >= 0;
      pos = normalized.indexOf(term, pos + term.length)
    ) {
      found.push({
        start: offsets[pos].start,
        end: offsets[pos + term.length - 1].end,
      });
    }
  }
  const result: Span[] = [];
  for (const hit of found.sort((a, b) => a.start - b.start)) {
    const last = result[result.length - 1];
    if (last && last.end > hit.start) last.end = Math.max(last.end, hit.end);
    else result.push(hit);
  }
  return result;
}

export function SourcePassage({
  text,
  query,
  en,
  className,
}: {
  text: string;
  query: string;
  en: boolean;
  className: string;
}) {
  const hits = useMemo(() => passageHits(text, query), [text, query]);
  const [active, move] = useState(0);
  const block = useRef<HTMLQuoteElement>(null);
  const current = active % (hits.length || 1);
  function step(delta: number) {
    const next = (current + delta + hits.length) % hits.length;
    move(next);
    block.current?.querySelectorAll("mark")[next]?.scrollIntoView?.({
      block: "nearest",
      inline: "nearest",
    });
  }
  return (
    <>
      {hits.length > 0 && (
        <div className={styles.controls} data-passage-hits={hits.length}>
          <span role="status" aria-atomic="true">
            {en ? "In this clause" : "本条原文"} · {current + 1} / {hits.length}
          </span>
          {hits.length > 1 && (
            <div>
              <button
                type="button"
                onClick={() => step(-1)}
                aria-label={en ? "Previous match in clause" : "原文上一处"}
              >
                <CommercialIcon
                  name="arrow"
                  size={15}
                  style={{ transform: "rotate(-90deg)" }}
                />
              </button>
              <button
                type="button"
                onClick={() => step(1)}
                aria-label={en ? "Next match in clause" : "原文下一处"}
              >
                <CommercialIcon
                  name="arrow"
                  size={15}
                  style={{ transform: "rotate(90deg)" }}
                />
              </button>
            </div>
          )}
        </div>
      )}
      <blockquote
        lang={proseLanguage(text)}
        dir="auto"
        className={className + " " + styles.text}
        ref={block}
      >
        {hits.flatMap(({ start, end }, index) => [
          text.slice(hits[index - 1]?.end ?? 0, start),
          <mark key={start} data-current={current === index}>
            {text.slice(start, end)}
          </mark>,
        ])}
        {text.slice(hits[hits.length - 1]?.end ?? 0)}
      </blockquote>
    </>
  );
}
