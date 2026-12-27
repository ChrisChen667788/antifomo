"use client";
import { useState } from "react";
import { lines, secondaryClass } from "./ui";
import styles from "./sector-rules.module.css";
import integrated from "./ai-software-track.json";
import infrastructure from "./infrastructure-track.json";
import scenarios from "./customer-service-track.json";
const sectors = [
  {
    name: "企业 AI",
    terms: ["企业人工智能", "大模型应用"],
    group: "企业人工智能=企业AI|模型部署|智能体平台",
    omit: "算力租赁",
  },
  {
    name: "知识检索",
    terms: ["知识库", "知识检索"],
    group: "知识检索=智能检索|语义检索|知识问答|检索增强生成",
    omit: "图书采购",
  },
  {
    name: "数字化改造",
    terms: ["数字化改造", "系统集成"],
    group: "数字化改造=数智化改造|数字化转型|流程数字化",
    omit: "设备租赁",
  },
  { ...integrated, group: integrated.groups.join("，") },
  { ...infrastructure, group: infrastructure.groups.join("，") },
  { ...scenarios, group: scenarios.groups.join("，") },
];
export function SectorRules({
  words,
  change,
  tuning = false,
}: {
  words: Record<string, string>;
  change: (v: Record<string, string>) => void;
  tuning?: boolean;
}) {
  const [choice, setChoice] = useState(0);
  const selected = sectors[choice];
  const [region, setRegion] = useState("");
  const draft: Record<string, string[]> = {
    [tuning ? "aliases" : "terms"]: selected.terms,
    synonym_groups: lines(selected.group),
    subject_exclusions: [selected.omit],
    title_exclusions:
      "skipTitles" in selected ? selected.skipTitles : ["监理服务", "造价咨询"],
    regions: lines(region),
  };
  const revised = Object.fromEntries(
    Object.entries(draft).map(([k, v]) => [
      k,
      [...new Set([...lines(words[k] ?? ""), ...v])].join("，"),
    ]),
  );
  const groupOwners = new Map<string, string>();
  let conflict = "";
  const vocabulary = new Set([
    ...lines(revised.terms ?? words.terms ?? ""),
    ...lines(revised.aliases ?? words.aliases ?? ""),
  ]);
  for (const group of lines(revised.synonym_groups)) {
    const [head, ...terms] = group.split(/[=|]/).map((s) => s.trim());
    for (const term of [head, ...terms]) {
      if (groupOwners.has(term) && groupOwners.get(term) !== head)
        conflict = term;
      groupOwners.set(term, head);
      vocabulary.add(term);
    }
  }
  const issue = conflict
    ? `「${conflict}」已归入其他同义词组，请先核对现有分组。`
    : vocabulary.size > 24
      ? `合并后有 ${vocabulary.size} 个词，最多 24 个。请精简现有词表或新建订阅。`
      : "";
  const current = Object.entries(revised).every(
    ([k, v]) => v === (words[k] ?? ""),
  );
  return (
    <details className={styles.sample}>
      <summary>按行业补充词表</summary>
      <div className={styles.row}>
        <label>
          行业主题
          <select
            value={choice}
            onChange={(e) => setChoice(Number(e.target.value))}
          >
            {sectors.map((s, i) => (
              <option key={s.name} value={i}>
                {s.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          追加地区
          <input
            value={region}
            placeholder="例如 深圳，杭州"
            onChange={(e) => setRegion(e.target.value)}
          />
        </label>
      </div>
      <p>
        {selected.terms.join("、")} · {selected.group}
      </p>
      <p>
        标的排除「{selected.omit}
        」，标题排除「{draft.title_exclusions.join("」「")}
        」。混合项目请复核排除词。原有手工词条会保留。
      </p>
      {selected === scenarios && (
        <p>用于查找以业务场景命名的项目。建议单独建订阅，再跨订阅核读。规则命中不代表已有明确采购需求。</p>
      )}
      {selected.name === infrastructure.name && (
        <p>建议单独订阅。服务器搭售软件时，先核实整包资质、授权与交付能力。</p>
      )}
      {issue && <p role="alert">{issue}</p>}
      <button
        type="button"
        className={secondaryClass}
        disabled={current || !!issue}
        onClick={() => change({ ...words, ...revised })}
      >
        {current ? "已在草稿中" : "追加到草稿"}
      </button>
    </details>
  );
}
