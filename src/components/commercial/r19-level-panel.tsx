"use client";
import { useState } from "react";
import { level, levelBrief, type Allocation, type Job } from "./r19-level";
import { margin } from "./r18-plan";
import s from "./r19-outcomes.module.css";

type Props = {
  tasks: Job[];
  people: { user_id: string; name: string }[];
  anchor: string;
  limit: string;
  jump: (id: string) => void;
};
const days = ["日", "一", "二", "三", "四", "五", "六"];
const hours = (minutes: number) => Number((minutes / 60).toFixed(2)) + " 小时";
const valid = (v: string) => (v.trim() === "" ? NaN : Number(v));

export function LevelPanel(props: Props) {
  const [opened, toggle] = useState(false);
  return (
    <details className={s.box} onToggle={(e) => toggle(e.currentTarget.open)}>
      <summary>人员排期 · 核对同一人并行和工作日</summary>
      {opened && <Planner {...props} />}
    </details>
  );
}
function Planner({ people, anchor, limit, tasks, jump }: Props) {
  const [owners, assign] = useState(new Map<string, string>()),
    [caps, setCaps] = useState(new Map<string, string>()),
    [week, setWeek] = useState([1, 2, 3, 4, 5]);
  const [except, exception] = useState<Allocation[]>([]);
  const [reference, pin] = useState<{
    date: string;
    days: number;
    anchor: string;
    names: string;
  } | null>(null);
  const jobs = tasks.map((t) => ({ ...t, owner: owners.get(t.id) ?? t.owner }));
  const members = people.filter((p) => jobs.some((t) => t.owner === p.user_id));
  const daily = new Map(
    members.map((p) => [p.user_id, valid(caps.get(p.user_id) ?? "8")]),
  );
  const name = (id: string) =>
    people.find((p) => p.user_id === id)?.name ?? "待指派";
  const title = (id: string) => jobs.find((t) => t.id === id)?.title;
  const res = level(jobs, { anchor, week, daily, exceptions: except });
  const patch = (i: number, v: Partial<Allocation>) =>
    exception(except.map((e, k) => (i === k ? { ...e, ...v } : e)));
  const names = jobs.map((t) => name(t.owner)).join("、");
  const loadDays =
    "error" in res ? [] : [...new Set(res.slots.map((x) => x.day))].sort();
  const [day, chooseDay] = useState("");
  const selected = loadDays.includes(day) ? day : loadDays[0];
  return (
    <div className={s.panel}>
      <p className={s.muted}>
        原交付日的次日起算。1 人日按 8
        小时，可分天执行。同人同日共享可用量，前置项完成次日再接续。每项原顺延仍作该项工期下限。仅模拟，可折叠重置。
      </p>
      <div>
        {jobs.map((t) => (
          <div key={t.id} className={s.row}>
            <div>
              {t.title}
              <p className={s.muted}>
                {t.effort == null ? "人日待核" : t.effort + " 人日"}
              </p>
            </div>
            <label>
              试排负责人
              <select
                aria-label={t.title + " 试排负责人"}
                value={daily.has(t.owner) ? t.owner : ""}
                onChange={(e) =>
                  assign(new Map(owners).set(t.id, e.target.value))
                }
              >
                <option value="">请选择成员</option>
                {people.map((p) => (
                  <option key={p.user_id} value={p.user_id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
        ))}
      </div>
      <div className={s.toolbar} aria-label="正常工作日">
        每周{" "}
        {days.map((d, i) => (
          <button
            type="button"
            key={d}
            aria-label={"周" + d}
            aria-pressed={week.includes(i)}
            onClick={() =>
              setWeek(
                week.includes(i) ? week.filter((x) => x !== i) : [...week, i],
              )
            }
          >
            {d}
          </button>
        ))}
      </div>
      <div className={s.grid}>
        {members.map((p) => (
          <label key={p.user_id}>
            {p.name} · 每日可用小时
            <input
              type="number"
              step=".25"
              min="0"
              max="24"
              value={caps.get(p.user_id) ?? "8"}
              onChange={(e) =>
                setCaps(new Map(caps).set(p.user_id, e.target.value))
              }
            />
          </label>
        ))}
      </div>
      {except.map((x, i) => (
        <div className={s.grid} key={i}>
          <label>
            特例成员
            <select
              value={x.owner}
              onChange={(e) => patch(i, { owner: e.target.value })}
            >
              {!daily.has(x.owner) && (
                <option value={x.owner} disabled>
                  未参与本次排期，请重新选择或移除
                </option>
              )}
              {members.map((p) => (
                <option key={p.user_id} value={p.user_id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            例外日期
            <input
              type="date"
              min={anchor}
              value={x.day}
              onChange={(e) => patch(i, { day: e.target.value })}
            />
          </label>
          <label>
            当天可用小时
            <input
              type="number"
              min="0"
              max="24"
              step=".25"
              value={Number.isNaN(x.hours) ? "" : x.hours}
              onChange={(e) => patch(i, { hours: valid(e.target.value) })}
            />
          </label>
          <div className={s.toolbar}>
            <button
              type="button"
              onClick={() => exception(except.filter((_, k) => k !== i))}
            >
              移除特例
            </button>
          </div>
        </div>
      ))}
      <div className={s.toolbar}>
        <button
          type="button"
          disabled={!members.length}
          onClick={() =>
            exception([
              ...except,
              { owner: members[0].user_id, day: "", hours: 0 },
            ])
          }
        >
          添加请假、占用或调休
        </button>
        <span className={s.muted}>按指定日期覆盖，休假填 0，可补周末班。</span>
      </div>
      {"error" in res ? (
        <p role="status" className={s.risk}>
          {res.error}
        </p>
      ) : (
        <>
          <dl className={s.figures} aria-live="polite">
            <div>
              <dt>仅按依赖</dt>
              <dd>{res.floor} 天</dd>
            </div>
            <div>
              <dt>加日历与各项人日</dt>
              <dd>{res.freeDays} 天</dd>
            </div>
            <div>
              <dt>同人共享后</dt>
              <dd>{res.days} 天</dd>
            </div>
            <div>
              <dt>试排交付日</dt>
              <dd>{res.deadline}</dd>
              <p
                className={limit && Number(limit) < res.days ? s.risk : s.muted}
              >
                顺延额度 · {margin(limit, res.days, 0)}
              </p>
            </div>
          </dl>
          <p className={s.muted}>
            原单顺序{" "}
            {Number.isFinite(res.inputDays)
              ? res.inputDays + " 天"
              : "超出范围"}{" "}
            · 关键项优先{" "}
            {Number.isFinite(res.priorityDays)
              ? res.priorityDays + " 天"
              : "超出范围"}
            。取较早的{res.method}，未穷举所有排法。
          </p>
          {res.owners.map((p) => (
            <div key={p.owner}>
              <div className={s.row}>
                <b>{name(p.owner)}</b>
                <span>
                  已用 {hours(p.minutes)} / {hours(p.available)}
                </span>
                <span className={p.bottleneck ? s.risk : s.muted}>
                  受挤占 {p.bottleneck} 项
                </span>
              </div>
              <div className={s.bar} aria-hidden="true">
                <i
                  style={{
                    width:
                      (p.available ? (100 * p.minutes) / p.available : 0) + "%",
                  }}
                />
              </div>
            </div>
          ))}
          <div>
            {res.placements.map((j) => (
              <div className={s.row} key={j.id}>
                <button type="button" onClick={() => jump(j.id)}>
                  {title(j.id)}
                </button>
                <span>
                  +{j.start} → +{j.finish} 天 · 等待 {j.wait} 天 · 争用{" "}
                  {j.conflict} 天
                </span>
              </div>
            ))}
          </div>
          {selected && (
            <div>
              <label>
                逐日检查投入
                <select
                  value={selected}
                  onChange={(e) => chooseDay(e.target.value)}
                >
                  {loadDays.map((d) => (
                    <option key={d}>{d}</option>
                  ))}
                </select>
              </label>
              {res.slots
                .filter((x) => x.day === selected)
                .map((x) => (
                  <p key={x.job}>
                    {name(x.owner)} · {title(x.job)} · {x.minutes} 分钟
                  </p>
                ))}
            </div>
          )}
          {reference && reference.anchor === anchor && (
            <p role="status">
              对照 {reference.names} · {reference.date}，当前
              {res.days === reference.days
                ? "持平"
                : (res.days > reference.days ? "延后 " : "提前 ") +
                  Math.abs(res.days - reference.days) +
                  " 天"}
            </p>
          )}
          <div className={s.toolbar}>
            <button
              type="button"
              onClick={() =>
                pin({ anchor, date: res.deadline, days: res.days, names })
              }
            >
              记下本轮排期
            </button>
          </div>
          <details>
            <summary>会前摘要 · 仅含试算数字</summary>
            <pre className="whitespace-pre-wrap font-sans select-all">
              {levelBrief(res, limit)}
            </pre>
          </details>
        </>
      )}
    </div>
  );
}
