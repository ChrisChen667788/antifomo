"use client";

import { useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import { buttonClass, fieldClass, Notice, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

type Basis = {
  title: string;
  version: number;
  filename: string | null;
  attachment_version: number | null;
};
type Location = { paragraph: number; page: number | null; start: number };
type Field = {
  key: string;
  label: string;
  status: "confirmed" | "needs_evidence" | "stale" | "unreviewed";
  value?: string;
  note?: string;
  basis?: Basis;
  actor_id?: string;
  reviewed_at?: string;
  citation?: Location & { quote: string; end: number };
};
type Candidate = {
  field: string;
  segment_id: string;
  quote: string;
  value: string;
  start: number;
};
type Checks = {
  revision: number;
  basis_token: string;
  basis: Basis;
  fields: Field[];
  candidates: Candidate[];
  can_confirm: boolean;
  can_request: boolean;
  closed: boolean;
};
type Segment = Location & { id: string; text: string };
type SearchResult = {
  items: Segment[];
  total: number;
  next_offset: number | null;
  basis_token: string;
};

const status = {
  confirmed: "已核",
  needs_evidence: "待补证",
  stale: "依据已变，待复核",
  unreviewed: "待核",
};
function position(s: Location) {
  return (
    (s.page == null ? "原文未标页" : "第 " + s.page + " 页") +
    " · 第 " +
    s.paragraph +
    " 段"
  );
}
function source(b: Basis) {
  return (
    b.title +
    " · 公告第 " +
    b.version +
    " 版" +
    (b.filename
      ? " · " + b.filename + " 第 " + b.attachment_version + " 版"
      : "")
  );
}

export function FieldChecks(
  props: ProjectProps & {
    target: "bid" | "policy";
    recordId: string;
    clause: string;
    label: string;
  },
) {
  const { perform, busy, error, setError } = useCommercialAction(props);
  const [open, setOpen] = useState(false),
    [data, setData] = useState<Checks | null>(null);
  const [field, setField] = useState("subject"),
    [search, setSearch] = useState(""),
    [result, setResult] = useState<SearchResult | null>(null);
  const [segment, setSegment] = useState<Segment | null>(null),
    [quote, setQuote] = useState(""),
    [value, setValue] = useState("");
  const [note, setNote] = useState(""),
    [occurrence, setOccurrence] = useState(0),
    [searched, setSearched] = useState("");
  const idem = useIdempotency();
  const url =
    projectPath(props.opportunity.id) +
    "/field-checks/" +
    props.target +
    "/" +
    encodeURIComponent(props.recordId) +
    "/" +
    encodeURIComponent(props.clause);
  const serial = useRef(0);
  const token = props.token;

  function resetInput() {
    setSegment(null);
    setQuote("");
    setValue("");
    setNote("");
    setOccurrence(0);
  }
  useEffect(() => () => { serial.current += 1; }, []);
  async function toggle() {
    const current = ++serial.current;
    setOpen(!open);
    setData(null);
    setResult(null);
    resetInput();
    setSearch("");
    if (!open) {
      const response = await perform(() => commercialRequest<Checks>(url, token));
      if (current === serial.current && response) setData(response.value);
    }
  }

  async function find(text: string, offset = 0, pick?: Candidate) {
    const current = ++serial.current;
    const response = await perform(() =>
      commercialRequest<SearchResult>(
        url +
          "/segments?search=" +
          encodeURIComponent(text) +
          "&offset=" +
          offset,
        token,
      ),
    );
    if (current !== serial.current) return;
    if (!response) {
      setData(null);
      setResult(null);
      resetInput();
      return;
    }
    if (response.value.basis_token !== data?.basis_token) {
      setData(null);
      setResult(null);
      resetInput();
      setError("依据已更新，请关闭后重新打开核查。");
      return;
    }
    setResult(response.value);
    setSearched(text);
    if (pick) {
      const match = response.value.items.find((r) => r.id === pick.segment_id);
      if (match) {
        setSegment(match);
        setQuote(pick.quote);
        setValue(pick.value);
        setOccurrence(0);
      }
    }
  }
  const occurrences: number[] = [];
  if (segment && quote) {
    let from = 0;
    while (from <= segment.text.length) {
      const at = segment.text.indexOf(quote, from);
      if (at < 0) break;
      occurrences.push(
        segment.start + Array.from(segment.text.slice(0, at)).length,
      );
      from = at + quote.length;
    }
  }
  async function save(state: "confirmed" | "needs_evidence") {
    const current = serial.current;
    if (!data) return;
    if (
      state === "confirmed" &&
      (!segment ||
        !value.trim() ||
        !quote.includes(value) ||
        occurrences[occurrence] === undefined)
    ) {
      setError("请选择原文段落，填写引用中可直接找到的字段值。");
      return;
    }
    if (state === "needs_evidence" && !note.trim()) {
      setError("请填写需要补充的资料。");
      return;
    }
    const payload = {
      expected_revision: data.revision,
      basis_token: data.basis_token,
      status: state,
      note,
      ...(state === "confirmed"
        ? {
            segment_id: segment!.id,
            start: occurrences[occurrence],
            quote,
            value,
          }
        : {}),
    };
    const response = await perform(() =>
      commercialRequest<Checks>(
        url + "/" + field,
        token,
        sendJSON({ ...payload, idempotency_key: idem({ field, ...payload }) }),
      ),
    );
    if (current !== serial.current) return;
    if (response) {
      setData(response.value);
      resetInput();
    } else {
      setData(null);
      setResult(null);
      resetInput();
    }
  }
  return (
    <div className="my-2">
      <button
        type="button"
        className={secondaryClass}
        aria-expanded={open}
        aria-label={props.label + " · 字段核查"}
        onClick={() => void toggle()}
      >
        字段核查
      </button>
      {open && (
        <section
          aria-label={props.label + " · 关键字段"}
          className="mt-2 space-y-2 rounded border p-3"
        >
          <Notice error={error} />
          {!data && !busy && (
            <button
              type="button"
              className={secondaryClass}
              onClick={() => void toggle()}
            >
              关闭后重新读取
            </button>
          )}
          {data && (
            <>
              <p>
                <strong>{source(data.basis)}</strong>
              </p>
              <dl>
                {data.fields.map((row) => (
                  <div className="border-t py-1" key={row.key}>
                    <dt>
                      <b>{row.label}</b> · {status[row.status]}
                    </dt>
                    <dd>
                      {row.value && (
                        <p>
                          {row.status === "stale" ? "此前登记 · " : ""}
                          {row.value}
                        </p>
                      )}
                      {row.citation && (
                        <details>
                          <summary>查看原文与位置</summary>
                          <p>
                            {row.basis && source(row.basis)} ·{" "}
                            {position(row.citation)} · 字符 {row.citation.start}
                            –{row.citation.end}
                          </p>
                          <blockquote>{row.citation.quote}</blockquote>
                        </details>
                      )}
                      {row.note && <p>{row.note}</p>}
                      {row.actor_id && (
                        <small>
                          {props.assignees.find(
                            (x) => x.user_id === row.actor_id,
                          )?.name ?? "经办成员"}{" "}
                          · {new Date(row.reviewed_at!).toLocaleString()}
                        </small>
                      )}
                    </dd>
                  </div>
                ))}
              </dl>
              {data.can_request && (
                <fieldset className="space-y-2 border-t pt-2">
                  <legend>核对或补充字段</legend>
                  <label>
                    字段
                    <select
                      className={fieldClass}
                      value={field}
                      onChange={(e) => {
                        setField(e.target.value);
                        resetInput();
                      }}
                    >
                      {data.fields.map((f) => (
                        <option key={f.key} value={f.key}>
                          {f.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  {data.can_confirm && (
                    <>
                      {data.candidates
                        .filter((c) => c.field === field)
                        .map((c) => (
                          <button
                            type="button"
                            key={c.segment_id}
                            className={secondaryClass}
                            disabled={busy}
                            onClick={() => {
                              setSearch(c.quote.slice(0, 70));
                              void find(c.quote.slice(0, 70), 0, c);
                            }}
                          >
                            核对原文候选 · {c.value}
                          </button>
                        ))}
                      <label>
                        检索本版原文
                        <input
                          className={fieldClass}
                          value={search}
                          maxLength={160}
                          onChange={(e) => setSearch(e.target.value)}
                        />
                      </label>
                      <button
                        className={secondaryClass}
                        type="button"
                        disabled={busy}
                        onClick={() => void find(search)}
                      >
                        查找段落
                      </button>
                      {result && (
                        <div>
                          <p>共 {result.total} 段</p>
                          {result.items.map((s) => (
                            <button
                              type="button"
                              key={s.id}
                              className={secondaryClass}
                              onClick={() => {
                                setSegment(s);
                                setQuote(
                                  Array.from(s.text).slice(0, 2000).join(""),
                                );
                                setValue("");
                                setOccurrence(0);
                              }}
                            >
                              {position(s)} · {s.text.slice(0, 75)}
                            </button>
                          ))}
                          {result.next_offset !== null && (
                            <button
                              type="button"
                              className={secondaryClass}
                              onClick={() =>
                                void find(searched, result.next_offset!)
                              }
                            >
                              下一页段落
                            </button>
                          )}
                        </div>
                      )}
                      {segment && (
                        <>
                          <blockquote className="max-h-48 overflow-auto whitespace-pre-wrap">
                            {segment.text}
                          </blockquote>
                          <label>
                            引用原文
                            <textarea
                              className={fieldClass}
                              value={quote}
                              onChange={(e) => {
                                setQuote(e.target.value);
                                setOccurrence(0);
                              }}
                              maxLength={2000}
                            />
                          </label>
                          {occurrences.length > 1 && (
                            <label>
                              重复文字位置
                              <select
                                className={fieldClass}
                                value={occurrence}
                                onChange={(e) =>
                                  setOccurrence(Number(e.target.value))
                                }
                              >
                                {occurrences.map((p, i) => (
                                  <option key={p} value={i}>
                                    字符 {p}
                                  </option>
                                ))}
                              </select>
                            </label>
                          )}
                          <label>
                            原文中的字段值
                            <input
                              className={fieldClass}
                              value={value}
                              onChange={(e) => setValue(e.target.value)}
                              maxLength={1000}
                            />
                          </label>
                        </>
                      )}
                    </>
                  )}
                  <label>
                    核查备注或待补资料
                    <input
                      className={fieldClass}
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      maxLength={1000}
                    />
                  </label>
                  <div className="flex gap-2">
                    {data.can_confirm && (
                      <button
                        type="button"
                        className={buttonClass}
                        disabled={busy || !segment}
                        onClick={() => void save("confirmed")}
                      >
                        确认此字段
                      </button>
                    )}
                    <button
                      type="button"
                      className={secondaryClass}
                      disabled={busy}
                      onClick={() => void save("needs_evidence")}
                    >
                      登记待补证
                    </button>
                  </div>
                  {!data.can_confirm && (
                    <p>
                      {data.closed
                        ? "本版依据已停用，可登记仍缺的资料。"
                        : "此条款由指定复核人确认。"}
                    </p>
                  )}
                </fieldset>
              )}
            </>
          )}
        </section>
      )}
    </div>
  );
}
