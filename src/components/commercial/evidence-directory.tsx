"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  type IntelligenceApi,
  type IntelligenceSignal,
} from "@/lib/api/intelligence";
import { EvidenceReader } from "./evidence-reader";
import {
  useCommercialAction,
  type AuthBoundary,
} from "./use-commercial-action";
import { useReturnState, useWorkspaceNavigation } from "./workspace-navigation";
import { Field, fieldClass, secondaryClass } from "./ui";

export function EvidenceDirectory({
  api,
  token,
  spaceId,
  ...auth
}: AuthBoundary & {
  api: IntelligenceApi;
  token: string;
  spaceId: string;
}) {
  const { perform, error, busy } = useCommercialAction(auth);
  const [records, setRecords] = useState<IntelligenceSignal[] | null>(null);
  const request = useRef<symbol | null>(null);
  const [query, setQuery] = useReturnState("directory-filter", "");
  const nav = useWorkspaceNavigation();
  const reload = useCallback(async () => {
    const current = Symbol();
    request.current = current;
    const response = await perform(() => api.signals(token, spaceId));
    if (request.current === current)
      setRecords(
        response?.value.filter((item) => item.space_id === spaceId) ?? null,
      );
  }, [api, perform, spaceId, token]);
  useEffect(() => {
    let active = true;
    const refreshVisible = () => {
      if (active && !document.hidden) void reload();
    };
    void Promise.resolve().then(() => {
      if (active) void reload();
    });
    window.addEventListener("focus", refreshVisible);
    document.addEventListener("visibilitychange", refreshVisible);
    return () => {
      active = false;
      request.current = null;
      window.removeEventListener("focus", refreshVisible);
      document.removeEventListener("visibilitychange", refreshVisible);
    };
  }, [reload]);
  const term = query.trim().toLocaleLowerCase();
  const visible = records?.filter((item) =>
    [item.title, item.publisher, item.project?.package_number].some((value) =>
      value?.toLocaleLowerCase().includes(term),
    ),
  );
  return (
    <section aria-label="可读公告及依据" className="cu-directory">
      <div className="cu-directory-filters">
        <Field label="筛选本页公告、发布单位或包号">
          <input
            type="search"
            className={fieldClass}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </Field>
        <button
          className={secondaryClass}
          disabled={busy}
          onClick={() => {
            setRecords(null);
            void reload();
          }}
        >
          刷新目录
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {!records && !error && <p role="status">正在读取可查阅的公告…</p>}
      {visible && (
        <>
          <p className="cu-meta">
            {term ? "当前筛选" : "最近可读公告（最多取 100 条，重复公告已归并）"}{" "}
            · {visible.length} 份
          </p>
          {visible.length === 0 &&
            (term ? (
              <p>
                当前条件无匹配。{" "}
                <button className={secondaryClass} onClick={() => setQuery("")}>
                  清除筛选
                </button>
              </p>
            ) : (
              <p>当前没有可查阅的公告。</p>
            ))}
          <ul>
            {visible.map((item) => (
              <li key={item.id}>
                <div>
                  <button
                    type="button"
                    className="cu-object-link"
                    data-return-focus={"directory-" + item.id}
                    onClick={() =>
                      nav.go({ tab: "intelligence", signalId: item.id })
                    }
                  >
                    {item.title}
                  </button>
                  <p className="cu-meta">
                    {item.publisher || "发布单位待核"} ·{" "}
                    {item.project?.package_number
                      ? "包号 " + item.project?.package_number
                      : "范围待核"}{" "}
                    · 第 {item.version} 版
                  </p>
                </div>
                <EvidenceReader
                  {...auth}
                  token={token}
                  spaceId={spaceId}
                  revisionApi={api}
                  signalId={item.id}
                  revisionId={item.revision_id}
                  context={item.title}
                  label="查阅原文"
                />
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
