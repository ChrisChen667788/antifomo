import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { RadarProcesses } from "./v3-radar";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const process = {
  number: "A-151",
  title: "合成项目采购公告",
  buyer: "合成机构",
  count: 2,
  ref: "ref",
  basis: "frozen",
  revision: 1,
  label: "unknown",
  events: [
    {
      title: "合成更正",
      signal_id: "a",
      observed: "2026-01-02",
      discovered: "2026-01-01",
    },
  ],
  lots: [
    {
      lot: "1",
      windows: [
        { field: "registration_deadline", status: "已关闭" },
        { field: "clarification_deadline", status: "缺报名凭据" },
        {
          field: "deadline",
          status: "缺报名凭据",
          prepare: "2038-01-03T09:00:00+08:00",
          hours: 48,
          tight: true,
        },
      ],
      preparation: {
        registration_deadline: 24,
        clarification_deadline: 12,
        deadline: 48,
      },
      proofs: [],
      timeline: [
        {
          signal_id: "a",
          fields: {
            budget: {
              mode: "明确修改",
              replaced: "300 万",
              evidence: [{ span_id: "x", quote: "预算金额：200 万" }],
            },
          },
          suppliers: [],
          contract: {
            earliest: "2030-05-01",
            latest: "2031-05-01",
            owner: "合成负责人",
            declared_end: "2030-04-30",
            evidence: [{ span_id: "v2", quote: "合同期限：一年" }],
          },
        },
      ],
      reasons: [],
    },
  ],
};
async function mount(role: string, historical = false) {
  const fetcher = vi.fn(async (_: RequestInfo | URL, init?: RequestInit) =>
    Response.json(
      init?.method === "POST"
        ? { revision: 2 }
        : { total: 1, offset: 0, historical, items: [process] },
    ),
  );
  vi.stubGlobal("fetch", fetcher);
  const props = {
    token: "fixture",
    path: "/api/commercial/spaces/s/tracks/followup/processes",
    space: { space_id: "s", role },
    openSignal: vi.fn(),
    onExpired: vi.fn(),
    onForbidden: vi.fn(),
  } as unknown as Parameters<typeof RadarProcesses>[0];
  render(<RadarProcesses {...props} />);
  const summary = screen.getByText(/跨页核查采购过程/);
  expect(fetcher).not.toHaveBeenCalled();
  fireEvent.click(summary);
  await screen.findByText(/A-151/, { selector: "summary" });
  fireEvent.click(screen.getByText(/A-151/, { selector: "summary" }));
  return { props, fetcher };
}
it("shows a scoped evidence diff, without writes for viewers", async () => {
  const { props } = await mount("viewer");
  expect(screen.getByText("预算金额：200 万")).toBeVisible();
  expect(screen.getByText("原值 300 万")).toBeVisible();
  expect(screen.queryByText("调整本包准备时间")).toBeNull();
  expect(screen.getByText("有效")).toBeDisabled();
  fireEvent.click(screen.getByText("查看公告原文"));
  expect(props.openSignal).toHaveBeenCalledWith("a");
});
it("never opens the present version or mutates a historical process", async () => {
  await mount("editor", true);
  expect(screen.queryByText("查看公告原文")).toBeNull();
  expect(screen.queryByText("调整本包准备时间")).toBeNull();
  expect(screen.getByText("有效")).toBeDisabled();
});
it("sends the exact reviewed basis and refreshes after saving", async () => {
  const { fetcher } = await mount("editor");
  fireEvent.click(screen.getByText("有效"));
  await waitFor(() =>
    expect(fetcher.mock.calls.length).toBeGreaterThanOrEqual(3),
  );
  const call = fetcher.mock.calls.find(([, init]) => init?.method === "POST");
  expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
    basis: "frozen",
    action: "positive",
    revision: 1,
  });
});

it("edits preparation hours with a lot identity and revision", async () => {
  const { fetcher } = await mount("editor");
  expect(screen.getByText(/剩余时间已不足/)).toBeVisible();
  fireEvent.click(screen.getByText("调整本包准备时间"));
  const hours = screen.getByLabelText("投标截止前（小时）");
  expect(hours).toHaveValue(48);
  fireEvent.change(hours, { target: { value: "36" } });
  fireEvent.click(screen.getByText("保存本包安排"));
  await screen.findByText(/已更新本包准备时间/);
  const call = fetcher.mock.calls.find(([, init]) => init?.method === "POST");
  expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
    basis: "frozen",
    lot: "1",
    revision: 1,
    action: "prepare",
    preparation: {
      registration_deadline: 24,
      clarification_deadline: 12,
      deadline: 36,
    },
  });
});

it("keeps cross-batch TED comparison optional and identifies sources", async () => {
  const { fetcher } = await mount("editor");
  fireEvent.click(screen.getByText("海外公告 · 离线回放"));
  const retain = await screen.findByLabelText(/留存本次命中字段/);
  expect(retain).not.toBeChecked();
  fireEvent.click(retain);
  fireEvent.click(screen.getByLabelText(/确认有权处理/));
  for (const [label, value] of [
    ["CPV 分类（8 位）", "12345678"],
    ["国家代码", "FR"],
    ["发布日期从", "2026-06-01"],
    ["截至", "2026-06-03"],
  ]) {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  }
  fireEvent.change(screen.getByLabelText(/ContractNotice XML/), {
    target: { value: "<ContractNotice/>" },
  });
  fetcher.mockResolvedValueOnce(
    Response.json({
      count: 1,
      retained: true,
      truncated: false,
      items: [
        {
          id: "X-01",
          version: "03",
          conflicts: ["amount"],
          variants: [
            {
              language: "FR",
              issued: "2026-06-03",
              lots: [],
              in_batch: false,
              source: { position: 1, xml_sha256: "first-source" },
            },
            {
              language: "EN",
              issued: "2026-06-03",
              lots: [],
              in_batch: true,
              source: { position: 2, xml_sha256: "next-source" },
            },
          ],
        },
      ],
    }),
  );
  fireEvent.click(screen.getByText("离线检索"));
  await screen.findByText(/需核对 · 金额/);
  expect(screen.getByText(/以前留存/)).toBeVisible();
  fireEvent.click(screen.getByText(/定位首份来源 · 第 1 /));
  expect(screen.getByText("first-source")).toBeVisible();
  const call = fetcher.mock.calls.find(([, init]) => init?.method === "POST");
  expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
    action: "ted",
    retain: true,
  });
});

it("jumps from local expiry review to the cited award without a write", async () => {
  const { fetcher } = await mount("viewer", true);
  fireEvent.click(screen.getByText(/A-151/, { selector: "summary" }));
  fireEvent.click(screen.getByText(/本页合同到期核查/));
  fireEvent.click(screen.getByText("定位授标依据"));
  const evidence = screen.getByText("核对期限原文");
  await waitFor(() => expect(evidence.closest("li")).toHaveFocus());
  expect(evidence).toBeVisible();
  fireEvent.click(evidence);
  expect(screen.getByText("合同期限：一年")).toBeVisible();
  expect(fetcher).toHaveBeenCalledTimes(1);
});
