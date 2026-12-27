import type { SkillFields } from "@/lib/api/commercial-memory";

// The server decides access. This timer only shortens the lifetime of rendered copies.
// Use the greater elapsed time so clock changes or laptop sleep cannot extend it.
export function displayClock() {
  const origin = performance.now(), wall = Date.now();
  return (items: readonly { display_ttl_ms?: number }[], requireLease = true) => {
    const limit = items.reduce((ms, row) => {
      const ttl = row.display_ttl_ms;
      if (typeof ttl !== "number" || !Number.isFinite(ttl)) return requireLease ? 0 : ms;
      return Math.min(ms, ttl);
    }, 25000);
    return Math.floor(limit - Math.max(0, performance.now() - origin, Date.now() - wall));
  };
}

export function SkillGuidance({ fields, kind, content }: {
  fields?: SkillFields | null; kind: string; content: string;
}) {
  const raw = <p className="whitespace-pre-wrap break-words text-sm leading-6">{content}</p>;
  if (kind !== "procedure") return raw;
  if (!fields) return <>{raw}<p className="mt-2 text-xs text-slate-500">未单列判断条件，请先核对原件。</p></>;
  return <div className="my-2 space-y-2 break-words text-sm leading-6">
    <div className="flex flex-wrap items-baseline gap-x-2">
      <strong className="text-indigo-700">{fields.role}</strong>
      <span>{fields.applies}</span>
    </div>
    {fields.question && <p className="font-semibold">先问　{fields.question}</p>}
    <p className="rounded-md bg-amber-50 px-3 py-2 text-amber-900">
      <strong>暂停条件　</strong>{fields.stop}
    </p>
    <p className="whitespace-pre-wrap">{fields.steps}</p>
    <dl className="grid grid-cols-[4.5em_minmax(0,1fr)] gap-x-2 gap-y-1">
      {fields.counterexample && <><dt>不适用</dt><dd>{fields.counterexample}</dd></>}
      {fields.alternative && <><dt>替代办法</dt><dd>{fields.alternative}</dd></>}
      <dt>交接物</dt><dd>{fields.handoff}</dd>
      {fields.verify && <><dt>复核</dt><dd>{fields.verify}</dd></>}
    </dl>
    {!fields.question && <p className="text-xs text-slate-500">暂未补充带教追问</p>}
    <details className="text-xs text-slate-600"><summary className="cursor-pointer">核对完整卡片</summary>{raw}</details>
  </div>;
}
