"use client";

import { useState } from "react";
import { fieldClass } from "./ui";

type Totals = Record<string, number | null>;

const percent = (value: number | null | undefined) =>
  value == null ? "—" : (100 * value).toFixed(1) + "%";

export function ScreeningCost({
  totals,
  sampled,
  legacy,
}: {
  totals: Totals;
  sampled: boolean;
  legacy: boolean;
}) {
  const [hourly, setHourly] = useState("");
  const rate = Number(hourly);
  const priced = Number.isFinite(rate) && rate > 0 && rate <= 100000;
  const amount = (minutes: number) =>
    priced ? "¥" + ((minutes * rate) / 60).toFixed(2) : "—";

  return (
    <section
      aria-label="筛选质量与成本"
      className="grid gap-2 rounded-lg border p-3 text-sm"
    >
      <h5 className="font-semibold">筛选质量与成本</h5>
      {legacy && (
        <p>
          历史批次沿用冻结时的分类范围。重新冻结可排除意向、更正和结果公告。
        </p>
      )}
      <p>
        已裁定可比 {totals.eligible ?? 0} 件，另有跟踪公告{" "}
        {totals.follow_up ?? 0} 件。
        {sampled && "目录有缺口或采用抽样，结果只代表已复核样本。"}
      </p>
      {totals.dispute ? (
        <p role="status">尚有分歧，裁决完再比较比率与成本。</p>
      ) : (
        <>
          <label className="flex flex-wrap items-center gap-2">
            估算综合人力单价（元/小时）
            <input
              className={fieldClass + " max-w-32"}
              type="number"
              min="0.01"
              max="100000"
              step="0.01"
              placeholder="可选"
              value={hourly}
              onChange={(e) => setHourly(e.target.value)}
            />
          </label>
          {hourly && !priced && (
            <p role="alert">单价须大于 0 且不超过 100000。</p>
          )}
          <table className="w-full text-left tabular-nums">
            <caption className="text-left">命中核读成本对照</caption>
            <thead>
              <tr>
                <th scope="col">指标</th>
                <th scope="col">旧版</th>
                <th scope="col">新版</th>
              </tr>
            </thead>
            <tbody>
              {[
                ["有效线索率", "precision"],
                ["命中中误报占比", "false_discovery_rate"],
                ["误报率", "false_positive_rate"],
                ["漏报率", "miss_rate"],
              ].map(([name, key]) => (
                <tr key={key}>
                  <th scope="row" className="font-normal">
                    {name}
                  </th>
                  {["old", "new"].map((k) => (
                    <td key={k}>{percent(totals[k + "_" + key])}</td>
                  ))}
                </tr>
              ))}
              <tr>
                <th scope="row" className="font-normal">
                  每条有效线索（人分钟）
                </th>
                {["old", "new"].map((k) => (
                  <td key={k}>
                    {totals[k + "_minutes_per_valid"]?.toFixed(1) ?? "—"}
                  </td>
                ))}
              </tr>
              <tr>
                <th scope="row" className="font-normal">
                  命中核读费用
                </th>
                {["old", "new"].map((k) => (
                  <td key={k}>{amount(totals[k + "_minutes"] ?? 0)}</td>
                ))}
              </tr>
              <tr>
                <th scope="row" className="font-normal">
                  每条有效线索费用
                </th>
                {["old", "new"].map((k) => {
                  const valid = totals[k + "_valid"];
                  return (
                    <td key={k}>
                      {valid
                        ? amount((totals[k + "_minutes"] ?? 0) / valid)
                        : "—"}
                    </td>
                  );
                })}
              </tr>
            </tbody>
          </table>
          <p>
            有效线索率和命中中误报占比以全部命中为分母。误报率看无效样本中被选中的比例，漏报率看有效样本中未被选中的比例。分母为零时显示「—」。
          </p>
          <p>
            按双人填报的核读分钟和本页单价估算，单价不保存。两版重复命中的时间不可相加，未计抓取、裁决和后续跟进成本。
          </p>
        </>
      )}
    </section>
  );
}
