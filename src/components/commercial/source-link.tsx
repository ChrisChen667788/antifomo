import { CommercialIcon } from "./icons";

export function SafeSourceLink({
  url,
  label = "查看原始出处",
}: {
  url: string;
  label?: string;
}) {
  let valid = false;
  try {
    const parsed = new URL(url);
    valid = ["http:", "https:"].includes(parsed.protocol);
  } catch {
    /* Invalid URLs remain visible as text. */
  }
  if (valid && new URL(url).hostname.endsWith(".invalid"))
    return (
      <span className="text-xs text-slate-500">合成原文 · 仅供界面预览</span>
    );
  if (!valid)
    return <span className="text-sm text-amber-800">出处网址待核</span>;
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1 break-words text-sm font-medium text-indigo-700 underline decoration-indigo-200 underline-offset-4 hover:decoration-indigo-700 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-indigo-600"
    >
      {label}
      <CommercialIcon name="external" size={16} />
    </a>
  );
}
