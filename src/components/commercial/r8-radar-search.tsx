"use client";
import { useState } from "react";
import type { IntelligenceProps } from "./source-panels";
import { useIdempotency } from "./use-commercial-action";
import {
  Field,
  Notice,
  Panel,
  fieldClass,
  secondaryClass,
  buttonClass,
} from "./ui";
import { post, useAuthorizedRead } from "./r8-radar-ui";

import { ViewChanges } from "./r9-intake";

const initial = { buyer: "", region: "", industry: "", kind: "" };
type Filters = typeof initial;
interface Saved {
  id: string;
  revision: number;
  data: { name: string; filters: Filters };
}
interface Hit {
  id: string;
  title: string;
  kind: string;
  buyer: string;
  package: string | null;
  version: number;
}
const fields = {
  buyer: "采购主体",
  region: "地域关键词",
  industry: "行业关键词",
} as const;
export function RadarSearch(
  props: IntelligenceProps & { openSignal: (id: string) => void },
) {
  const { space, token } = props;
  const base = "/api/commercial/spaces/" + space.space_id + "/signal-search";
  const [tracking, setTracking] = useState("");
  const [draft, setDraft] = useState(initial),
    [active, setActive] = useState(initial),
    [name, setName] = useState(""),
    [offset, setOffset] = useState(0);
  const hits = useAuthorizedRead<{ items: Hit[]; total: number }>(
    base + "?" + new URLSearchParams({ ...active, offset: String(offset) }),
    token,
    props,
  );
  const views = useAuthorizedRead<{ items: Saved[] }>(
    base + "-views",
    token,
    props,
  );
  const idem = useIdempotency();
  const apply = (filters: Filters) => {
    setDraft(filters);
    setActive(filters);
    setOffset(0);
  };
  const save = async () => {
    const previous = views.data?.items.find(
      (v) =>
        v.data.name.toLocaleLowerCase() === name.trim().toLocaleLowerCase(),
    );
    const input = {
      name: name.trim(),
      filters: draft,
      expected_revision: previous?.revision ?? 0,
    };
    if (
      await views.perform(() =>
        post(base + "-views", token, {
          ...input,
          idempotency_key: idem(input),
        }),
      )
    ) {
      setName("");
      apply(draft);
      await views.reload();
    }
  };
  return (
    <Panel title="机会信号检索">
      <div className="grid gap-3">
        <p>采购主体按公告字段查找，地域和行业关键词在标题与原文中匹配。</p>
        <form
          className="grid gap-3 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            apply(draft);
          }}
        >
          {Object.entries(fields).map(([key, label]) => (
            <Field key={key} label={label}>
              <input
                maxLength={100}
                className={fieldClass}
                value={draft[key as keyof Filters]}
                onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
              />
            </Field>
          ))}
          <Field label="信号类别">
            <select
              className={fieldClass}
              value={draft.kind}
              onChange={(e) => setDraft({ ...draft, kind: e.target.value })}
            >
              {[
                ["", "全部类别"],
                ["procurement", "采购"],
                ["policy", "政策"],
                ["industry", "行业"],
                ["company", "企业"],
              ].map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </Field>
          <div>
            <button className={buttonClass}>应用检索条件</button>{" "}
            <button
              type="button"
              className={secondaryClass}
              onClick={() => apply(initial)}
            >
              重置条件
            </button>
          </div>
        </form>
        <details>
          <summary>我的检索视图</summary>
          <Field label="视图名称">
            <input
              maxLength={60}
              className={fieldClass}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <button
            className={secondaryClass}
            disabled={!name.trim() || !views.data || views.busy}
            onClick={() => void save()}
          >
            保存当前检索条件
          </button>
          <ul>
            {views.data?.items.map((v) => (
              <li key={v.id}>
                <button
                  className="cu-text-action"
                  onClick={() => apply(v.data.filters)}
                >
                  {v.data.name}
                </button>{" "}
                <button
                  className="cu-text-action"
                  aria-expanded={tracking === v.id}
                  onClick={() => setTracking(tracking === v.id ? "" : v.id)}
                >
                  查看新增命中
                </button>
                {tracking === v.id && (
                  <ViewChanges
                    key={v.id + ":" + v.revision}
                    {...props}
                    path={base + "-views/" + v.id + "/changes"}
                  />
                )}
              </li>
            ))}
          </ul>
        </details>
        <Notice error={hits.error || views.error} />
        {hits.data && (
          <>
            <p role="status">命中 {hits.data.total} 条</p>
            <ul>
              {hits.data.items.map((row) => (
                <li key={row.id} className="border-b py-2">
                  <button
                    className="cu-object-link"
                    onClick={() => props.openSignal(row.id)}
                  >
                    {row.title}
                  </button>
                  <p>
                    {row.buyer || "主体待核"} ·{" "}
                    {row.package ? row.package + " 包" : "范围待核"} · 第{" "}
                    {row.version} 版
                  </p>
                </li>
              ))}
            </ul>
            {hits.data.total > 25 && (
              <nav aria-label="信号结果翻页">
                <button
                  disabled={!offset}
                  onClick={() => setOffset(offset - 25)}
                >
                  上一页
                </button>{" "}
                第 {Math.floor(offset / 25) + 1} 页{" "}
                <button
                  disabled={offset + 25 >= hits.data.total}
                  onClick={() => setOffset(offset + 25)}
                >
                  下一页
                </button>
              </nav>
            )}
          </>
        )}
      </div>
    </Panel>
  );
}
