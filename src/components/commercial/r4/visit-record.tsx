"use client";

import { useState } from "react";
import type { Followup } from "./work-list";

export function VisitRecord({ onSave }: { onSave: (task: Followup) => void }) {
  const [fact, setFact] = useState("");
  const [next, setNext] = useState("");
  const [owner, setOwner] = useState("林晓");
  const [due, setDue] = useState("");
  const [records, setRecords] = useState<Followup[]>([]);
  return <details className="r4-card r5-visit-log">
    <summary>填写拜访记录{records.length ? " · " + records.length + " 条" : ""}</summary>
    <form onSubmit={event => {
      event.preventDefault();
      if (!fact.trim() || !next.trim()) return;
      const task: Followup = { id: crypto.randomUUID(), title: next.trim(), owner, due: due || "待约定", tab: "coach", source: "", detail: fact.trim() };
      onSave(task); setRecords(previous => [...previous, task]); setFact(""); setNext(""); setDue("");
    }}>
      <label className="r4-field">客户反馈<textarea required rows={2} value={fact} onChange={e => setFact(e.target.value)} /></label>
      <label className="r4-field">约定的下一步<input required value={next} onChange={e => setNext(e.target.value)} /></label>
      <div className="r4-row"><label className="r4-field">负责人<select value={owner} onChange={e => setOwner(e.target.value)}><option>林晓</option><option>周宁</option></select></label>
        <label className="r4-field">跟进日期（可留空）<input type="date" value={due} onChange={e => setDue(e.target.value)} /></label></div>
      <button className="r4-btn primary" disabled={!fact.trim() || !next.trim()}>保存记录并创建跟进</button>
    </form>
    {records.length > 0 && <ol aria-label="本次拜访记录">{records.map(task => <li key={task.id}><strong>{task.detail}</strong><p>{task.owner} · {task.due} · {task.title}</p></li>)}</ol>}
  </details>;
}
