"use client";
import asset from "./asset-workspace.module.css";
import { CommercialIcon } from "./icons";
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
  const term = query.normalize("NFKC").trim().toLocaleLowerCase();
  const words = term.split(/\s+/u);
  const visible = records?.filter((item) => {
    const text=[item.title,item.publisher,item.project?.number,item.project?.package_number].join(" ").normalize("NFKC").toLocaleLowerCase();
    return words.every(word=>text.includes(word));
  });
  const results = useRef<HTMLUListElement>(null);
  const input = useRef<HTMLInputElement>(null);
  return (
    <section aria-label="可读公告及依据" className={asset.directory}>
      <div className={asset.tools}>
        <Field label="筛选本页公告、发布单位或包号">
          <span className={asset.search}>
            <CommercialIcon name="search" size={17} />
            <input ref={input} type="search" className={fieldClass} value={query}
              placeholder="公告、单位、项目编号或包号"
              onKeyDown={event=>{
                if (!event.nativeEvent.isComposing && event.key === "ArrowDown" && visible?.length) {
                  event.preventDefault();
                  results.current?.querySelector("button")?.focus();
                }
              }}
              onChange={(event) => setQuery(event.target.value)}
            />
          </span>
        </Field>
        {query && <button className={secondaryClass} onClick={() => { setQuery(""); input.current?.focus(); }}>清除筛选</button>}
        <button className={secondaryClass} disabled={busy} onClick={() => {
          setRecords(null);
          void reload();
        }}>刷新目录</button>
      </div>
      {error && <p role="alert">{error}</p>}
      {!records && !error && <p role="status">正在读取可查阅的公告…</p>}
      {visible && (
        <>
          <p role="status" className={asset.count}>
            {term ? "当前筛选" : "最近可读公告（最多取 100 条，重复公告已归并）"} · {visible.length} 份
          </p>
          {!visible.length ? (
            <p className={asset.empty}>{term ? "当前条件无匹配。" : "当前没有可查阅的公告。"}</p>
          ) : (
            <div className={asset.frame}>
              <div aria-hidden="true" className={asset.head}>
                <span>公告名称</span><span>发布单位</span><span>标包范围</span><span>版本</span><span>依据</span>
              </div>
              <ul ref={results} className={asset.list} onKeyDown={event=>{
                if(event.defaultPrevented || event.nativeEvent.isComposing || !(event.target instanceof HTMLButtonElement) || !event.target.classList.contains(asset.title)) return;
                const row=event.target.closest("li");
                if(event.key==="Escape") input.current?.focus();
                else if(event.key==="ArrowUp" || event.key==="ArrowDown"){
                  event.preventDefault();
                  const next=event.key==="ArrowUp"?row?.previousElementSibling:row?.nextElementSibling;
                  if(next) next.querySelector("button")?.focus();
                  else if(event.key==="ArrowUp") input.current?.focus();
                }
              }}>
                {visible.map((item) => (
                  <li key={item.id} className={asset.row}>
                    <button type="button" className={asset.title}
                      data-return-focus={"directory-" + item.id}
                      onClick={() => nav.go({ tab: "intelligence", signalId: item.id })}>
                      <CommercialIcon name="review" size={17} />
                      <span>{item.title}</span>
                    </button>
                    <span>{item.publisher || "发布单位待核"}</span>
                    <span>{item.project?.package_number ? "包号 " + item.project.package_number : "范围待核"}</span>
                    <span>第 {item.version} 版</span>
                    <EvidenceReader {...auth} token={token} spaceId={spaceId} revisionApi={api}
                      signalId={item.id} revisionId={item.revision_id} context={item.title} label="查阅原文" />
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}
