"use client";

import { useState } from "react";
import { SourceCheck, type SourceBody } from "./r19-memory";
import { commercialRequest } from "@/lib/api/commercial";
import type { MemoryRef } from "@/lib/api/commercial-memory";
import type { IntelligenceSignal } from "@/lib/api/intelligence";
import { SafeSourceLink } from "./source-link";
import { AuthBoundary, useCommercialAction } from "./use-commercial-action";

type Source = MemoryRef & { title?: string; url?: string };
type Evidence = SourceBody;
type Access = AuthBoundary & { markers?: string[]; memoryId: string; lookupId?: string; token: string; spaceId: string };

function SourceRevision({ source, token, spaceId, memoryId, lookupId, markers, ...auth }: Access & { source: Source }) {
  const [body, setBody] = useState<Evidence | null>(null);
  const text = body?.raw_text;
  const action = useCommercialAction(auth);
  async function showEvidence() {
    if (text) {
      setBody(null);
      return;
    }
    const result = await action.perform(() => commercialRequest<Evidence>(
      "/api/intelligence/evidence/" + encodeURIComponent(source.resource_id) + "?memory_id=" + encodeURIComponent(memoryId) + (lookupId ? "&lookup_id="+encodeURIComponent(lookupId) : ""), token,
    ));
    if (!result) return;
    const evidence = result.value;
    if (evidence.space_id !== spaceId || evidence.revision_id !== source.resource_id ||
        evidence.content_digest !== source.content_digest || !evidence.raw_text?.trim()) {
      action.setError("原件与当前引用不一致，请重新核对来源。");
      return;
    }
    setBody(evidence);
  }
  return <li className="space-y-1 text-xs leading-5">
    <div className="flex flex-wrap items-center gap-x-3">
      {source.url && source.title && <SafeSourceLink url={source.url} label={source.title} />}
      <button type="button" className="text-indigo-700 underline underline-offset-2"
        disabled={action.busy} aria-expanded={!!text} onClick={() => void showEvidence()}>
        {text ? "收起" : "查看"}第 {source.revision} 版原文
      </button>
    </div>
    {body && <SourceCheck body={body} markers={markers} />}
    {text && <p className="max-h-60 overflow-auto whitespace-pre-wrap break-words rounded border bg-white p-3">{text}</p>}
    {action.error && <p role="alert">{action.error}</p>}
  </li>;
}

export function MemorySources({ refs, signals, ...access }: Access & { refs: Source[]; signals?: IntelligenceSignal[] }) {
  if (!refs.length) return null;
  return <ul aria-label="经验原件" className="mt-2 space-y-2">
    {refs.map(ref => {
      const signal = signals?.find(item => item.space_id === access.spaceId &&
        item.revision_id === ref.resource_id && item.version === ref.revision && item.content_sha256 === ref.content_digest);
      const source = signal ? { ...ref, title: signal.title, url: signal.url } : ref;
      return <SourceRevision key={access.memoryId + ref.resource_id + ref.content_digest} source={source} {...access} />;
    })}
  </ul>;
}
