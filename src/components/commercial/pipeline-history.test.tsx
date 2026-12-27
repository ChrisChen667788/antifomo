import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { PortfolioPanel } from "./portfolio-panel";
const auth = {
  space: { space_id: "s", name: "合成", role: "owner" as const },
  token: "test",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  onOpen: vi.fn(),
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const project = {
  title: "年度方案",
  stage: "proposal",
  opportunity_id: "oid",
  due: null,
  followup: "undated",
};
const overview = {
  business_day: "2026-12-13",
  items: [project],
  counts: { undated: 1 },
  checkpoints: [
    { id: "first", created_at: "2026-12-01T03:00:00Z" },
    { id: "second", created_at: "2026-12-08T03:00:00Z" },
  ],
};
const proof = {
  signal_id: "sig",
  revision_id: "origin",
  span_id: "span",
  quote: "已签金额 80 CNY。",
};
const enter = (label: RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
it("第二截止快照与复核日一并提交，区分已签和财务确认", async () => {
  const urls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      urls.push(url);
      if (url.includes("to_checkpoint"))
        return Response.json({
          review_on: "2026-12-13",
          to_checkpoint: "second",
          counts: {
            known: 1,
            pending: 0,
            signed: 1,
            declined: 0,
            deferred: 0,
            predicted: 0,
            matched: 1,
            changed: 1,
            added: 0,
          },
          totals: { signed: { CNY: "80" }, income: {} },
          items: [
            {
              ...project,
              change: "changed",
              before: project,
              meetings: 2,
              outcome: "signed",
              facts: {
                signed: {
                  kind: "signed",
                  evidence: proof,
                  as_of: "2026-12-07",
                  reason: "签署回执",
                },
              },
            },
          ],
        });
      return Response.json(
        url.endsWith("/pipeline") ? overview : { counts: {}, items: [] },
      );
    }),
  );
  render(<PortfolioPanel {...auth} />);
  fireEvent.click(screen.getByText("商机组合复盘"));
  await screen.findByLabelText(/对照哪次基线/);
  enter(/对照哪次基线/, "first");
  enter(/结束快照/, "second");
  enter(/复核日期/, "2026-12-13");
  expect(await screen.findByText("80 CNY")).toBeTruthy();
  expect(screen.getByText(/缺少可核对预测/)).toBeTruthy();
  fireEvent.click(screen.getByText(/签署回执/));
  expect(screen.getByText(proof.quote)).toBeTruthy();
  expect(urls.at(-1)).toContain(
    "from_checkpoint=first&to_checkpoint=second&review_on=2026-12-13",
  );
});
it("保存一笔签署凭证，金额不复制到收入", async () => {
  const commands: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      if (init.method === "POST") {
        commands.push(JSON.parse(String(init.body)));
        return Response.json({ id: "second" });
      }
      return Response.json(
        url.endsWith("/pipeline")
          ? overview
          : url.endsWith("basis_for=oid")
            ? { revision: 4, sources: [proof] }
            : { items: [], counts: {} },
      );
    }),
  );
  render(<PortfolioPanel {...auth} />);
  fireEvent.click(screen.getByText("商机组合复盘"));
  fireEvent.click(await screen.findByText("附新凭证冻结判断"));
  await screen.findByRole("option", { name: "年度方案" });
  enter(/选择凭证所属商机/, "oid");
  await screen.findByText(proof.quote);
  enter(/事实口径/, "signed");
  enter(/已授权原文/, "span");
  enter(/本次判断依据/, "客户签署");
  enter(/币种/, "CNY");
  enter(/原币金额/, "80");
  fireEvent.click(screen.getByRole("button", { name: "加入本周凭证" }));
  fireEvent.click(
    await screen.findByRole("button", { name: /保存含凭证的基线（1）/ }),
  );
  await waitFor(() =>
    expect(commands[0]).toMatchObject({
      facts: [
        {
          opportunity_id: "oid",
          value: "80",
          currency: "CNY",
          kind: "signed",
          expected_revision: 4,
          evidence: proof,
        },
      ],
    }),
  );
});
