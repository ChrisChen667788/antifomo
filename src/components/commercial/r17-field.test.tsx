import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { casesApi, type ServiceCase } from "@/lib/api/commercial-service-cases";
import { CaseEvents, type CaseDetailProps } from "./service-case-events";
import { CrmMatch } from "./crm-match";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("2.165.1 displays parents, confirms only the inspected candidate, clears on account switch", async () => {
  const local = {
    id: "local",
    owner: "admin",
    name: "演示",
    created_at: "2026-05-01",
    revision: 1,
  };
  const items = ["one", "two"].map((id) => ({
    external_id: id,
    object_type: "opportunity",
    lot_id: "A",
    account_ref: "upstream",
    difference: "exact",
    state: "candidate",
    needs_ops: true,
    alternatives: 1,
    can_confirm: true,
    updated_at: "2026-05-01",
    owner: "合成成员",
    snapshot: "snapshot-" + id,
  }));
  const payload = {
    status: "ready",
    items,
    local: { account: local, opportunity: local, lots: ["A", "B"] },
    coverage: [
      { lot_id: "A", status: "pending", count: 2 },
      { lot_id: "B", status: "missing", count: 0 },
    ],
  };
  const http = vi.fn(async () => Response.json(payload));
  vi.stubGlobal("fetch", http);
  const props = {
    token: "trial",
    operator: true,
    path: "/local/first",
    assignees: [],
    onExpired: vi.fn(),
    onForbidden: vi.fn(),
  };
  const view = render(<CrmMatch {...props} />);
  fireEvent.click(screen.getByText("核对 CRM"));
  await screen.findByText("当前核实 0 / 2 包");
  expect(screen.getAllByText("上级客户编号 upstream")).toHaveLength(2);
  expect(screen.getByText(/标包 B · 未返回候选/)).toBeVisible();
  const [a, b] = screen.getAllByText("确认本地关联");
  expect(a).toBeDisabled();
  fireEvent.click(screen.getByLabelText("已核对 one 的主体与标包 A"));
  expect(a).toBeEnabled();
  expect(b).toBeDisabled();
  fireEvent.click(screen.getByLabelText("已核对 two 的主体与标包 A"));
  expect(a).toBeDisabled();
  expect(b).toBeEnabled();
  view.rerender(<CrmMatch {...props} path="/local/another" />);
  expect(screen.queryAllByText("上级客户编号 upstream")).toHaveLength(0);
  expect(http).toHaveBeenCalledTimes(1);
});

function editor() {
  const row = {
    id: "case",
    revision: 2,
    opportunity_id: "deal",
    data: { owner_id: "member", state: "open", events: [] },
  } as unknown as ServiceCase;
  const save = vi.fn<CaseDetailProps["save"]>().mockResolvedValue(false);
  const props = {
    row,
    userId: "member",
    space: { space_id: "trial", role: "reviewer" },
    assignees: [],
    token: "fixture",
    busy: false,
    reload: vi.fn(),
    save,
  } as unknown as CaseDetailProps;
  vi.spyOn(casesApi, "read").mockResolvedValue(row);
  const receipt = vi.spyOn(casesApi, "eventResult");
  const view = render(<CaseEvents {...props} />);
  const note = (s: string) =>
    fireEvent.change(screen.getByLabelText("处理依据或回访笔记"), {
      target: { value: s },
    });
  const submit = () => fireEvent.click(screen.getByText("提交处置记录"));
  const lookup = async () =>
    fireEvent.click(await screen.findByText("按原请求核对结果"));
  return { save, view, receipt, props, note, submit, lookup };
}

it("2.165.2 only reuses the request key on identical retry after a definitive negative receipt", async () => {
  const { save, receipt, note, submit, lookup } = editor();
  receipt.mockResolvedValue({ status: "not_submitted" });
  note("记录一");
  submit();
  await lookup();
  await screen.findByText("提交处置记录");
  submit();
  await lookup();
  await screen.findByText("提交处置记录");
  note("记录二");
  submit();
  await screen.findByText("按原请求核对结果");
  const keys = save.mock.calls.map(([, body]) => body.idempotency_key);
  expect(keys).toHaveLength(3);
  expect(keys[0]).toEqual(keys[1]);
  expect(keys[2]).not.toEqual(keys[1]);
  expect(receipt.mock.calls.map((c) => c[3])).toEqual(keys.slice(0, 2));
});

it("2.165.2 blocks resend on unknown or mismatched revision and waits for the original receipt", async () => {
  const { save, receipt, note, submit, lookup } = editor();
  receipt
    .mockResolvedValueOnce({ status: "committed", revision: 9 })
    .mockResolvedValueOnce({ status: "unknown" })
    .mockResolvedValueOnce({ status: "committed", revision: 3 });
  note("仅提交一次");
  submit();
  for (let i = 0; i < 2; i++) {
    await lookup();
    await waitFor(() =>
      expect(screen.getByText("按原请求核对结果")).toBeEnabled(),
    );
    expect(screen.queryByText("提交处置记录")).toBeNull();
  }
  await lookup();
  await screen.findByText(/已提交至工单第 3 版/);
  expect(save).toHaveBeenCalledTimes(1);
  expect(receipt).toHaveBeenCalledTimes(3);
  expect(new Set(receipt.mock.calls.map((c) => c[3])).size).toBe(1);
});

it("2.165.2 keeps the draft behind the lock and shows both revisions before copying", async () => {
  const { save, view, props, note } = editor();
  note("仍需核查");
  view.rerender(<CaseEvents {...props} locked />);
  expect(screen.queryByDisplayValue("仍需核查")).toBeNull();
  const row = { ...props.row, revision: 3 };
  vi.mocked(casesApi.read).mockResolvedValue(row);
  view.rerender(<CaseEvents {...props} row={row} />);
  await screen.findByText("草稿依据第 2 版，工单已到第 3 版。");
  expect(screen.queryByText("提交处置记录")).toBeNull();
  expect(screen.getByLabelText("处理依据或回访笔记")).toHaveValue("仍需核查");
  expect(save).not.toHaveBeenCalled();
});
