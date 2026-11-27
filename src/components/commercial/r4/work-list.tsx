"use client";

import { useState } from "react";
import type { DealTab } from "./deal-workspace";
import "./work-list.css";

export type Followup = {
  id: string;
  title: string;
  owner: string;
  due: string;
  tab: DealTab;
  source: string;
  detail: string;
};

const initialTasks: Followup[] = [
  { id: "base-meeting", title: "确认首次需求会的参会人", owner: "林晓", due: "11 月 02 日", tab: "coach", source: "interview", detail: "联系售后服务负责人，请对方带一张脱敏工单参加。信息中心的参会人待业务方引荐。" },
  { id: "base-bid", title: "核对采购更正和资格附件", owner: "周宁", due: "待约定", tab: "bid", source: "amendment", detail: "采购方已修改澄清截止时间。先索取资格附件，再和商务同事决定是否投入标书准备。" },
  { id: "base-delivery", title: "核对试点验收方法", owner: "待指派", due: "交接演练", tab: "delivery", source: "acceptance", detail: "核对试点样本的提供方、接口授权和验收人。承诺范围仍在讨论。" },
];

const actions: Record<string, Omit<Followup, "id" | "due">> = {
  "meeting-prep": { title: "完成首次拜访准备", owner: "林晓", tab: "coach", source: "interview", detail: "准备三个访谈问题，核对业务发起人和本次拜访材料。" },
  qualification: { title: "向采购方核实资格与附件", owner: "周宁", tab: "bid", source: "notice", detail: "请采购方提供完整资格条款，记录答复及附件修订。" },
  "poc-scope": { title: "与售前确认 POC 范围", owner: "周宁", tab: "delivery", source: "acceptance", detail: "对齐可测样本、验收方法和双方责任。" },
  handover: { title: "完成销售到交付交接", owner: "待指派", tab: "delivery", source: "capability", detail: "逐项核对售前承诺与交付接收情况。" },
  "service-review": { title: "整理服务回访与复盘", owner: "待指派", tab: "service", source: "service", detail: "核对回访时新增的问题和已经验证的措施。" },
};
const tabActions: Record<DealTab, string> = { overview: "查看项目", coach: "准备拜访", bid: "核对条款", delivery: "检查交接", service: "打开回访记录" };
const views = ["全部", "分给我的", "待指派", "已完成"] as const;

export function WorkList({ queued, followups, done, onToggle, open, evidence }: {
  queued: string[]; followups: Followup[]; done: string[];
  onToggle: (id: string) => void; open: (tab: DealTab) => void; evidence: (id: string) => void;
}) {
  const [view, setView] = useState<typeof views[number]>("全部");
  const [selectedId, setSelectedId] = useState("base-meeting");
  const fromCards = queued.filter(id => actions[id]).map(id => ({ ...actions[id], id, due: "待约定" }));
  const tasks = [...initialTasks, ...fromCards, ...followups];
  const filtered = tasks.filter(task => {
    if (view === "分给我的") return task.owner === "林晓" && !done.includes(task.id);
    if (view === "待指派") return task.owner === "待指派" && !done.includes(task.id);
    if (view === "已完成") return done.includes(task.id);
    return true;
  });
  const selected = filtered.find(task => task.id === selectedId) ?? filtered[0];
  return <>
    <div className="r4-page-title"><div><h1>跟进事项</h1><p>商业化团队 · 示例工作日 2026 年 11 月 2 日</p></div></div>
    <div className="r5-work-grid">
      <section className="r4-card r5-inbox">
        <div className="r5-list-toolbar"><h2>团队任务</h2><span>{tasks.length - done.length} 项待办</span></div>
        <div className="r4-filter" aria-label="任务视图">{views.map(v => <button key={v} onClick={() => setView(v)} aria-pressed={view === v}>{v}</button>)}</div>
        <div className="r5-columns" aria-hidden="true"><span>任务 / 客户</span><span>负责人</span><span>跟进期限</span></div>
        {filtered.map(task => <div key={task.id} className="r4-task r5-task" data-selected={task.id === selected?.id}>
          <input type="checkbox" aria-label={"完成 " + task.title} checked={done.includes(task.id)} onChange={() => onToggle(task.id)} />
          <button className={done.includes(task.id) ? "completed" : ""} onClick={() => setSelectedId(task.id)} aria-pressed={selected?.id === task.id}>
            <strong>{task.title}</strong><small>澄川制造 · 企业知识与服务协同平台</small>
          </button><span>{task.owner}</span><span>{task.due}</span>
        </div>)}
        {filtered.length === 0 && <p className="r4-empty">此视图暂无任务。</p>}
      </section>
      {selected && <aside className="r4-card r5-context" aria-label="所选任务"><p>任务详情</p><h2>{selected.title}</h2>
        <dl><dt>客户</dt><dd>澄川制造</dd><dt>负责人</dt><dd>{selected.owner}</dd><dt>状态</dt><dd>{done.includes(selected.id) ? "已完成" : "待办理"}</dd></dl>
        <p>{selected.detail}</p><div className="r4-row"><button className="r4-btn primary" onClick={() => open(selected.tab)}>{tabActions[selected.tab]}</button>{selected.source && <button className="r4-btn" onClick={() => evidence(selected.source)}>查看依据</button>}</div>
      </aside>}
    </div>
    <section className="r4-card r5-update"><div><h2>最近变更</h2><p>澄川制造采购更正　·　澄清截止延至 11 月 10 日 17:00，投标截止仍待公布。</p></div><button className="r4-btn" onClick={() => evidence("amendment")}>查看更正原文</button></section>
  </>;
}
