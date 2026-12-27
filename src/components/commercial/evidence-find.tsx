"use client";

import { useId, useState } from "react";
import { CommercialIcon } from "./icons";
import { fieldClass, secondaryClass } from "./ui";
import styles from "./evidence-reader.module.css";

// Search is intentionally scoped to this rendering of the authorised revision.
// Do not persist the query, duplicate excerpts, or change what gets printed.
export function EvidenceFind({
  parts,
  reference,
}: {
  parts: { id: string; text: string; page?: number | null }[];
  reference?: string;
}) {
  const prefix = useId();
  const [term, setTerm] = useState("");
  const [position, setPosition] = useState(0);
  const [visited, setVisited] = useState(false);
  const normalized = term.trim().normalize("NFKC").toLocaleLowerCase();
  const matches = normalized
    ? parts.filter((part) =>
        part.text.normalize("NFKC").toLocaleLowerCase().includes(normalized),
      )
    : [];
  const match = matches[position];
  const navigate = (step: number) => {
    if (!matches.length) return;
    const next = (position + step + matches.length) % matches.length;
    setPosition(next);
    setVisited(true);
    document
      .getElementById(prefix + matches[next].id)
      ?.scrollIntoView?.({ block: "center" });
  };
  return (
    <>
      <div className={styles.find}>
        <div>
          <CommercialIcon name="search" size={16} />
          <input
            type="search"
            className={fieldClass}
            aria-label="查找本版原文"
            placeholder="查找本版原文"
            value={term}
            onChange={(event) => {
              setTerm(event.target.value);
              setPosition(0);
              setVisited(false);
            }}
            onKeyDown={(event) => {
              if (event.nativeEvent.isComposing) return;
              if (event.key === "Enter") {
                event.preventDefault();
                navigate(event.shiftKey ? -1 : visited ? 1 : 0);
              }
              if (event.key === "Escape" && term) {
                event.preventDefault();
                setTerm("");
                setPosition(0);
              }
            }}
          />
        </div>
        {normalized && (
          <span role="status">
            {match
              ? position + 1 + " / " + matches.length + " 段"
              : "无匹配段落"}
          </span>
        )}
        {match && (
          <div className={styles.actions}>
            <button
              type="button"
              className={secondaryClass}
              aria-label="上一匹配段"
              onClick={() => navigate(-1)}
            >
              <CommercialIcon
                name="arrow"
                size={16}
                style={{ transform: "rotate(-90deg)" }}
              />
            </button>
            <button
              type="button"
              className={secondaryClass}
              aria-label="定位匹配段"
              onClick={() => navigate(0)}
            >
              定位
            </button>
            <button
              type="button"
              className={secondaryClass}
              aria-label="下一匹配段"
              onClick={() => navigate(1)}
            >
              <CommercialIcon
                name="arrow"
                size={16}
                style={{ transform: "rotate(90deg)" }}
              />
            </button>
          </div>
        )}
        {!normalized && reference && (
          <button
            type="button"
            className={secondaryClass}
            onClick={() =>
              document
                .getElementById(prefix + reference)
                ?.scrollIntoView?.({ block: "center" })
            }
          >
            定位引用
          </button>
        )}
      </div>
      {parts.map((part, index) => (
        <div
          key={part.id}
          id={prefix + part.id}
          data-match={part === match}
          className={styles.text + " my-4"}
        >
          <small>
            {part.page
              ? "第 " + part.page + " 页"
              : "第 " + (index + 1) + " 段"}
            {part.id === reference ? " · 引用位置" : ""}
          </small>
          <p className="whitespace-pre-wrap break-words">{part.text}</p>
        </div>
      ))}
    </>
  );
}
