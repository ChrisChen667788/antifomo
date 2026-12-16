import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { TraceBody, type Trace } from "./commitment-trace";
it("keeps a failed batch, gaps and product reopening separate from an unsigned renewal", () => {
  const d: Trace = {
    signing: { receipt_id: "签发R", book_revision: 3, criterion_id: "A1" },
    current: false,
    changes: 1,
    expansions: 1,
    direct_tests: 1,
    batches: [
      {
        title: "回归",
        id: "1",
        revision: 1,
        runs: [
          {
            run_id: "r",
            trace_id: "t",
            conditions_digest: "db",
            author: "a",
            kind: "sample",
            passed: 8,
            tested: 10,
            meets: false,
            repair: "补件",
            independent_pass: false,
            at: "2026",
          },
        ],
      },
    ],
    applies: true,
    charged_minutes: 0,
    periods: [
      {
        period_start: "2026-11-01",
        period_end: "2026-12-01",
        notice_on: "2026-11-30",
        choice: "pending",
        read_back: false,
        issues: ["缺回执"],
      },
    ],
    product: [
      {
        id: "P1",
        issue: "搜索超时",
        callback: {
          review_on: "2026-12-20",
          verify: "换机",
          alternative: "手工",
          result: { status: "reopen" },
        },
      },
    ],
  };
  const html = renderToStaticMarkup(<TraceBody d={d} members={[]} />);
  for (const s of [
    "签发R",
    "历史冻结版",
    "不达标",
    "补件",
    "计时 0 分钟",
    "2026-11-30",
    "缺回执",
    "已重开",
    "不自动确认收入",
  ])
    expect(html).toContain(s);
});
