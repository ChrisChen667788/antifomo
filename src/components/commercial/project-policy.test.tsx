import { cleanup, render, screen, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { Opportunity } from "@/lib/api/commercial-business";
import { intelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { ProjectPolicy } from "./project-policy";
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
it("requires a source span before persisting an affirmative policy conclusion", async () => {
  const calls: unknown[] = [];
  vi.spyOn(intelligenceApi, "signals").mockResolvedValue([
    {
      id: "policy",
      kind: "policy",
      title: "测试政策",
      revision_id: "v1",
      spans: [{ id: "s1", text: "地域为上海" }],
    } as unknown as IntelligenceSignal,
  ]);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_u: string, opt: RequestInit) => {
      if (opt.body) {
        const data = JSON.parse(String(opt.body));
        calls.push(data);
        return new Response(
          JSON.stringify({
            id: "p",
            revision: 1,
            data: { ...data, outcome: "needs_verification" },
          }),
        );
      }
      return new Response('{"items":[]}');
    }),
  );
  render(
    <ProjectPolicy
      token="test"
      space={{ space_id: "space", name: "space", role: "reviewer" }}
      opportunity={{ id: "deal" } as Opportunity}
      assignees={[]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText("按主体核对政策"));
  await screen.findByRole("option", { name: "测试政策" });
  fireEvent.change(screen.getByLabelText("政策原文"), { target: { value: "policy" } });
  for (const dim of ["地域", "申报主体", "行业", "申报窗口", "申报材料"])
    fireEvent.change(screen.getByLabelText(dim + "判断依据"), { target: { value: "依据待核" } });
  fireEvent.change(screen.getByLabelText("地域结论"), { target: { value: "met" } });
  for (const [label, value] of [
    ["实际申报主体", "企业甲"],
    ["主体所在地域", "沪"],
    ["所属行业", "软件"],
    ["核对日期", "2026-11-18"],
  ])
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  fireEvent.click(screen.getByText("保存政策核对"));
  await screen.findByText(/请为每个维度写明依据/);
  expect(calls).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("地域原文"), { target: { value: "s1" } });
  fireEvent.click(screen.getByText("保存政策核对"));
  await waitFor(() => expect(calls).toHaveLength(1));
  expect(calls[0]).toMatchObject({
    subject: "企业甲",
    signal_id: "policy",
    revision_id: "v1",
    criteria: expect.arrayContaining([
      expect.objectContaining({ dimension: "region", span_id: "s1", quote: "地域为上海" }),
    ]),
  });
});

it("flags a historical policy finding when its source was revised", async () => {
  vi.spyOn(intelligenceApi, "signals").mockResolvedValue([]);
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(
          JSON.stringify({
            items: [
              {
                id: "check",
                needs_source_review: true,
                data: {
                  subject: "企业甲",
                  as_of: "2026-09-06",
                  region: "沪",
                  industry: "软件",
                  outcome: "ready_for_review",
                  criteria: [],
                },
              },
            ],
          }),
        ),
    ),
  );
  render(
    <ProjectPolicy
      token="test"
      space={{ space_id: "space", name: "团队", role: "viewer" }}
      opportunity={{ id: "deal" } as Opportunity}
      assignees={[]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  await screen.findByText(/政策原文已更新/);
});

it("resets decisions, evidence and window on a branch change, and dispatches gaps to a verifier", async () => {
  const submissions: Record<string, unknown>[] = [];
  const make = (id: string, kind: string, text: string) =>
    ({
      id,
      title: id,
      revision_id: id + "-revision",
      kind,
      spans: [{ id: id + "-span", text }],
    }) as unknown as IntelligenceSignal;
  vi.spyOn(intelligenceApi, "signals").mockResolvedValue([
    make("指南", "policy", "本地企业可申请"),
    make("总部证明", "company", "申报主体：甲公司；本地注册"),
    make("外地反证", "company", "申报主体：甲公司分支；外地注册"),
  ]);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, opt: RequestInit) => {
      if (opt.body) {
        const value = JSON.parse(String(opt.body));
        submissions.push(value);
        return Response.json({
          id: "check",
          revision: 1,
          data: { ...value, outcome: "needs_verification" },
        });
      }
      return Response.json({
        items: [],
        applicants: [
          { id: "hq", name: "甲公司", revision: 1, branch: false },
          { id: "branch", name: "甲公司分支", revision: 3, branch: true },
        ],
      });
    }),
  );
  render(
    <ProjectPolicy
      token="test"
      space={{ space_id: "s", role: "reviewer", name: "测试" }}
      opportunity={{ id: "deal" } as Opportunity}
      assignees={[{ name: "主管", user_id: "sales", role: "editor" }]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  const change = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  fireEvent.click(screen.getByText("按主体核对政策"));
  await screen.findByRole("option", { name: "指南" });
  change("政策原文", "指南");
  change("实际申报主体", "hq");
  change("地域结论", "met");
  change("地域客户证明", "总部证明-span");
  change("正式申报止日", "2027-01-10");
  expect((screen.getByLabelText("地域客户证明") as HTMLInputElement).value).toBe("总部证明-span");
  change("实际申报主体", "branch");
  expect((screen.getByLabelText("地域结论") as HTMLInputElement).value).toBe("unknown");
  expect((screen.getByLabelText("地域客户证明") as HTMLInputElement).value).toBe("");
  expect((screen.getByLabelText("正式申报止日") as HTMLInputElement).value).toBe("");
  expect(screen.queryByText(/总部证明/)).toBeNull();
  for (const dim of ["地域", "申报主体", "行业", "申报窗口", "申报材料"])
    change(dim + "判断依据", "需要跟进");
  change("主体所在地域", "外地");
  change("所属行业", "软件");
  change("核对日期", "2027-01-10");
  fireEvent.click(screen.getByText("保存政策核对"));
  await screen.findByText("请为每项待核条件指定核实人。");
  expect(submissions).toHaveLength(0);
  for (const dim of ["地域", "申报主体", "行业", "申报窗口", "申报材料"])
    change(dim + "核实人", "sales");
  change("地域反证", "外地反证-span");
  fireEvent.click(screen.getByText("保存政策核对"));
  await waitFor(() => expect(submissions).toHaveLength(1));
  expect(submissions[0]).toMatchObject({
    subject: "甲公司分支",
    applicant_id: "branch",
    applicant_revision: 3,
    window_tz: "Asia/Shanghai",
    criteria: expect.arrayContaining([
      expect.objectContaining({
        dimension: "region",
        owner_id: "sales",
        counter_refs: [
          expect.objectContaining({ signal_id: "外地反证", revision_id: "外地反证-revision" }),
        ],
      }),
    ]),
  });
});
