import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { it, afterEach, expect, vi } from "vitest";
import { useVisitAgenda } from "./visit-agenda";
import type { ProjectProps } from "./project-tools";
const project = {
  token: "fake",
  opportunity: {
    id: "opp",
    revision: 2,
    account_id: "acct",
    title: "合成商机",
  },
  assignees: [
    { user_id: "s", name: "销售甲" },
    { user_id: "a", name: "售前乙" },
  ],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
const available = {
  opportunity_id: "opp",
  opportunity_revision: 2,
  account_id: "acct",
  account: "同名客户",
  lots: ["01", "02"],
  plan_revision: 1,
  basis: "new",
  cards: [{ action_type: "k", title: "验证授权", summary: "判断" }],
  questions: { sales: ["谁决定？"], sa: ["谁验收？"] },
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function Form({ submit }: { submit: (value: unknown) => void }) {
  const agenda = useVisitAgenda(project, "sales", {
    partner_id: "a",
    partner_action: "核对样本",
    unknown: "待查预算",
  });
  return (
    <form>
      {agenda.fields}
      <input name="customer_facts" defaultValue="尚未拍板" />
      <input name="unconfirmed" defaultValue="可能有预算" />
      <input name="owner_id" defaultValue="s" />
      <input name="next_action" defaultValue="确认采购日期" />
      <button type="button" onClick={() => submit(agenda.command())}>
        登记
      </button>
    </form>
  );
}
it("未选包不能签入，区分原话和判断并带出两岗，缺样本明示", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json(available)),
  );
  const submit = vi.fn();
  render(<Form submit={submit} />);
  fireEvent.click(screen.getByText("用六卡准备联访"));
  fireEvent.click(await screen.findByRole("checkbox"));
  expect(screen.getByText("生成一页联访单")).toBeDisabled();
  fireEvent.change(screen.getByLabelText("本次标包"), {
    target: { value: "02" },
  });
  fireEvent.click(screen.getByText("生成一页联访单"));
  for (const part of [
    /客户原话.*尚未拍板/,
    /团队判断.*可能有预算/,
    /未核事项.*待查预算/,
    /缺少获准样本/,
    /售前乙/,
    /销售甲/,
    /谁决定/,
    /谁验收/,
  ])
    expect(screen.getByText(part)).toBeTruthy();
  fireEvent.click(screen.getByText("登记"));
  expect(submit).toHaveBeenCalledWith({
    cards: ["k"],
    basis: "new",
    lot_id: "02",
  });
  fireEvent.click(screen.getByText("切回手工填写"));
  expect(screen.queryByText(/售前乙/)).toBeNull();
});
it("同名异户资料拒绝显示；无调研输入提示手动填写", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(
        Response.json({ ...available, account_id: "other" }),
      )
      .mockResolvedValueOnce(Response.json({ ...available, cards: [] })),
  );
  render(<Form submit={vi.fn()} />);
  fireEvent.click(screen.getByText("用六卡准备联访"));
  expect(await screen.findByText(/客户或商机已变化/)).toBeTruthy();
  expect(screen.queryByText("验证授权")).toBeNull();
  fireEvent.click(screen.getByText("用六卡准备联访"));
  expect(await screen.findByText(/请补调研输入/)).toBeTruthy();
});
