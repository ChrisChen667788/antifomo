"use client";
import { useId, useRef, useState } from "react";
import type { Opportunity } from "@/lib/api/commercial-business";
import type { BidSummary } from "./r7-radar";
import { CommercialIcon } from "./icons";
import { packageName } from "./lot-status";
import { handoff, zones, type Zone, type Language } from "./r20-handoff-data";
import s from "./r20-handoff.module.css";

type Props = { opportunity: Opportunity; bids: BidSummary[] };
function Preview({ text, language }: { text: string; language: Language }) {
  const [status, setStatus] = useState<"busy" | "done" | "manual" | null>(null);
  const output = useRef<HTMLPreElement>(null);
  async function copy() {
    setStatus("busy");
    try {
      await navigator.clipboard.writeText(text);
      setStatus("done");
    } catch {
      const field = output.current;
      if (!field) return;
      setStatus("manual");
      field.focus({ preventScroll: true });
      window.getSelection()?.selectAllChildren(field);
    }
  }
  return (
    <>
      <pre
        ref={output}
        tabIndex={0}
        lang={language === "en" ? "en" : "zh-CN"}
        aria-label="交接摘要预览"
      >
        {text}
      </pre>
      <div className={s.row}>
        <span role="status">
          {status === "manual"
            ? "无法自动复制，请手动复制上方摘要。"
            : status === "done"
              ? "已复制。只在对应的内部项目会话中使用。"
              : status === "busy"
                ? "复制中…"
                : "摘要省略客户、姓名、金额和原文。请核对最新记录后再转交。"}
        </span>
        <button
          type="button"
          className={s.copy}
          onClick={copy}
          disabled={status === "busy"}
        >
          <CommercialIcon
            name={status === "done" ? "check" : "handoff"}
            size={16}
          />
          复制摘要
        </button>
      </div>
    </>
  );
}

export function GlobalHandoff({ opportunity, bids }: Props) {
  const [open, toggle] = useState(false);
  const [language, setLanguage] = useState<Language>("both");
  const [zone, setZone] = useState<Zone>("Europe/London");
  const [selected, setSelected] = useState("");
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useId();
  const index = selected ? bids.findIndex((b) => b.bid_id === selected) : null;
  const value = open ? handoff(opportunity, bids, index, zone, language) : null;
  const offset = value?.pair?.difference ?? 0;
  return (
    <div
      className={s.box}
      onKeyDown={(e) => {
        if (open && e.key === "Escape") {
          e.stopPropagation();
          toggle(false);
          trigger.current?.focus();
        }
      }}
    >
      <button
        type="button"
        className={s.expand}
        aria-label="跨时区交接"
        ref={trigger}
        aria-expanded={open}
        aria-controls={panel}
        onClick={() => toggle(!open)}
      >
        <CommercialIcon name="clock" size={18} />
        跨时区交接
        <span aria-hidden="true" className={s.hint}>
          中英摘要
        </span>
        <CommercialIcon name="chevron" size={16} />
      </button>
      <div id={panel} hidden={!open}>
        {open && (
          <div className={s.panel}>
            <div className={s.filters}>
              <label>
                交接事项
                <select
                  aria-label="交接事项"
                  value={selected}
                  onChange={(e) => setSelected(e.target.value)}
                >
                  <option value="">内部跟进</option>
                  {index === -1 && (
                    <option value={selected} disabled>
                      已不可见，请重新选择
                    </option>
                  )}
                  {bids.map((b) => (
                    <option key={b.bid_id} value={b.bid_id}>
                      {packageName(b)} · {b.title}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                接手地时区
                <select
                  aria-label="接手地时区"
                  value={zone}
                  onChange={(e) => setZone(e.target.value as Zone)}
                >
                  {Object.entries(zones).map(([key, names]) => (
                    <option key={key} value={key}>
                      {names.join(" · ")}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                摘要语言
                <select
                  aria-label="摘要语言"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as Language)}
                >
                  <option value="both">中英双语</option>
                  <option value="zh">简体中文</option>
                  <option value="en">English</option>
                </select>
              </label>
            </div>
            {value ? (
              <>
                {value.pair && (
                  <div className={s.pair}>
                    <div>
                      <span>北京</span>
                      <strong>{value.pair.base.clock}</strong>
                      <small>
                        {value.pair.base.day}{" "}
                        <bdi>{value.pair.base.offset}</bdi>
                      </small>
                    </div>
                    <div>
                      <span>{zones[zone][0]}</span>
                      <strong>{value.pair.remote.clock}</strong>
                      {offset !== 0 && (
                        <em>{offset > 0 ? "次日" : "前一日"}</em>
                      )}
                      <small>
                        {value.pair.remote.day}{" "}
                        <bdi>{value.pair.remote.offset}</bdi>
                      </small>
                    </div>
                  </div>
                )}
                <Preview
                  key={JSON.stringify([zone, selected, language, value.text])}
                  text={value.text}
                  language={language}
                />
              </>
            ) : (
              <p role="status">所选记录已不可见，请重新选择。</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
