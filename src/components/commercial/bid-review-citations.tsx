import { useRef, useState } from "react";
import { type Book, type Entry, localTime, proofName } from "./r22-bids-data";
import {
  locator,
  type EvidenceGroup,
  type EvidenceIndex,
} from "./bid-review-evidence";
import css from "./bid-review-tools.module.css";

function Related({
  group,
  entry,
  en,
  visit,
}: {
  group: EvidenceGroup;
  entry: Entry;
  en: boolean;
  visit: (r: Entry) => void;
}) {
  const t = (cn: string, eng: string) => (en ? eng : cn);
  const [position, pick] = useState(0);
  const current = group.uses.find((u) => u.row === entry);
  if (!current) return null;
  const others = group.uses.filter((u) => u !== current);
  const selected = others[position];
  const flags = [
    group.differingDates && t("有效期不同", "Expiry differs"),
    group.differingQuotes && t("引文不同", "Quote differs"),
    group.differingVariance && t("偏差申报不同", "Variance differs"),
  ].filter(Boolean);
  return (
    <div className={css.related}>
      <strong>
        {current.label} · {group.uses.length} {t("条引用", "items")}
      </strong>
      {flags.length > 0 && (
        <small>
          {t("同一主编号", "Same main reference")} · {flags.join(" · ")}
        </small>
      )}
      {others.length > 1 && (
        <select
          value={position}
          aria-label={t("对照编号 ", "Compare reference ") + current.label}
          onChange={(event) => pick(Number(event.target.value))}
        >
          {others.map(({ row }, i) => (
            <option value={i} key={row.line}>
              #{row.line} · {row.location ?? row.page + "." + row.number}
            </option>
          ))}
        </select>
      )}
      <div className={css.pair}>
        {[current, selected].map(({ row, label, primary, materials }) => (
          <div key={row.line}>
            <strong>
              #{row.line} · {label}
            </strong>
            <small>{row.location ?? row.page + "." + row.number}</small>
            <div>
              {[
                ...(primary ? [t("响应编号", "Response reference")] : []),
                ...materials.map((k) => proofName(k, en)),
              ].join(" · ")}
            </div>
            {primary && row.response && (
              <>
                <small>
                  {localTime(row.response.valid_to, en)} ·{" "}
                  {row.response.variance
                    ? t("有偏差", "Variance")
                    : t("未报偏差", "No variance declared")}
                </small>
                <div>{row.response.quote}</div>
              </>
            )}
          </div>
        ))}
      </div>
      <button type="button" onClick={() => visit(selected.row)}>
        {t("核对关联项", "Inspect related item")} #{selected.row.line}
      </button>
    </div>
  );
}

function Locator({ value, en }: { value: string; en: boolean }) {
  const t = (cn: string, eng: string) => (en ? eng : cn);
  const [status, notice] = useState<"busy" | "copied" | "denied">();
  const field = useRef<HTMLTextAreaElement>(null);
  async function copy() {
    if (document.hidden || !field.current?.isConnected) return;
    notice("busy");
    try {
      await navigator.clipboard.writeText(value);
      notice("copied");
    } catch {
      notice("denied");
      if (field.current?.isConnected && !document.hidden) {
        field.current.focus();
        field.current.select();
      }
    }
  }
  return (
    <div className={css.locator}>
      <small>
        {t(
          "仅内部使用。定位码含版本、条款序号和摘要指纹。在同一标包内清除其他筛选后粘贴至搜索框。",
          "Internal use only. The locator contains the edition, item number and digests. Clear other filters and paste into search in this lot.",
        )}
      </small>
      <textarea
        ref={field}
        readOnly
        rows={3}
        aria-label={t("条款定位码", "Item locator")}
        value={value}
        onFocus={(e) => e.target.select()}
      />
      <div className={css.summary}>
        <button
          type="button"
          disabled={status === "busy"}
          onClick={() => void copy()}
        >
          {t("复制定位码", "Copy locator")}
        </button>
        <span role="status">
          {status === "denied"
            ? t(
                "浏览器拒绝复制，请手动复制选中文本",
                "Copy unavailable. Copy the selected text manually.",
              )
            : status === "copied"
              ? t("已复制定位码", "Locator copied")
              : status === "busy"
                ? t("复制中", "Copying")
                : ""}
        </span>
      </div>
    </div>
  );
}
export function Citations({
  book,
  entry,
  index,
  en,
  visit,
}: {
  book: Book;
  entry: Entry;
  index: EvidenceIndex;
  en: boolean;
  visit: (r: Entry) => void;
}) {
  const [expanded, expand] = useState(false);
  const t = (cn: string, eng: string) => (en ? eng : cn);
  const groups = index.get(entry);
  const value = locator(book, entry);
  if (book.block || (!groups && !value)) return null;
  return (
    <div className={css.context}>
      <button
        type="button"
        aria-expanded={expanded}
        onClick={() => expand(!expanded)}
      >
        {expanded
          ? t("收起定位与引用", "Hide citations")
          : groups
            ? t("核对复用编号", "Check shared references") +
              " · " +
              groups.length
            : t("条款定位码", "Item locator")}
      </button>
      {expanded && (
        <>
          {groups && (
            <>
              <small>
                {t(
                  "仅在本标包比对编号。编号相同不代表同一份证明，差异须回查材料，不能据此判错。",
                  "References are compared within this lot. Matching numbers may refer to different evidence. Verify differences against the originals.",
                )}
              </small>
              {groups.map((group, i) => (
                <Related key={i} {...{ group, entry, en, visit }} />
              ))}
            </>
          )}
          {value && <Locator value={value} en={en} />}
        </>
      )}
    </div>
  );
}
export function SearchGuide({
  en,
  preview = false,
}: {
  en: boolean;
  preview?: boolean;
}) {
  return (
    <details className={css.guide}>
      <summary>{en ? "Search tips" : "查找方法"}</summary>
      <div>
        {en
          ? "Combine terms with spaces. Use “service hours” for a phrase, #2-8 for a range and p:3 for a page."
          : "空格连接多个条件。“服务 时间”查完整短语，#2-8 查连续条款，页:3 查页码。"}
      </div>
      {!preview && (
        <div>
          {en
            ? 'Use ref:"A 1" for an exact reference or quote:"June 1" for response quotes. Pasting a locator checks the edition and digests.'
            : "编号:“A 1” 精确核对编号，引文:“六月一日” 查响应引文。粘贴定位码时会核对版本与摘要指纹。"}
        </div>
      )}
    </details>
  );
}
