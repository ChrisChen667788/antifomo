import { afterEach, vi, it, expect } from "vitest";
import {
  render,
  screen,
  cleanup,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { commercialRequest } from "@/lib/api/commercial";
import { ResponseCollaboration } from "./response-collaboration";
import { ContractPortfolio } from "./contract-portfolio";
import type { TeamPanelProps } from "./r21-shared";
vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
afterEach(() => {
  cleanup();
  req.mockReset();
});
const plan = {
  revision: 2,
  bid_revision: 1,
  dispatch_revision: 0,
  lot: "B",
  matrix: [
    {
      id: "c",
      ready: true,
      sections: ["s"],
      draft: true,
      evidence: true,
      check: "项目授权",
    },
  ],
  candidates: [],
  stops: [],
  sections: [
    { id: "s", heading: "报价", wording: "保留原文", version: "version-id" },
  ],
  chains: {},
  comments: [],
  sheet: { rows: [] },
  risk_sections: [],
  commitments: [],
  receipt: null,
  release: null,
};
it("opens an independent chapter, retains the source version and updates the formal book", async () => {
  const update = vi.fn();
  req
    .mockResolvedValueOnce(plan)
    .mockResolvedValueOnce({ ...plan, revision: 3 })
    .mockResolvedValueOnce({ revision: 3 });
  render(
    <ResponseCollaboration
      url="/response-book/b"
      token="test"
      admin
      disabled={false}
      revision={2}
      update={update}
    />,
  );
  expect(req).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("响应协作与交接"));
  await screen.findByText("内部交接");
  fireEvent.click(screen.getByText("分工与审阅"));
  fireEvent.change(screen.getByLabelText("本节正文"), {
    target: { value: "新的表述" },
  });
  fireEvent.click(screen.getByText("保存本节"));
  await waitFor(() => expect(update).toHaveBeenCalledWith({ revision: 3 }));
  expect(JSON.parse(String(req.mock.calls[1][2]?.body))).toMatchObject({
    action: "edit_section",
    expected_revision: 2,
    bid_revision: 1,
    wording: "新的表述",
    version: "version-id",
    section: "s",
  });
});
it("validates imported IDs and declines formulas before there is a server write", async () => {
  req.mockResolvedValueOnce({
    ...plan,
    sheet: { sheet: "stamp", rows: [{ id: "c" }] },
  });
  render(
    <ResponseCollaboration
      url="/response-book/b"
      token="test"
      admin
      disabled={false}
      revision={2}
      update={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText("响应协作与交接"));
  const input = await screen.findByLabelText("预览回复");
  const file = {
    size: 140,
    text: async () =>
      JSON.stringify({
        sheet: "stamp",
        rows: [{ id: "c", answer: " =SUM(A1:B1)" }],
      }),
  };
  fireEvent.change(input, { target: { files: [file] } });
  await screen.findByText(/请检查包号/);
  expect(req).toHaveBeenCalledTimes(1);
});
it("submits explicit minor units only in the current organization", async () => {
  const state = {
    revision: 0,
    organization: "organization",
    basis: "signed",
    currency: "SGD",
    ceiling: "1.50",
    contracts: {},
    members: {},
    metrics: { protocols: {} },
    actions: {
      open: {
        area: "contracts",
        label: "登记订单",
        fields: {
          amount: { type: "integer", minimum: 1 },
          signers: { type: "array", items: { type: "string" } },
        },
      },
    },
  };
  req.mockResolvedValue(state);
  const props = {
    lang: "zh",
    opportunity: { id: "op" },
    token: "test",
    space: { role: "owner" },
  } as TeamPanelProps;
  render(<ContractPortfolio {...props} />);
  fireEvent.click(screen.getByText("合同履约与成效核对"));
  fireEvent.change(await screen.findByLabelText("新合同编号"), {
    target: { value: "A" },
  });
  fireEvent.change(screen.getByLabelText("金额 · 分"), {
    target: { value: "150" },
  });
  fireEvent.change(screen.getByLabelText(/签署方/), {
    target: { value: "Buyer\nVendor" },
  });
  fireEvent.click(screen.getByRole("button", { name: "登记订单" }));
  await waitFor(() => expect(req).toHaveBeenCalledTimes(2));
  expect(JSON.parse(String(req.mock.calls[1][2]?.body))).toMatchObject({
    contract: "A",
    basis: "signed",
    organization: "organization",
    action: "open",
    fields: { amount: 150, signers: ["Buyer", "Vendor"] },
  });
});
it("previews partner workbooks before any formal write and asks for confirmation", async () => {
  const next = {
    ...plan,
    sheet: { sheet: "sheet-code", rows: [{ id: "c", answer: "" }] },
  };
  const update = vi.fn();
  req
    .mockResolvedValueOnce(next)
    .mockResolvedValueOnce({
      sheet: "sheet-code",
      rows: [{ id: "c", answer: "仅限本包" }],
    })
    .mockResolvedValueOnce({ ...next, revision: 3 })
    .mockResolvedValueOnce({ revision: 3 });
  render(
    <ResponseCollaboration
      url="/book"
      token="test"
      admin
      disabled={false}
      revision={2}
      update={update}
    />,
  );
  fireEvent.click(screen.getByText("响应协作与交接"));
  const input = await screen.findByLabelText("预览回复");
  expect(screen.getByText("下载 Excel 模板")).toBeTruthy();
  fireEvent.change(input, {
    target: {
      files: [
        {
          name: "answers.XLSX",
          size: 2,
          arrayBuffer: async () => Uint8Array.from([80, 75]).buffer,
        },
      ],
    },
  });
  await screen.findByText(/仅限本包/);
  expect(req.mock.calls[1][0]).toBe("/book/collaboration/sheet");
  expect(JSON.parse(String(req.mock.calls[1][2]?.body))).toEqual({
    sheet: "sheet-code",
    content: "UEs=",
  });
  expect(update).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("确认写入草稿"));
  await waitFor(() => expect(update).toHaveBeenCalledWith({ revision: 3 }));
  expect(JSON.parse(String(req.mock.calls[2][2]?.body))).toMatchObject({
    sheet: "sheet-code",
    action: "import_answers",
    answers: { c: "仅限本包" },
    confirm: true,
  });
});

it("rechecks the edited chapter after conflict, keeps both drafts and waits for a second explicit save", async () => {
  const { CommercialApiError } = await import("@/lib/api/commercial");
  const v3 = {
    ...plan,
    revision: 3,
    sections: [
      { ...plan.sections[0], version: "newer", wording: "保留原文。" },
    ],
  };
  req
    .mockResolvedValueOnce(plan)
    .mockRejectedValueOnce(
      new CommercialApiError(409, { code: "section_conflict" }),
    )
    .mockResolvedValueOnce(v3)
    .mockResolvedValueOnce({ ...v3, revision: 4 })
    .mockResolvedValueOnce({ revision: 4 });
  const update = vi.fn();
  render(
    <ResponseCollaboration
      url="/book"
      token="test"
      admin
      disabled={false}
      revision={2}
      update={update}
    />,
  );
  fireEvent.click(screen.getByText("响应协作与交接"));
  await screen.findByText("内部交接");
  fireEvent.click(screen.getByText("分工与审阅"));
  fireEvent.change(screen.getByLabelText("本节正文"), {
    target: { value: "请保留原文" },
  });
  fireEvent.click(screen.getByText("保存本节"));
  fireEvent.click(await screen.findByText("合并到编辑框"));
  expect((screen.getByLabelText("本节正文") as HTMLTextAreaElement).value).toBe(
    "请保留原文。",
  );
  expect(req).toHaveBeenCalledTimes(3);
  fireEvent.click(screen.getByText("保存本节"));
  await waitFor(() => expect(update).toHaveBeenCalledWith({ revision: 4 }));
  expect(JSON.parse(String(req.mock.calls[3][2]?.body))).toMatchObject({
    wording: "请保留原文。",
    version: "newer",
    expected_revision: 3,
  });
});
it("treats overlapping rewrites as manual decisions and never splits supplementary code points", async () => {
  const { combine, difference } = await import("./response-reconcile");
  expect(combine("甲乙", "甲丙", "甲丁")).toBeNull();
  expect(combine("甲乙", "甲丙乙", "甲丁乙")).toBeNull();
  expect(difference("甲𠮷乙", "甲𠮸乙")).toEqual({
    start: 1,
    end: 2,
    text: "𠮸",
  });
  expect(combine("甲乙丙", "甲乙丙丁", "𠮷乙丙")).toBe("𠮷乙丙丁");
});
it("separates missing costs and excluded comparisons in the frozen trial", async () => {
  req.mockResolvedValueOnce({
    revision: 4,
    organization: "org",
    basis: "signed",
    currency: "CNY",
    ceiling: "2.00",
    contracts: {},
    members: {},
    actions: {},
    metrics: {
      protocols: {
        A: {
          approved: true,
          published: true,
          pending: [],
          lessons: [],
          result: {
            definition: {
              population: "synthetic",
              period: "May",
              metric: "Time",
            },
            groups: [],
            tasks: 3,
            currency: "CNY",
            decision: "insufficient",
            missing_cost_categories: ["inference", "review"],
            costs: { native: 5, local: 5, memory: 0 },
            cost_by_category: { hardware: 10 },
            pairs: {
              local: {
                paired: 2,
                usable: 1,
                failures: 1,
                denominator: 3,
                delta_seconds: 4,
                stage_delta_seconds: { active: 4 },
                exclusion_reasons: {
                  origin_mismatch: 1,
                  assisted_or_failed: 1,
                },
              },
            },
          },
        },
      },
    },
  });
  render(
    <ContractPortfolio
      {...({
        lang: "zh",
        opportunity: { id: "a" },
        space: { role: "owner" },
        token: "test",
      } as TeamPanelProps)}
    />,
  );
  fireEvent.click(screen.getByText("合同履约与成效核对"));
  await screen.findByText(/会签金额/);
  fireEvent.click(screen.getByText("同题评测"));
  expect(screen.getByText(/成本尚缺.*推理.*复核/)).toBeTruthy();
  fireEvent.click(screen.getByText(/可比 1\/3/));
  expect(screen.getByText(/计时来源不同 1/)).toBeTruthy();
  expect(screen.getByText(/有效操作 4 s/)).toBeTruthy();
});
