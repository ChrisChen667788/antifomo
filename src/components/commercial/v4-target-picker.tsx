import { useId, useState } from "react";
import type { Copy } from "./v3-volumes-data";
import viewer from "./v4-documents.module.css";
import styles from "./v3-volumes.module.css";

type Destination = {
  name: string;
  row: { ref: string; location: string; text: string };
};

// Keep the chosen value in the native select even when it is outside the
// current search page. Only explicit selection changes form data.
export function TargetPicker({
  destinations,
  t,
}: {
  destinations: Destination[];
  t: Copy;
}) {
  const [query, search] = useState("");
  const [page, move] = useState(0);
  const [target, select] = useState("");
  const status = useId();
  const term = query.trim().toLowerCase();
  const results = term
    ? destinations.filter(({ name, row }) =>
        [name, row.location, row.text].some((s) =>
          s.toLowerCase().includes(term),
        ),
      )
    : destinations;
  const size = 40;
  const start =
    Math.min(page, Math.max(0, Math.ceil(results.length / size) - 1)) * size;
  const items = results.slice(start, start + size);
  const chosen = target
    ? destinations.find((item) => item.row.ref === target)
    : undefined;
  if (chosen && !items.includes(chosen)) items.unshift(chosen);
  return (
    <div className={viewer.picker}>
      <label>
        {t("查找目标条文", "Find target line")}
        <input
          type="search"
          placeholder={t("文件名、位置或原文", "File, location or text")}
          value={query}
          aria-describedby={status}
          onChange={(event) => {
            event.stopPropagation();
            search(event.target.value);
            move(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.nativeEvent.isComposing)
              event.preventDefault();
          }}
        />
      </label>
      <div className={styles.toolbar}>
        <span id={status} role="status">
          {results.length
            ? start +
              1 +
              "–" +
              Math.min(start + size, results.length) +
              " / " +
              results.length
            : t("无匹配条文", "No matching targets")}
        </span>
        {results.length > size && (
          <>
            <button
              type="button"
              disabled={start === 0}
              onClick={() => move(start / size - 1)}
            >
              {t("上组目标", "Previous targets")}
            </button>
            <button
              type="button"
              disabled={start + size >= results.length}
              onClick={() => move(start / size + 1)}
            >
              {t("下组目标", "Next targets")}
            </button>
          </>
        )}
      </div>
      <label>
        {t("目标条文", "Target line")}
        <select
          name="target"
          required
          value={chosen?.row.ref ?? ""}
          onChange={(event) => select(event.target.value)}
        >
          <option value="">{t("请选择", "Choose")}</option>
          {items.map(({ name, row }) => (
            <option key={row.ref} value={row.ref}>
              {name} · {row.location} · {row.text.slice(0, 40)}
            </option>
          ))}
        </select>
      </label>
      {chosen && (
        <div>
          <strong>
            {t("已选目标", "Selected target")} · {chosen.name} ·{" "}
            {chosen.row.location}
          </strong>
          <blockquote className={styles.excerpt}>{chosen.row.text}</blockquote>
        </div>
      )}
    </div>
  );
}
