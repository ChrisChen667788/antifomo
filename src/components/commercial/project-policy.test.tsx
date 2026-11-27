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
